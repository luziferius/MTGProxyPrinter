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
from itertools import starmap, product
import typing

from PySide6.QtCore import Slot, QPersistentModelIndex, Qt, QPointF
from PySide6.QtWidgets import QGraphicsObject, QGraphicsItem, QGraphicsLineItem, QApplication, QGraphicsItemGroup
from PySide6.QtGui import QPen, QPalette, QColorConstants

from .enums import RenderMode, RenderLayers
from .cut_line_grid import CutLineGridItem

from mtg_proxy_printer.model.document import Document
from mtg_proxy_printer.model.page_layout import PageLayoutSettings
from mtg_proxy_printer.units_and_sizes import PageType, CardSizes, distance_to_rounded_px
from mtg_proxy_printer.logger import get_logger
from .items import CardItem

logger = get_logger(__name__)
del get_logger

ItemDataRole = Qt.ItemDataRole
ColorGroup = QPalette.ColorGroup
ColorRole = QPalette.ColorRole
GridPositions = dict[PageType, list[QPointF]]
__all__ = [
    "CardGridItem",
]


class CardGridItem(QGraphicsItemGroup, QGraphicsObject):
    """
    The card grid. Origin (0,0) is the top left corner of the top left slot.
    This also holds the cut helper grids as additional children, one for regular and one for oversized pages.
    """
    def __init__(self, document: Document, render_mode: RenderMode, parent: QGraphicsItem | None = None):
        super().__init__(parent)
        self._page_type: PageType = self._page_type_from_document(document)
        self._cut_line_grids = self._create_cut_line_grids(document, render_mode)
        self._card_items: list[CardItem] = []
        self._card_positions: GridPositions = self._compute_grid_positions(document.page_layout)
        self.setZValue(RenderLayers.CARDS.value)
        document.page_layout_changed.connect(self.on_page_layout_changed)
        logger.debug(f"Created {self.__class__.__name__} instance.")

    @property
    def grid_width(self) -> int:
        bottom_right = self._card_positions[self._page_type][-1]
        x = bottom_right.x()
        card_width = distance_to_rounded_px(CardSizes.for_page_type(self._page_type).width)
        return round(x + card_width)

    def update_line_pen(self):
        for grid in self._cut_line_grids.values():
            grid.update_line_pen()

    @staticmethod
    def _page_type_from_document(document: Document) -> PageType:
        return PageType.OVERSIZED \
            if document.currently_edited_page.page_type() == PageType.OVERSIZED \
            else PageType.REGULAR

    def _create_cut_line_grids(self, document: Document, render_mode: RenderMode) -> dict[PageType, CutLineGridItem]:
        cut_line_grids = {
            page_type: CutLineGridItem(document, page_type, render_mode, parent=self)
            for page_type in (PageType.REGULAR, PageType.OVERSIZED)
        }
        return cut_line_grids

    @Slot(PageLayoutSettings)
    def on_page_layout_changed(self, new_layout: PageLayoutSettings):
        """Updates the card items when the page layout changes."""
        self._card_positions = self._compute_grid_positions(new_layout)
        for card in self._card_items:
            index = card.index.row()
            card.setPos(self._card_positions[self._page_type][index])

    @Slot(QPersistentModelIndex)
    def on_current_page_changed(self, index: QPersistentModelIndex):
        old_page_type, self._page_type = self._page_type, index.data(ItemDataRole.UserRole)

    def _compute_grid_positions(self, page_layout: PageLayoutSettings) -> GridPositions:
        return {
            page_type: self._compute_grid_positions_for_type(page_layout, page_type)
            for page_type in (PageType.REGULAR, PageType.OVERSIZED)
        }

    def _compute_grid_positions_for_type(self, page_layout: PageLayoutSettings, page_type: PageType) -> list[QPointF]:
        card_size = CardSizes.for_page_type(self._page_type)
        card_width = distance_to_rounded_px(card_size.width)
        card_height = distance_to_rounded_px(card_size.height)
        column_spacing = distance_to_rounded_px(page_layout.column_spacing)
        row_spacing = distance_to_rounded_px(page_layout.row_spacing)
        x_positions = self._compute_positions_on_axis(
            card_width, column_spacing, page_layout.compute_page_column_count(page_type))
        y_positions = self._compute_positions_on_axis(
            card_height, row_spacing, page_layout.compute_page_row_count(page_type))
        return list(starmap(QPointF, product(x_positions, y_positions)))

    @staticmethod
    def _compute_positions_on_axis(card_size: int, spacing_size: int, count: int) -> list[int]:
        """
        Compute the grid positions in one dimension in local coordinates.
        Takes one of (card width, horizontal spacing, column count) or (card height, vertical spacing, row count)
        Returns the list of pixel values in ascending order
        """
        lower = set(range(0, (card_size+spacing_size)*count, card_size+spacing_size))
        result = sorted(lower)
        return result
