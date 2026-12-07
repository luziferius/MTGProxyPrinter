#  Copyright © 2020-2026  Thomas Hess <thomas.hess@udo.edu>
#
#  This program is free software: you can redistribute it and/or modify
#  it under the terms of the GNU General Public License as published by
#  the Free Software Foundation, either version 3 of the License, or
#  (at your option) any later version.
#
#  This program is distributed in the hope that it will be useful,
#  but WITHOUT ANY WARRANTY; without even the implied warranty of
#  MERCHANTABILITY or FITNESS FOR A PARTICULAR PURPOSE.  See the
#  GNU General Public License for more details.
#
#  You should have received a copy of the GNU General Public License
#  along with this program. If not, see <http://www.gnu.org/licenses/>.

import collections
import itertools

from PySide6.QtCore import Qt, QSizeF, QPointF, QRectF, QPoint, Signal, QObject, Slot, \
    QPersistentModelIndex, QModelIndex, QItemSelectionModel
from PySide6.QtGui import QColorConstants, QColor, QPalette, QFontMetrics
from PySide6.QtWidgets import QGraphicsItem, QGraphicsSimpleTextItem, QGraphicsScene

from mtg_proxy_printer.model.document import Document
from mtg_proxy_printer.model.page_layout import PageLayoutSettings
from .card_grid import CardGridItem
from .enums import RenderMode, RenderLayers
from .items import BullseyeMarkItem, CutMarkSquareItem, CutMarkAngleItem
from mtg_proxy_printer.settings import settings
from mtg_proxy_printer.units_and_sizes import unit_registry, distance_to_rounded_px, Quantity
from mtg_proxy_printer.logger import get_logger
logger = get_logger(__name__)
del get_logger

ItemDataRole = Qt.ItemDataRole
ColorGroup = QPalette.ColorGroup
ColorRole = QPalette.ColorRole
SortOrder = Qt.SortOrder

ZERO_WIDTH: Quantity = 0 * unit_registry.mm


def is_text_item(item: QGraphicsItem) -> bool:
    return isinstance(item, QGraphicsSimpleTextItem)


class PageScene(QGraphicsScene):
    """This class implements the low-level rendering of the currently selected page on a blank canvas."""

    scene_size_changed = Signal()

    def __init__(self, document: Document, render_mode: RenderMode, selection_model: QItemSelectionModel | None = None, parent: QObject | None = None):
        """
        :param document: The document instance
        :param render_mode: Specifies the render mode.
          On paper, no background is drawn and cut markers use black.
          On Screen, the background uses the theme’s background color and cut markers use a high-contrast color.
        :param parent: Optional Qt parent object
        """
        self.render_mode = render_mode
        page_layout = document.page_layout
        assert selection_model is None or isinstance(selection_model, QItemSelectionModel)
        self._selection_model = selection_model
        super().__init__(self.get_document_page_size(page_layout), parent)
        self.document = document
        self._card_grid = self._create_card_grid(document, selection_model, render_mode)
        self._connect_document_signals(document)
        self.selected_page = self.document.get_current_page_index()
        background_color = self.get_background_color(render_mode)
        logger.debug(f"Drawing background rectangle")
        self.background = self.addRect(0, 0, self.width(), self.height(), background_color, background_color)
        self.background.setZValue(RenderLayers.BACKGROUND.value)
        self.document_title_text = self._create_text_item()
        self.page_number_text = self._create_text_item()
        self.print_markers = self._create_print_marker_items()
        self._update_card_grid_position()
        self._update_print_markers()
        self._update_text_items(page_layout)
        logger.info(f"Created {self.__class__.__name__} instance. Render mode: {render_mode}")

    def _connect_document_signals(self, document: Document):
        document.rowsInserted.connect(self.on_rows_inserted)
        document.rowsRemoved.connect(self.on_rows_removed)
        document.rowsAboutToBeRemoved.connect(self.on_rows_about_to_be_removed)
        document.current_page_changed.connect(self.display_page)
        document.page_layout_changed.connect(self.on_page_layout_changed)

    @staticmethod
    def _create_text_item(font_size: float = 40) -> QGraphicsSimpleTextItem:
        item = QGraphicsSimpleTextItem()
        font = item.font()
        font.setPointSizeF(font_size)
        item.setFont(font)
        return item

    def _create_card_grid(self, document: Document, selection_model: QItemSelectionModel | None, render_mode: RenderMode) -> CardGridItem:
        item = CardGridItem(document, selection_model, render_mode)
        origin_point = self._compute_grid_origin(item)
        item.setPos(origin_point)
        self.addItem(item)
        return item

    def _create_print_marker_items(self) -> list[BullseyeMarkItem | CutMarkAngleItem | CutMarkSquareItem]:
        items = [
            BullseyeMarkItem(False, False), BullseyeMarkItem(True, False), BullseyeMarkItem(False, True),
            CutMarkSquareItem(), CutMarkAngleItem(False), CutMarkAngleItem(True)
        ]
        for item in items:
            self.addItem(item)
        return items

    def get_background_color(self, render_mode: RenderMode) -> QColor:
        if RenderMode.ON_PAPER in render_mode:
            return QColorConstants.Transparent
        return self.palette().color(ColorGroup.Active, ColorRole.Base)

    def get_text_color(self, render_mode: RenderMode) -> QColor:
        if RenderMode.ON_PAPER in render_mode:
            return QColorConstants.Black
        return self.palette().color(ColorGroup.Active, ColorRole.WindowText)

    def setPalette(self, palette: QPalette | Qt.GlobalColor | QColor) -> None:
        logger.info("Color palette changed, updating PageScene background and cut line colors.")
        super().setPalette(palette)
        self._card_grid.update_line_pen()
        background_color = self.get_background_color(self.render_mode)
        self.background.setPen(background_color)
        self.background.setBrush(background_color)
        text_color = self.get_text_color(self.render_mode)
        for item in self.text_items:
            item.setBrush(text_color)

    @property
    def x_offset(self) -> int:
        return 0 if RenderMode.ON_SCREEN in self.render_mode \
            else distance_to_rounded_px(settings["printer"].get_quantity("horizontal-offset"))

    @property
    def text_items(self) -> list[QGraphicsSimpleTextItem]:
        return list(filter(is_text_item, self.items(SortOrder.AscendingOrder)))

    @Slot(QPersistentModelIndex)
    def display_page(self, selected_page: QPersistentModelIndex):
        """
        Draws the page given by the Document top level QPersistentModelIndex on the canvas.
        Connected to the document.current_page_changed signal.
        """
        logger.debug(f"Current page changed to page {selected_page.row()}")
        self.selected_page = self._card_grid.selected_page = selected_page
        self._card_grid.display_page(selected_page)
        if self._is_valid_page_index(selected_page):
            self._update_card_grid_position()
            self._update_page_number_text()
            self._update_page_text_x()
            self._update_page_text_y()

    def _update_page_text_y(self):
        # Put the text labels below the bleed
        y = self.height() - 20 - distance_to_rounded_px(self.document.page_layout.margin_bottom)
        for item in self.text_items:
            item.setY(y)

    def _update_page_text_x(self):
        try:
            # This may throw a KeyError on MIXED pages
            title_x = distance_to_rounded_px(self.document.page_layout.margin_left)
            page_number_x = self.width() - 20 - distance_to_rounded_px(self.document.page_layout.margin_right)
        except KeyError:
            title_x = 0
            page_number_x = self.width()
        self.document_title_text.setX(title_x)
        font_metrics = QFontMetrics(self.page_number_text.font())
        text_width = font_metrics.horizontalAdvance(self.page_number_text.text())
        page_number_x -= text_width + 2
        self.page_number_text.setX(page_number_x + self.x_offset)

    def _update_page_number_text(self):
        if self.page_number_text not in self.text_items:
            return  # Rendering page numbers disabled, so skipping the update
        logger.debug("Updating page number text")
        page = self.selected_page.row() + 1
        total_pages = self.document.rowCount()
        self.page_number_text.setText(f"{page}/{total_pages}")

    def _update_print_markers(self):
        layout = self.document.page_layout
        current_style = layout.print_registration_marks_style

        top = distance_to_rounded_px(layout.margin_top)
        bottom = distance_to_rounded_px(layout.page_height)-distance_to_rounded_px(layout.margin_bottom)

        left = distance_to_rounded_px(layout.margin_left) + self.x_offset
        right = distance_to_rounded_px(layout.page_width) - distance_to_rounded_px(layout.margin_right) + self.x_offset

        positions = [QPoint(left, top), QPoint(right, top), QPoint(left, bottom)]
        for item, position in zip(self.print_markers, itertools.cycle(positions)):
            item.update_visibility(current_style)
            item.setPos(position)

    @Slot(PageLayoutSettings)
    def on_page_layout_changed(self, new_page_layout: PageLayoutSettings):
        logger.info("Applying new document settings …")
        new_page_size = self.get_document_page_size(new_page_layout)
        old_size = self.sceneRect()
        size_changed = old_size != new_page_size
        if size_changed:
            logger.debug("Page size changed. Adjusting PageScene dimensions")
            self.setSceneRect(new_page_size)
            self.background.setRect(new_page_size)
        self._update_card_grid_position()
        self._update_text_items(new_page_layout)
        self._update_print_markers()
        if size_changed:
            # Changed paper dimensions very likely caused the page aspect ratio to change. It may no longer fit
            # in the available space or is now too small, so emit a notification to allow the display widget to adjust.
            self.scene_size_changed.emit()
        logger.info("New document settings applied")

    def _update_text_items(self, page_layout: PageLayoutSettings):
        self._update_page_number_text()
        self.document_title_text.setText(self._format_document_title(page_layout.document_name))
        self._update_text_visibility(self.document_title_text, page_layout.document_name)
        self._update_text_visibility(self.page_number_text, page_layout.draw_page_numbers)
        self._update_page_text_x()
        self._update_page_text_y()

    def _format_document_title(self, title: str) -> str:
        page_layout = self.document.page_layout
        font_metrics = QFontMetrics(self.document_title_text.font())
        space_width_px = font_metrics.horizontalAdvance(" ")
        margins_px = distance_to_rounded_px(page_layout.margin_left + page_layout.margin_right)
        width = self.width()-margins_px-4
        available_widths_px = itertools.chain(
            [width-QFontMetrics(self.page_number_text.font()).horizontalAdvance("999/999")],
            itertools.repeat(width)
        )
        words = collections.deque(title.split(" "))
        lines: list[str] = []
        current_line_words: list[str] = []
        current_line_available_space = next(available_widths_px)
        current_line_used_space = 0
        logger.debug(f"Formatting line {len(lines)+1}, {current_line_available_space=}")
        while words:
            word = words.popleft()
            word_width_px = font_metrics.horizontalAdvance(word)
            if current_line_used_space + word_width_px + space_width_px <= current_line_available_space:
                current_line_words.append(word)
                current_line_used_space += space_width_px + word_width_px
            else:
                logger.debug(f"Formatting line {len(lines)+1}, {current_line_available_space=}")
                current_line_available_space = next(available_widths_px)
                lines.append(" ".join(current_line_words))
                current_line_words = [word]
                current_line_used_space = word_width_px
        if current_line_words:
            lines.append(" ".join(current_line_words))
        return "\n".join(lines)

    def _update_text_visibility(self, item: QGraphicsSimpleTextItem, new_visibility):
        text_items = self.text_items
        if item not in text_items and new_visibility:
            self.addItem(item)
        elif item in text_items and not new_visibility:
            self.removeItem(item)

    def get_document_page_size(self, page_layout: PageLayoutSettings) -> QRectF:
        without_margins = RenderMode.IMPLICIT_MARGINS in self.render_mode
        vertical_margins = (page_layout.margin_top + page_layout.margin_bottom) if without_margins else ZERO_WIDTH
        horizontal_margins = (page_layout.margin_left + page_layout.margin_right) if without_margins else ZERO_WIDTH

        height: Quantity = page_layout.page_height - vertical_margins
        width: Quantity = page_layout.page_width - horizontal_margins
        page_size = QRectF(
            QPointF(0, 0),
            QSizeF(
                distance_to_rounded_px(width),
                distance_to_rounded_px(height),
            )
        )
        return page_size

    def _update_card_grid_position(self):
        grid = self._card_grid
        origin = self._compute_grid_origin(grid)
        grid.setPos(origin)

    def _is_valid_page_index(self, index: QModelIndex | QPersistentModelIndex):
        return index.isValid() and not index.parent().isValid() and index.row() < self.document.rowCount()

    @Slot(QModelIndex)
    def on_rows_inserted(self, parent: QModelIndex):
        if not parent.isValid():
            # Page inserted. Update the page number text, as it contains the total number of pages
            self._update_page_number_text()
        self._update_card_grid_position()

    @Slot(QModelIndex)
    def on_rows_removed(self, parent: QModelIndex):
        if not parent.isValid():
            # Page removed. Update the page number text, as it contains the total number of pages
            self._update_page_number_text()
        self._update_card_grid_position()

    @Slot(QModelIndex, int, int)
    def on_rows_about_to_be_removed(self, parent: QModelIndex, first: int, last: int):
        if not parent.isValid() and first <= self.selected_page.row() <= last:
            logger.debug("About to delete the currently shown page. Removing the held index.")
            self.selected_page = QPersistentModelIndex()

    def _compute_grid_origin(self, grid: CardGridItem) -> QPointF:
        """Returns the top left of the card grid or cut marker line grid."""
        layout = self.document.page_layout
        # TODO: This does not account for cut or print alignment markers. If enabled, the grid needs to moved inwards
        x = self.width()/2 - grid.grid_width/2
        y = 0 if RenderMode.IMPLICIT_MARGINS in self.render_mode else distance_to_rounded_px(layout.margin_top)
        return QPointF(x, y)
