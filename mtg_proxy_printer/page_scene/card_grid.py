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

from PySide6.QtCore import Slot, QPersistentModelIndex, Qt, QPointF, QModelIndex, QItemSelectionModel
from PySide6.QtWidgets import QGraphicsObject, QGraphicsItem, QGraphicsItemGroup
from PySide6.QtGui import QPalette

from .enums import RenderMode, RenderLayers
from .cut_line_grid import CutLineGridItem
from .items import CardItem, NeighborsPresent

from mtg_proxy_printer.model.document import Document
from mtg_proxy_printer.model.document_page import PageColumns
from mtg_proxy_printer.model.page_layout import PageLayoutSettings
from mtg_proxy_printer.units_and_sizes import PageType, CardSizes, distance_to_rounded_px
from mtg_proxy_printer.logger import get_logger
from ..model.card import Card

logger = get_logger(__name__)
del get_logger

ItemDataRole = Qt.ItemDataRole
ColorGroup = QPalette.ColorGroup
ColorRole = QPalette.ColorRole
GridPositions = dict[PageType, list[QPointF]]
__all__ = [
    "CardGridItem",
]


def _is_valid_page_index(index: QModelIndex | QPersistentModelIndex):
    model = index.model()
    return (index.isValid()
            and isinstance(model, Document)
            and not index.parent().isValid()
            and index.row() < model.rowCount()
    )

class CardGridItem(QGraphicsItemGroup, QGraphicsObject):
    """
    The card grid. Origin (0,0) is the top left corner of the top left slot.
    This also holds the cut helper grids as additional children, one for regular and one for oversized pages.
    """
    def __init__(
            self, document: Document, selection_model: QItemSelectionModel | None,
            render_mode: RenderMode, parent: QGraphicsItem | None = None):
        super().__init__(parent)
        self.document = document
        self.selection_model = selection_model
        self.selected_page = document.get_current_page_index()
        self._cut_line_grids = self._create_cut_line_grids(document, render_mode)
        self._card_items: list[CardItem] = []
        self._card_positions: GridPositions = self._compute_grid_positions(document.page_layout)
        self.setZValue(RenderLayers.CARDS.value)
        self._connect_document_signals(document)
        logger.debug(f"Created {self.__class__.__name__} instance.")

    def _connect_document_signals(self, document: Document):
        # NOTE: The document.current_page_changed signal is explicitly NOT connected to self.display_page.
        # Rendering is driven through the PageScene. The page change is a model state change, and printing code does
        # not do that. Printing code explicitly draws pages via the scene's display_page() only.
        # Connecting it would double-dip, causing unneeded busy work.
        document.rowsInserted.connect(self.on_rows_inserted)
        document.rowsRemoved.connect(self.on_rows_removed)
        document.rowsAboutToBeRemoved.connect(self.on_rows_about_to_be_removed)
        document.rowsAboutToBeMoved.connect(self.on_rows_about_to_be_moved)
        document.rowsMoved.connect(self.on_rows_moved)
        document.dataChanged.connect(self.on_data_changed)
        document.page_layout_changed.connect(self.on_page_layout_changed)

    @property
    def selected_page(self):
        return self._selected_page

    @selected_page.setter
    def selected_page(self, page: QPersistentModelIndex):
        self._selected_page = page
        self._page_type = page.data(ItemDataRole.UserRole)

    @property
    def grid_width(self) -> int:
        positions = self._card_positions[self._page_type]
        x = max(pos.x() for pos in positions)
        card_width = distance_to_rounded_px(CardSizes.for_page_type(self._page_type).width)
        return round(x + card_width)

    @property
    def column_count(self) -> int:
        return self.document.page_layout.compute_page_column_count(self._page_type)

    def update_line_pen(self) -> None:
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
            for page_type in (PageType.REGULAR, PageType.OVERSIZED, PageType.UNDETERMINED)
        }
        return cut_line_grids

    def draw_card(self, index: QModelIndex) -> CardItem:
        if index.data(ItemDataRole.DisplayRole) is None:  # Card has a QPixmap set
            raise RuntimeError("Attempted to insert card without image")
        position = self._card_positions[self._page_type][index.row()]
        card_item = CardItem(index, self.document, self.selection_model, parent=self)
        card_item.setPos(position)
        return card_item

    @Slot(PageLayoutSettings)
    def on_page_layout_changed(self, new_layout: PageLayoutSettings):
        """Updates the card items when the page layout changes."""
        self._card_positions = self._compute_grid_positions(new_layout)
        self._update_card_positions()

    def _delete_card_items(self):
        for item in self._card_items:
            item.setParentItem(None)
        self._card_items.clear()

    def _update_card_positions(self):
        positions = self._card_positions[self._page_type]
        self._card_items.sort(key=lambda item: item.index.row())
        for row, card in enumerate(self._card_items):
            card.setPos(positions[row])

    def display_page(self, index: QPersistentModelIndex):
        self.selected_page = index
        self._delete_card_items()
        document = self.document
        indices = (document.index(row, 0, index) for row in range(document.rowCount(index)))
        for card_index in indices:
            self._card_items.append(self.draw_card(card_index))

    def _compute_grid_positions(self, page_layout: PageLayoutSettings) -> GridPositions:
        positions = {
            page_type: self._compute_grid_positions_for_type(page_layout, page_type)
            for page_type in (PageType.REGULAR, PageType.OVERSIZED)
        }
        positions[PageType.UNDETERMINED] = positions[PageType.REGULAR]
        return positions

    def _compute_grid_positions_for_type(self, page_layout: PageLayoutSettings, page_type: PageType) -> list[QPointF]:
        card_size = CardSizes.for_page_type(page_type)
        card_width = distance_to_rounded_px(card_size.width)
        card_height = distance_to_rounded_px(card_size.height)
        column_spacing = distance_to_rounded_px(page_layout.column_spacing)
        row_spacing = distance_to_rounded_px(page_layout.row_spacing)
        x_positions = self._compute_positions_on_axis(
            card_width, column_spacing, page_layout.compute_page_column_count(page_type))
        y_positions = self._compute_positions_on_axis(
            card_height, row_spacing, page_layout.compute_page_row_count(page_type))
        # NOTE: simply flipping the x sign implements right-to-left ordering: lambda point: (point.y(), -point.x())
        return sorted(
            starmap(QPointF, product(x_positions, y_positions)),
            key=lambda point: (point.y(), point.x())
        )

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

    @Slot(QModelIndex, QModelIndex, list)
    def on_data_changed(self, top_left: QModelIndex, bottom_right: QModelIndex, roles: list[ItemDataRole]):
        parent = top_left.parent()
        if not parent.isValid() or parent.row() != self.selected_page.row() or ItemDataRole.DisplayRole not in roles:
            # Ignore all events not regarding the currently shown page
            return
        card_items = self._card_items

        # Editing custom cards only changes single columns other than the Image column.
        # So multiple columns edited means the card was replaced and all affected rows needs to be replaced
        top, bottom = top_left.row(), bottom_right.row() + 1
        if top_left.column() < bottom_right.column():
            for row in range(top, bottom):
                logger.debug(f"Card {row} on the current page was replaced, replacing image.")
                current_item = card_items[row]
                current_item.setParentItem(None)
                card_items[row] = self.draw_card(top_left.siblingAtRow(row))
        # Editing the Image column only happens when the custom card corner style was toggled.
        elif top_left.column() == PageColumns.Image:
            for row in range(top, bottom):
                index = top_left.siblingAtRow(row)
                logger.debug(f"Update pixmap for custom card on {row=} on the current page")
                current_item = card_items[row]
                current_item.card_pixmap_item.setPixmap(index.data(ItemDataRole.DisplayRole))

    @Slot(QModelIndex, int, int)
    def on_rows_inserted(self, parent: QModelIndex, first: int, last: int):
        if not (_is_valid_page_index(parent) and parent.row() == self.selected_page.row()):
            return
        model = parent.model()
        if not self._card_items:
            # The page was previously empty. Update the page type
            card: Card = model.index(0, PageColumns.Image, parent).data(ItemDataRole.UserRole)
            self._page_type = PageType.OVERSIZED if card.size == CardSizes.OVERSIZED else PageType.REGULAR
        inserted_cards = last - first + 1
        needs_reorder = first + inserted_cards < self.document.rowCount(parent)
        logger.debug(f"Added {inserted_cards} cards to the currently shown page, drawing them.")

        for new in range(first, last + 1):
            card_item = self.draw_card(model.index(new, PageColumns.Image, parent))
            self._card_items.insert(new, card_item)
        if needs_reorder:
            logger.debug("Cards added in the middle of the page, re-order existing cards.")
            self._update_card_positions()
        self.update_card_bleeds()

    @Slot(QModelIndex, int, int)
    def on_rows_about_to_be_removed(self, parent: QModelIndex, first: int, last: int):
        if parent.isValid() and parent.row() == self.selected_page.row():
            # Remove the cards now, as the model indices are still valid and point to the correct cards
            logger.debug(f"Removing cards {first} to {last} from the current page.")
            items_to_delete: list[CardItem] = []
            for item in self._card_items:
                # Identify the cards by their internal index. The list position is arbitrary.
                # Update the positions of the remaining cards later, when their new position is known
                if first <= item.index.row() <= last:
                    item.setParentItem(None)
                    items_to_delete.append(item)
            for item in items_to_delete:
                self._card_items.remove(item)

    @Slot(QModelIndex)
    def on_rows_removed(self, parent: QModelIndex):
        if parent.isValid() and parent.row() == self.selected_page.row():
            self._update_card_positions()
            self.update_card_bleeds()

    @Slot(QModelIndex, int, int, QModelIndex)
    def on_rows_about_to_be_moved(self, parent: QModelIndex, start: int, end: int, destination: QModelIndex):
        source_page_row = parent.row()
        current_page_row = self.selected_page.row()
        destination_page_row = destination.row()
        if source_page_row == current_page_row != destination_page_row:
            # Cards moved away are treated as if they were deleted
            logger.debug("Cards moved away from the currently shown page, calling card removal handler.")
            self.on_rows_about_to_be_removed(parent, start, end)

    @Slot(QModelIndex, int, int, QModelIndex, int)
    def on_rows_moved(self, parent: QModelIndex, start: int, end: int, destination: QModelIndex, row: int):
        source_page_row = parent.row()
        current_page_row = self.selected_page.row()
        destination_page_row = destination.row()
        # Parent is valid, thus [start, end] point to cards on it
        if source_page_row != current_page_row == destination_page_row:
            # Cards moved onto the current page are treated as if they were added
            logger.debug("Cards moved onto the currently shown page, calling card insertion handler.")
            self.on_rows_inserted(destination, row, row + end - start)
        elif source_page_row == current_page_row:
            logger.debug("Card move affects the current page, updating positions.")
            self._update_card_positions()
        # Remaining cases are card moves happening "off-screen", so nothing has to be done on them.

    def update_card_bleeds(self):
        full_bleed = self.document.page_layout.card_bleed
        full_bleed_px = distance_to_rounded_px(full_bleed)
        inner_bleed_h_px = distance_to_rounded_px(min(self.document.page_layout.row_spacing / 2, full_bleed))
        inner_bleed_v_px = distance_to_rounded_px(min(self.document.page_layout.column_spacing / 2, full_bleed))
        column_count = self.column_count
        for item in self._card_items:
            neighbors = self._has_neighbors(item, column_count)
            item.bleeds.update_bleeds(
                inner_bleed_h_px if neighbors.top else full_bleed_px,
                inner_bleed_h_px if neighbors.bottom else full_bleed_px,
                inner_bleed_v_px if neighbors.left else full_bleed_px,
                inner_bleed_v_px if neighbors.right else full_bleed_px,
            )

    def _has_neighbors(self, item: CardItem, column_count: int) -> NeighborsPresent:
        index_row = item.index.row()
        cards_on_page = self.document.rowCount(self.selected_page)
        return NeighborsPresent(
            # There is a card above, iff the card's row > 1, i.e. there are at least column_count cards before it
            index_row >= column_count,
            # There is a card below, iff there are at least column_count more cards on the page
            index_row + column_count < cards_on_page,
            # There is a card on the left, iff the row modulo column_count is non-zero
            index_row % column_count > 0,
            # There is a card on the right, iff there is an additional card, and this is not on the right-most column.
            index_row % column_count + 1 != column_count and index_row + 1 < cards_on_page
        )
