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

import itertools
from unittest.mock import patch
from math import ceil

from hamcrest import *
import pytest

from pint import Quantity
from PySide6.QtGui import QPalette, QColorConstants, QImage, QColor, QPainter
from PySide6.QtCore import QPoint
from pytestqt.qtbot import QtBot

from mtg_proxy_printer.document_controller.replace_card import ActionReplaceCard
from mtg_proxy_printer.units_and_sizes import PageType, CardSizes, unit_registry
from mtg_proxy_printer.page_scene.page_scene import PageScene
from mtg_proxy_printer.page_scene.enums import RenderMode
from mtg_proxy_printer.document_controller.page_actions import ActionNewPage
from mtg_proxy_printer.document_controller.card_actions import ActionAddCard, ActionRemoveCards
from mtg_proxy_printer.document_controller.compact_document import ActionCompactDocument
from mtg_proxy_printer.model.document import Document

from tests.helpers import create_card_with_pixmap

PATH_PREFIX = "mtg_proxy_printer.ui.page_renderer.PageScene."
RenderHint = QPainter.RenderHint
ColorGroup = QPalette.ColorGroup
ColorRole = QPalette.ColorRole
mm = unit_registry.mm


@pytest.fixture(params=itertools.product(
    [RenderMode.ON_PAPER, RenderMode.ON_SCREEN],
    [True, False]))
def page_scene(request, document_light: Document):
    """Creates a PageScene in each available rendering mode"""
    render_mode, enable_text_items = request.param  # type: RenderMode, bool
    with patch.object(document_light.page_layout, "draw_page_numbers", enable_text_items), \
         patch.object(document_light.page_layout, "document_name", "Non-empty title" if enable_text_items else ""):
        scene = PageScene(document_light, render_mode)
        yield scene


@pytest.fixture()
def page_scene_document_3_pages(page_scene: PageScene) -> PageScene:
    document = page_scene.document
    ActionNewPage(0, count=2, content=[
        [create_card_with_pixmap("Regular", CardSizes.REGULAR)],
        [create_card_with_pixmap("Oversized", CardSizes.OVERSIZED)]
    ]).apply(document)
    return page_scene


def render_scene(scene: PageScene) -> QImage:
    scene.display_page(scene.document.get_current_page_index())
    image = QImage(ceil(scene.width()), ceil(scene.height()), QImage.Format.Format_ARGB32)
    image.fill(QColorConstants.Transparent)
    painter = QPainter(image)
    painter.setRenderHint(RenderHint.LosslessImageRendering, True)
    scene.render(painter)
    return image


@pytest.mark.parametrize("render_mode", [RenderMode.ON_PAPER, RenderMode.ON_SCREEN])
def test___init__does_not_add_text_items_if_disabled(document_light: Document, render_mode: RenderMode):
    with patch.object(document_light.page_layout, "draw_page_numbers", False), \
         patch.object(document_light.page_layout, "document_name", ""):
        scene = PageScene(document_light, render_mode)
    assert_that(scene.text_items, is_(empty()))


@pytest.mark.parametrize("render_mode", [RenderMode.ON_PAPER, RenderMode.ON_SCREEN])
def test___init__adds_text_items_if_enabled(document_light: Document, render_mode: RenderMode):
    with patch.object(document_light.page_layout, "draw_page_numbers", True), \
         patch.object(document_light.page_layout, "document_name", "Non-empty title"):
        scene = PageScene(document_light, render_mode)
    assert_that(scene.text_items, has_length(2))


@pytest.mark.parametrize("removed_range", [range(1), range(2), range(1, 3), range(9)])
def test_compacting_document_moves_cards_onto_currently_shown_page(page_scene: PageScene, removed_range: range):
    # Test for issue [b33546aa1cbd62f3e1e7852bfc89a206fed89501]. PageScene crashes when compacting a document
    # moves cards onto the currently shown page.

    # Setup
    document = page_scene.document
    page_capacity = document.page_layout.compute_page_card_capacity(PageType.REGULAR)
    card = create_card_with_pixmap("Something")
    document.apply(ActionAddCard(card, page_capacity*2))
    document.apply(ActionRemoveCards(removed_range, 0))
    # Verify no IndexError is raised when handling signals during:
    document.apply(ActionCompactDocument())

    assert_that(
        page_scene._card_grid._card_items,
        has_length(page_capacity)
    )


def test_setPalette_runs_without_exception(page_scene: PageScene):
    palette = QPalette()
    page_scene.setPalette(palette)


@pytest.mark.parametrize("color", [QColorConstants.Black, QColorConstants.Cyan])
@pytest.mark.parametrize("draw_sharp_corners", [True, False])
@pytest.mark.parametrize("card_bleed", [0*mm, 1*mm])
def test_sharp_corners(page_scene: PageScene, draw_sharp_corners: bool, color: QColor, card_bleed: Quantity):
    document = page_scene.document
    document.page_layout.draw_sharp_corners = draw_sharp_corners
    document.page_layout.card_bleed = card_bleed
    document.page_layout_changed.emit(document.page_layout)
    card = create_card_with_pixmap("Something", color=color)
    document.apply(ActionAddCard(card))

    pixmap_item = page_scene._card_grid._card_items[0].card_pixmap_item
    top_left = pixmap_item.scenePos().toPoint()
    right, down = QPoint(card.image_file.width()-1, 0), QPoint(0, card.image_file.height()-1)

    rendered = render_scene(page_scene)
    expected_color = color if draw_sharp_corners \
        else QColorConstants.Transparent if page_scene.render_mode == RenderMode.ON_PAPER \
        else page_scene.palette().color(ColorGroup.Active, ColorRole.Base)
    has_expected_color = is_(equal_to(expected_color))
    assert_that(rendered.pixelColor(top_left), has_expected_color, "Top left corner wrong")
    assert_that(rendered.pixelColor(top_left+right), has_expected_color, "Top right corner wrong")
    assert_that(rendered.pixelColor(top_left+down), has_expected_color, "Bottom left corner wrong")
    assert_that(rendered.pixelColor(top_left+right+down), has_expected_color, "Bottom right corner wrong")


@pytest.mark.parametrize("card_bleed", [0*mm, 1*mm])
def test_card_item_origin_equals_pixmap_origin(page_scene: PageScene, card_bleed: Quantity):
    document = page_scene.document
    document.page_layout.card_bleed = card_bleed
    document.page_layout_changed.emit(document.page_layout)
    card = create_card_with_pixmap("Something", color=QColorConstants.Black)
    document.apply(ActionAddCard(card))
    item = page_scene._card_grid._card_items[0]
    assert_that(
        item.scenePos(), is_(equal_to(item.card_pixmap_item.scenePos()))
    )


@pytest.mark.parametrize("color", [QColorConstants.Black, QColorConstants.Cyan])
@pytest.mark.parametrize("draw_sharp_corners", [False, True])
@pytest.mark.parametrize("card_bleed", [0*mm, 1*mm])
def test_card_bleed_with_single_card(
        page_scene: PageScene, draw_sharp_corners: bool, color: QColor, card_bleed: Quantity):
    document = page_scene.document
    document.page_layout.draw_sharp_corners = draw_sharp_corners
    document.page_layout.card_bleed = card_bleed
    document.page_layout_changed.emit(document.page_layout)
    document.apply(ActionAddCard(create_card_with_pixmap("Something", color=color)))

    size = CardSizes.REGULAR.as_qsize_px()
    right = QPoint(size.width() - 1, 0)
    down = QPoint(0, size.height() - 1)
    half_right, half_down = right/2, down/2
    h_1 = QPoint(1, 0)
    h_12 = QPoint(12, 0)
    h_13 = QPoint(13, 0)
    v_1 = QPoint(0, 1)
    v_12 = QPoint(0, 12)
    v_13 = QPoint(0, 13)

    top_left = page_scene._card_grid._card_items[0].scenePos().toPoint()
    top_right = top_left + right
    bottom_left = top_left + down
    bottom_right = top_left + right+down

    top_center = top_left + half_right
    left_center = top_left + half_down
    right_center = top_right + half_down
    bottom_center = bottom_left + half_right
    
    rendered = render_scene(page_scene)
    background_color = QColorConstants.Transparent if page_scene.render_mode == RenderMode.ON_PAPER \
        else page_scene.palette().color(ColorGroup.Active, ColorRole.Base)
    expected_color = color if card_bleed > 0*mm else background_color

    has_expected_color = is_(equal_to(expected_color))
    has_background_color = is_(equal_to(background_color))

    # Top border
    # Inner bleed edge
    assert_that(rendered.pixelColor(top_left - v_1), has_expected_color)
    assert_that(rendered.pixelColor(top_center - v_1), has_expected_color)
    assert_that(rendered.pixelColor(top_right - v_1), has_expected_color)
    # Outer bleed edge
    assert_that(rendered.pixelColor(top_left - v_12), has_expected_color)
    assert_that(rendered.pixelColor(top_center - v_12), has_expected_color)
    assert_that(rendered.pixelColor(top_right - v_12), has_expected_color)
    # Outside bleed
    assert_that(rendered.pixelColor(top_left - v_13), has_background_color)
    assert_that(rendered.pixelColor(top_center - v_13), has_background_color)
    assert_that(rendered.pixelColor(top_right - v_13), has_background_color)

    # Bottom border
    # Inner bleed edge
    assert_that(rendered.pixelColor(bottom_left + v_1), has_expected_color)
    assert_that(rendered.pixelColor(bottom_center + v_1), has_expected_color)
    assert_that(rendered.pixelColor(bottom_right + v_1), has_expected_color)
    # Outer bleed edge
    assert_that(rendered.pixelColor(bottom_left + v_12), has_expected_color)
    assert_that(rendered.pixelColor(bottom_center + v_12), has_expected_color)
    assert_that(rendered.pixelColor(bottom_right + v_12), has_expected_color)
    # Outside bleed
    assert_that(rendered.pixelColor(bottom_left + v_13), has_background_color)
    assert_that(rendered.pixelColor(bottom_center + v_13), has_background_color)
    assert_that(rendered.pixelColor(bottom_right + v_13), has_background_color)
    
    # Left border
    # Inner bleed edge
    assert_that(rendered.pixelColor(top_left - h_1), has_expected_color)
    assert_that(rendered.pixelColor(left_center - h_1), has_expected_color)
    assert_that(rendered.pixelColor(bottom_left - h_1), has_expected_color)
    # Outer bleed edge
    assert_that(rendered.pixelColor(top_left - h_12), has_expected_color)
    assert_that(rendered.pixelColor(left_center - h_12), has_expected_color)
    assert_that(rendered.pixelColor(bottom_left - h_12), has_expected_color)
    # Outside bleed
    assert_that(rendered.pixelColor(top_left - h_13), has_background_color)
    assert_that(rendered.pixelColor(left_center - h_13), has_background_color)
    assert_that(rendered.pixelColor(bottom_left - h_13), has_background_color)
    
    # Right border
    # Inner bleed edge
    assert_that(rendered.pixelColor(top_right + h_1), has_expected_color)
    assert_that(rendered.pixelColor(right_center + h_1), has_expected_color)
    assert_that(rendered.pixelColor(bottom_right + h_1), has_expected_color)
    # Outer bleed edge
    assert_that(rendered.pixelColor(top_right + h_12), has_expected_color)
    assert_that(rendered.pixelColor(right_center + h_12), has_expected_color)
    assert_that(rendered.pixelColor(bottom_right + h_12), has_expected_color)
    # Outside bleed
    assert_that(rendered.pixelColor(top_right + h_13), has_background_color)
    assert_that(rendered.pixelColor(right_center + h_13), has_background_color)
    assert_that(rendered.pixelColor(bottom_right + h_13), has_background_color)


@pytest.mark.parametrize("column_spacing", [0*mm, 1*mm])
def test_card_bleed_with_two_cards(page_scene: PageScene, column_spacing: Quantity):
    document = page_scene.document
    document.page_layout.draw_sharp_corners = True
    document.page_layout.card_bleed = 1*mm
    document.page_layout.column_spacing = column_spacing
    document.page_layout_changed.emit(document.page_layout)
    document.apply(ActionAddCard(create_card_with_pixmap("Left", color=QColorConstants.Black)))
    document.apply(ActionAddCard(create_card_with_pixmap("Right", color=QColorConstants.Cyan)))

    size = CardSizes.REGULAR.as_qsize_px()
    right = QPoint(size.width() - 1, 0)
    down = QPoint(0, size.height() - 1)
    half_right, half_down = right / 2, down / 2
    h_1 = QPoint(1, 0)
    h_6 = QPoint(6, 0)
    h_7 = QPoint(7, 0)
    h_12 = QPoint(12, 0)
    h_13 = QPoint(13, 0)
    v_1 = QPoint(0, 1)
    v_12 = QPoint(0, 12)
    v_13 = QPoint(0, 13)
    card_items = page_scene._card_grid._card_items
    top_left = card_items[0].scenePos().toPoint()
    top_right = top_left + right
    bottom_left = top_left + down
    bottom_right = top_left + right + down

    top_center = top_left + half_right
    left_center = top_left + half_down
    right_center = top_right + half_down
    bottom_center = bottom_left + half_right

    rendered = render_scene(page_scene)
    has_left_color = is_(equal_to(QColorConstants.Black))
    has_right_color = is_(equal_to(QColorConstants.Cyan))
    background_color = QColorConstants.Transparent if page_scene.render_mode == RenderMode.ON_PAPER \
        else page_scene.palette().color(ColorGroup.Active, ColorRole.Base)
    has_background_color = is_(equal_to(background_color))

    # Left card
    
    # Top border
    # Inner bleed edge
    assert_that(rendered.pixelColor(top_left - v_1), has_left_color)
    assert_that(rendered.pixelColor(top_center - v_1), has_left_color)
    assert_that(rendered.pixelColor(top_right - v_1), has_left_color)
    # Outer bleed edge
    assert_that(rendered.pixelColor(top_left - v_12), has_left_color)
    assert_that(rendered.pixelColor(top_center - v_12), has_left_color)
    assert_that(rendered.pixelColor(top_right - v_12), has_left_color)
    # Outside bleed
    assert_that(rendered.pixelColor(top_left - v_13), has_background_color)
    assert_that(rendered.pixelColor(top_center - v_13), has_background_color)
    assert_that(rendered.pixelColor(top_right - v_13), has_background_color)

    # Bottom border
    # Inner bleed edge
    assert_that(rendered.pixelColor(bottom_left + v_1), has_left_color)
    assert_that(rendered.pixelColor(bottom_center + v_1), has_left_color)
    assert_that(rendered.pixelColor(bottom_right + v_1), has_left_color)
    # Outer bleed edge
    assert_that(rendered.pixelColor(bottom_left + v_12), has_left_color)
    assert_that(rendered.pixelColor(bottom_center + v_12), has_left_color)
    assert_that(rendered.pixelColor(bottom_right + v_12), has_left_color)
    # Outside bleed
    assert_that(rendered.pixelColor(bottom_left + v_13), has_background_color)
    assert_that(rendered.pixelColor(bottom_center + v_13), has_background_color)
    assert_that(rendered.pixelColor(bottom_right + v_13), has_background_color)

    # Left border
    # Inner bleed edge
    assert_that(rendered.pixelColor(top_left - h_1), has_left_color)
    assert_that(rendered.pixelColor(left_center - h_1), has_left_color)
    assert_that(rendered.pixelColor(bottom_left - h_1), has_left_color)
    # Outer bleed edge
    assert_that(rendered.pixelColor(top_left - h_12), has_left_color)
    assert_that(rendered.pixelColor(left_center - h_12), has_left_color)
    assert_that(rendered.pixelColor(bottom_left - h_12), has_left_color)
    # Outside bleed
    assert_that(rendered.pixelColor(top_left - h_13), has_background_color)
    assert_that(rendered.pixelColor(left_center - h_13), has_background_color)
    assert_that(rendered.pixelColor(bottom_left - h_13), has_background_color)

    # Right border
    if column_spacing:
        # Inner bleed edge
        assert_that(rendered.pixelColor(top_right + h_1), has_left_color)
        assert_that(rendered.pixelColor(right_center + h_1), has_left_color)
        assert_that(rendered.pixelColor(bottom_right + h_1), has_left_color)
        # Outer bleed edge
        assert_that(rendered.pixelColor(top_right + h_6), has_left_color)
        assert_that(rendered.pixelColor(right_center + h_6), has_left_color)
        assert_that(rendered.pixelColor(bottom_right + h_6), has_left_color)
        # Outside bleed
        assert_that(rendered.pixelColor(top_right + h_7), has_right_color)
        assert_that(rendered.pixelColor(right_center + h_7), has_right_color)
        assert_that(rendered.pixelColor(bottom_right + h_7), has_right_color)
    else:
        assert_that(rendered.pixelColor(top_right + h_1), has_right_color)
        assert_that(rendered.pixelColor(right_center + h_1), has_right_color)
        assert_that(rendered.pixelColor(bottom_right + h_1), has_right_color)

    # Right card
    
    top_left = card_items[1].scenePos().toPoint()
    top_right = top_left + right
    bottom_left = top_left + down
    bottom_right = top_left + right + down

    top_center = top_left + half_right
    left_center = top_left + half_down
    right_center = top_right + half_down
    bottom_center = bottom_left + half_right

    # Top border
    # Inner bleed edge
    assert_that(rendered.pixelColor(top_left - v_1), has_right_color)
    assert_that(rendered.pixelColor(top_center - v_1), has_right_color)
    assert_that(rendered.pixelColor(top_right - v_1), has_right_color)
    # Outer bleed edge
    assert_that(rendered.pixelColor(top_left - v_12), has_right_color)
    assert_that(rendered.pixelColor(top_center - v_12), has_right_color)
    assert_that(rendered.pixelColor(top_right - v_12), has_right_color)
    # Outside bleed
    assert_that(rendered.pixelColor(top_left - v_13), has_background_color)
    assert_that(rendered.pixelColor(top_center - v_13), has_background_color)
    assert_that(rendered.pixelColor(top_right - v_13), has_background_color)

    # Bottom border
    # Inner bleed edge
    assert_that(rendered.pixelColor(bottom_left + v_1), has_right_color)
    assert_that(rendered.pixelColor(bottom_center + v_1), has_right_color)
    assert_that(rendered.pixelColor(bottom_right + v_1), has_right_color)
    # Outer bleed edge
    assert_that(rendered.pixelColor(bottom_left + v_12), has_right_color)
    assert_that(rendered.pixelColor(bottom_center + v_12), has_right_color)
    assert_that(rendered.pixelColor(bottom_right + v_12), has_right_color)
    # Outside bleed
    assert_that(rendered.pixelColor(bottom_left + v_13), has_background_color)
    assert_that(rendered.pixelColor(bottom_center + v_13), has_background_color)
    assert_that(rendered.pixelColor(bottom_right + v_13), has_background_color)

    # Left border
    if column_spacing:
        # Inner bleed edge
        assert_that(rendered.pixelColor(top_left - h_1), has_right_color)
        assert_that(rendered.pixelColor(left_center - h_1), has_right_color)
        assert_that(rendered.pixelColor(bottom_left - h_1), has_right_color)
        # Outer bleed edge
        assert_that(rendered.pixelColor(top_left - h_6), has_right_color)
        assert_that(rendered.pixelColor(left_center - h_6), has_right_color)
        assert_that(rendered.pixelColor(bottom_left - h_6), has_right_color)
        # Outside bleed
        assert_that(rendered.pixelColor(top_left - h_7-h_1), has_left_color)
        assert_that(rendered.pixelColor(left_center - h_7-h_1), has_left_color)
        assert_that(rendered.pixelColor(bottom_left - h_7-h_1), has_left_color)
    else:
        assert_that(rendered.pixelColor(top_left - h_1), has_left_color)
        assert_that(rendered.pixelColor(left_center - h_1), has_left_color)
        assert_that(rendered.pixelColor(bottom_left - h_1), has_left_color)

    # Right border
    # Inner bleed edge
    assert_that(rendered.pixelColor(top_right + h_1), has_right_color)
    assert_that(rendered.pixelColor(right_center + h_1), has_right_color)
    assert_that(rendered.pixelColor(bottom_right + h_1), has_right_color)
    # Outer bleed edge
    assert_that(rendered.pixelColor(top_right + h_12 - h_1), has_right_color)
    assert_that(rendered.pixelColor(right_center + h_12 - h_1), has_right_color)
    assert_that(rendered.pixelColor(bottom_right + h_12 - h_1), has_right_color)
    # Outside bleed
    assert_that(rendered.pixelColor(top_right + h_13), has_background_color)
    assert_that(rendered.pixelColor(right_center + h_13), has_background_color)
    assert_that(rendered.pixelColor(bottom_right + h_13), has_background_color)


def _card_origin_with_offset(scene: PageScene) -> QPoint:
    """Returns the card grid origin, plus a static offset so that coordinates fall into the card area"""
    return scene._card_grid.scenePos().toPoint() + QPoint(100, 100)


def _first_2_card_positions(scene: PageScene) -> tuple[QPoint, QPoint]:
    # Sample positions somewhere in the card image
    positions = scene._card_grid._card_positions[scene.document.currently_edited_page.page_type()]
    origin = _card_origin_with_offset(scene)
    card_1_pos = origin + positions[0].toPoint()
    card_2_pos = origin + positions[1].toPoint()
    return card_1_pos, card_2_pos


def test_replacing_card_does_not_affect_next_card(page_scene: PageScene):
    """Test for issue [00acdbaf12]. Switching a card printing breaks the next card on the page."""
    document = page_scene.document
    card_1_pos, card_2_pos = _first_2_card_positions(page_scene)
    cyan_card = create_card_with_pixmap("Cyan", color=QColorConstants.Cyan)
    magenta_card = create_card_with_pixmap("Magenta", color=QColorConstants.Magenta)
    # Setup: Have 2 copies of a card
    document.apply(ActionAddCard(cyan_card, 2))
    rendered = render_scene(page_scene)
    assert_that(rendered.pixelColor(card_1_pos), is_(equal_to(QColorConstants.Cyan)), "Setup failed")
    assert_that(rendered.pixelColor(card_2_pos), is_(equal_to(QColorConstants.Cyan)), "Setup failed")
    # Switch printing of the first card
    document.apply(ActionReplaceCard(magenta_card, 0, 0))
    rendered = render_scene(page_scene)
    assert_that(rendered.pixelColor(card_1_pos), is_(equal_to(QColorConstants.Magenta)), "Setup failed, card not replaced")
    assert_that(rendered.pixelColor(card_2_pos), is_(equal_to(QColorConstants.Cyan)), "Rendering broken")
    # This breaks the rendering. The second card disappears completely
    document.undo()
    rendered = render_scene(page_scene)
    assert_that(rendered.pixelColor(card_1_pos), is_(equal_to(QColorConstants.Cyan)), "Rendering broken")
    assert_that(rendered.pixelColor(card_2_pos), is_(equal_to(QColorConstants.Cyan)), "Rendering broken")


def test_replacing_card_does_not_affect_next_card_2(page_scene: PageScene, qtbot: QtBot):
    """Switching a card printing twice breaks the next card on the page."""
    document = page_scene.document
    from PySide6.QtWidgets import QGraphicsView, QApplication
    from PySide6.QtCore import Qt
    renderer = QGraphicsView()
    renderer.setScene(page_scene)
    renderer.fitInView(page_scene.sceneRect(), Qt.AspectRatioMode.KeepAspectRatio)
    qtbot.addWidget(renderer)
    page_scene.display_page(document.get_current_page_index())
    with qtbot.wait_exposed(renderer):
        renderer.show()
    QApplication.processEvents(); QApplication.processEvents()
    card_1_pos, card_2_pos = _first_2_card_positions(page_scene)

    cyan_card = create_card_with_pixmap("Cyan", color=QColorConstants.Cyan)
    magenta_card = create_card_with_pixmap("Magenta", color=QColorConstants.Magenta)
    # Setup: Have 2 copies of a card
    document.apply(ActionAddCard(cyan_card, 2))
    QApplication.processEvents(); QApplication.processEvents()
    rendered = render_scene(page_scene)
    assert_that(rendered.pixelColor(card_1_pos), is_(equal_to(QColorConstants.Cyan)), "Setup failed")
    assert_that(rendered.pixelColor(card_2_pos), is_(equal_to(QColorConstants.Cyan)), "Setup failed")
    # Switch printing of the first card
    document.apply(ActionReplaceCard(magenta_card, 0, 0))
    QApplication.processEvents(); QApplication.processEvents()
    rendered = render_scene(page_scene)
    assert_that(rendered.pixelColor(card_1_pos), is_(equal_to(QColorConstants.Magenta)), "Setup failed, card not replaced")
    assert_that(rendered.pixelColor(card_2_pos), is_(equal_to(QColorConstants.Cyan)), "Rendering broken")
    # This breaks the rendering. The second card disappears completely
    document.apply(ActionReplaceCard(cyan_card, 0, 0))
    QApplication.processEvents(); QApplication.processEvents()
    rendered = render_scene(page_scene)
    assert_that(rendered.pixelColor(card_1_pos), is_(equal_to(QColorConstants.Cyan)), "Rendering broken")
    assert_that(rendered.pixelColor(card_2_pos), is_(equal_to(QColorConstants.Cyan)), "Rendering broken")


@pytest.mark.parametrize("page", [0, 1, 2])
def test_grid_centering(page_scene_document_3_pages: PageScene, page: int):
    scene = page_scene_document_3_pages
    document = scene.document
    document.set_currently_edited_page(document.pages[page])
    grid = scene._card_grid
    assert_that(
        grid.x()+grid.grid_width/2,
        is_(close_to(scene.width()/2, 0.5)),
        "Grid not centered."
    )
