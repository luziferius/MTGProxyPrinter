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

from PySide6.QtCore import Qt

import pytest
from hamcrest import *

from mtg_proxy_printer.model.document import Document
from mtg_proxy_printer.document_controller.card_actions import ActionAddCard, ActionRemoveCards
from mtg_proxy_printer.document_controller.page_actions import ActionNewPage
from mtg_proxy_printer.page_scene.enums import RenderMode
from mtg_proxy_printer.units_and_sizes import PageType, unit_registry as ur, Quantity, CardSizes
from mtg_proxy_printer.page_scene.cut_line_grid import CutLineGridItem

from tests.helpers import create_card_with_pixmap

ItemDataRole = Qt.ItemDataRole
mm = ur.mm


@pytest.mark.parametrize("page_type, spacing, expected", [
    (PageType.REGULAR, 0*mm, [0.0, 745.0, 1490.0, 2235.0]),
    (PageType.OVERSIZED, 0*mm, [0.0, 1040.0, 2080.0]),
    (PageType.REGULAR, 1*mm, [0.0, 745.0, 757.0, 1502.0, 1514.0, 2259.0]),
    (PageType.OVERSIZED, 1*mm, [0.0, 1040.0, 1052.0, 2092.0]),
])
def test_vertical_positions(
        document_light: Document, page_type: PageType, spacing: Quantity, expected: list[int]) -> None:
    grid = CutLineGridItem(document_light, page_type, RenderMode.ON_PAPER)
    grid.document.page_layout.column_spacing = spacing
    grid.document.page_layout_changed.emit(grid.document.page_layout)
    positions = [line.x() for line in grid._vertical_lines]
    assert_that(positions, contains_exactly(*expected), f"Got: {positions}")


@pytest.mark.parametrize("page_type, spacing, expected", [
    (PageType.REGULAR, 0*mm, [0.0, 1040.0, 2080.0, 3120.0]),
    (PageType.OVERSIZED, 0*mm, [0.0, 1490.0, 2980.0]),
    (PageType.REGULAR, 1*mm, [0.0, 1040.0, 1052.0, 2092.0, 2104.0, 3144.0]),
    (PageType.OVERSIZED, 1*mm, [0.0, 1490.0, 1502.0, 2992.0]),
])
def test_horizontal_positions(
        document_light: Document, page_type: PageType, spacing: Quantity, expected: list[int]) -> None:
    grid = CutLineGridItem(document_light, page_type, RenderMode.ON_PAPER)
    grid.document.page_layout.row_spacing = spacing
    grid.document.page_layout_changed.emit(grid.document.page_layout)
    positions = [line.y() for line in grid._horizontal_lines]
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


@pytest.mark.parametrize("cut_marker_style, page, grid_size, expected", [
    ("Solid", 0, PageType.REGULAR, True),
    ("Solid", 0, PageType.OVERSIZED, False),
    ("Solid", 0, PageType.UNDETERMINED, False),
    ("Solid", 1, PageType.REGULAR, False),
    ("Solid", 1, PageType.OVERSIZED, True),
    ("Solid", 1, PageType.UNDETERMINED, False),
    ("Solid", 2, PageType.REGULAR, False),
    ("Solid", 2, PageType.OVERSIZED, False),
    ("Solid", 2, PageType.UNDETERMINED, True),

    ("None", 0, PageType.REGULAR, False),
    ("None", 0, PageType.OVERSIZED, False),
    ("None", 0, PageType.UNDETERMINED, False),
    ("None", 1, PageType.REGULAR, False),
    ("None", 1, PageType.OVERSIZED, False),
    ("None", 1, PageType.UNDETERMINED, False),
    ("None", 2, PageType.REGULAR, False),
    ("None", 2, PageType.OVERSIZED, False),
    ("None", 2, PageType.UNDETERMINED, False),
])
def test_visibility(document_3_pages: Document, cut_marker_style: str, page: int, grid_size: PageType, expected) -> None:
    document_3_pages.page_layout.cut_marker_style = cut_marker_style
    grid = CutLineGridItem(document_3_pages, grid_size, RenderMode.ON_PAPER)
    document_3_pages.set_currently_edited_page(document_3_pages.pages[page])
    assert_that(grid.isVisible(), is_(expected))


@pytest.mark.parametrize("cut_marker_style, page_type, expected", [
    ("Solid", PageType.REGULAR, True),
    ("None", PageType.REGULAR, False),
    ("Solid", PageType.OVERSIZED, True),
    ("None", PageType.OVERSIZED, False),
])
def test_adding_card_updates_grid_visibility(document_3_pages: Document, cut_marker_style: str, page_type: PageType, expected: bool) -> None:
    document_3_pages.page_layout.cut_marker_style = cut_marker_style
    document_3_pages.set_currently_edited_page(document_3_pages.pages[2])
    previous_grid = CutLineGridItem(document_3_pages, PageType.UNDETERMINED, RenderMode.ON_PAPER)
    new_grid = CutLineGridItem(document_3_pages, page_type, RenderMode.ON_PAPER)
    card = create_card_with_pixmap("Card", CardSizes.for_page_type(page_type))
    ActionAddCard(card, target_page=2).apply(document_3_pages)
    assert_that(previous_grid.isVisible(), is_(False), "UNDETERMINED grid not properly hidden")
    assert_that(new_grid.isVisible(), is_(expected))


@pytest.mark.parametrize("cut_marker_style, page, expected", [
    ("Solid", 0, True),
    ("Solid", 1, True),
    ("None", 0, False),
    ("None", 1, False),
])
def test_removing_card_updates_grid_visibility(document_3_pages: Document, cut_marker_style: str, page: int, expected: bool) -> None:
    document_3_pages.page_layout.cut_marker_style = cut_marker_style
    document_3_pages.set_currently_edited_page(document_3_pages.pages[page])
    previous_grid = CutLineGridItem(document_3_pages, document_3_pages.index(page, 0).data(ItemDataRole.UserRole), RenderMode.ON_PAPER)
    new_grid = CutLineGridItem(document_3_pages, PageType.UNDETERMINED, RenderMode.ON_PAPER)
    ActionRemoveCards([0], page).apply(document_3_pages)
    assert_that(previous_grid.isVisible(), is_(False), "previous grid not properly hidden")
    assert_that(new_grid.isVisible(), is_(expected))


@pytest.mark.parametrize("page_type, column_spacing, expected", [
    (PageType.REGULAR, 0*mm, 3*745),
    (PageType.REGULAR, 1*mm, 3*745+2*12),
    (PageType.OVERSIZED, 0*mm, 2*1040),
    (PageType.OVERSIZED, 1*mm, 2*1040+1*12),
])
def test_grid_width(document_3_pages: Document, page_type: PageType, column_spacing: Quantity, expected: int) -> None:
    document_3_pages.page_layout.column_spacing = column_spacing
    grid = CutLineGridItem(document_3_pages, page_type, RenderMode.ON_PAPER)
    assert_that(grid.grid_width, is_(expected))
