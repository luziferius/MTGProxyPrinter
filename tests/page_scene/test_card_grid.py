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

from PySide6.QtCore import Qt, QPointF as P

import pytest
from hamcrest import *

from mtg_proxy_printer.document_controller.card_actions import ActionAddCard
from mtg_proxy_printer.document_controller.page_actions import ActionNewPage
from mtg_proxy_printer.model.document import Document
from mtg_proxy_printer.page_scene.enums import RenderMode
from mtg_proxy_printer.units_and_sizes import PageType, unit_registry as ur, Quantity, CardSizes
from mtg_proxy_printer.page_scene.card_grid import CardGridItem

from tests.helpers import create_card_with_pixmap
ItemDataRole = Qt.ItemDataRole
mm = ur.mm


@pytest.mark.parametrize("page_type, row_spacing, column_spacing, expected", [
    (PageType.REGULAR, 0*mm, 0*mm,
     [P(0, 0), P(745, 0), P(1490, 0), P(0, 1040), P(745, 1040), P(1490, 1040), P(0, 2080), P(745, 2080), P(1490, 2080), ]),
    (PageType.REGULAR, 0*mm, 1*mm,
     [P(0, 0), P(757, 0), P(1514, 0), P(0, 1040), P(757, 1040), P(1514, 1040), P(0, 2080), P(757, 2080), P(1514, 2080), ]),
    (PageType.REGULAR, 1*mm, 0*mm,
     [P(0, 0), P(745, 0), P(1490, 0), P(0, 1052), P(745, 1052), P(1490, 1052), P(0, 2104), P(745, 2104), P(1490, 2104), ]),

    (PageType.OVERSIZED, 0*mm, 0*mm,
     [P(0, 0), P(1040, 0), P(0, 1490), P(1040, 1490), ]),
    (PageType.OVERSIZED, 0*mm, 1*mm,
     [P(0, 0), P(1052, 0), P(0, 1490), P(1052, 1490), ]),
    (PageType.OVERSIZED, 1*mm, 0*mm,
     [P(0, 0), P(1040, 0), P(0, 1502), P(1040, 1502), ]),
])
def test_vertical_positions(
        document_light: Document, page_type: PageType, row_spacing: Quantity, column_spacing: Quantity, expected: list[P]) -> None:
    grid = CardGridItem(document_light, None, RenderMode.ON_PAPER)
    layout = grid.document.page_layout
    layout.column_spacing = column_spacing
    layout.row_spacing = row_spacing
    grid.document.page_layout_changed.emit(layout)
    positions = grid._card_positions[page_type]
    assert_that(positions, contains_exactly(*expected), f"Got: {positions}")


@pytest.fixture()
def document_3_pages(document_light: Document) -> Document:
    ActionAddCard(create_card_with_pixmap("Regular", CardSizes.REGULAR)).apply(document_light)
    ActionAddCard(create_card_with_pixmap("Oversized", CardSizes.OVERSIZED)).apply(document_light)
    ActionNewPage().apply(document_light)
    assert_that(document_light.rowCount(), is_(3), "Test setup failed")
    assert_that(document_light.pages[0].page_type(), is_(PageType.REGULAR), "Test setup failed")
    assert_that(document_light.pages[1].page_type(), is_(PageType.OVERSIZED), "Test setup failed")
    assert_that(document_light.pages[2].page_type(), is_(PageType.UNDETERMINED), "Test setup failed")
    return document_light


@pytest.mark.parametrize("page, column_spacing, expected", [
    (0, 0*mm, 3*745),
    (0, 1*mm, 3*745+2*12),
    (1, 0*mm, 2*1040),
    (1, 1*mm, 2*1040+1*12),
    (2, 0*mm, 3*745),
    (2, 1*mm, 3*745+2*12),
])
def test_grid_width(document_3_pages: Document, page: int, column_spacing: Quantity, expected: int) -> None:
    grid = CardGridItem(document_3_pages, None, RenderMode.ON_PAPER)
    document_3_pages.set_currently_edited_page(document_3_pages.pages[page])
    layout = grid.document.page_layout
    layout.column_spacing = column_spacing
    grid.document.page_layout_changed.emit(layout)
    grid.display_page(document_3_pages.get_current_page_index())
    assert_that(grid.grid_width, is_(equal_to(expected)))

