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

import pytest
from hamcrest import *

from mtg_proxy_printer.model.document import Document
from mtg_proxy_printer.page_scene.enums import RenderMode
from mtg_proxy_printer.units_and_sizes import PageType, unit_registry as ur, Quantity
from mtg_proxy_printer.page_scene.cut_line_grid import CutLineGridItem


def _create_grid(document: Document, page_type: PageType) -> CutLineGridItem:
    return CutLineGridItem(document, page_type, RenderMode.ON_PAPER)


@pytest.mark.parametrize("page_type, spacing, expected", [
    (PageType.REGULAR, 0*ur.mm, [0.0, 745.0, 1490.0, 2235.0]),
    (PageType.OVERSIZED, 0*ur.mm, [0.0, 1040.0, 2080.0]),
    (PageType.REGULAR, 1*ur.mm, [0.0, 745.0, 757.0, 1502.0, 1514.0, 2259.0]),
    (PageType.OVERSIZED, 1*ur.mm, [0.0, 1040.0, 1052.0, 2092.0]),
])
def test_vertical_positions(
        document_light: Document, page_type: PageType, spacing: Quantity, expected: list[int]) -> None:
    grid = _create_grid(document_light, page_type)
    grid.document.page_layout.column_spacing = spacing
    grid.document.page_layout_changed.emit(grid.document.page_layout)
    positions = [line.x() for line in grid._vertical_lines]
    assert_that(positions, contains_exactly(*expected), f"Got: {positions}")


@pytest.mark.parametrize("page_type, spacing, expected", [
    (PageType.REGULAR, 0*ur.mm, [0.0, 1040.0, 2080.0, 3120.0]),
    (PageType.OVERSIZED, 0*ur.mm, [0.0, 1490.0, 2980.0]),
    (PageType.REGULAR, 1*ur.mm, [0.0, 1040.0, 1052.0, 2092.0, 2104.0, 3144.0]),
    (PageType.OVERSIZED, 1*ur.mm, [0.0, 1490.0, 1502.0, 2992.0]),
])
def test_horizontal_positions(
        document_light: Document, page_type: PageType, spacing: Quantity, expected: list[int]) -> None:
    grid = _create_grid(document_light, page_type)
    grid.document.page_layout.row_spacing = spacing
    grid.document.page_layout_changed.emit(grid.document.page_layout)
    positions = [line.y() for line in grid._horizontal_lines]
    assert_that(positions, contains_exactly(*expected), f"Got: {positions}")
