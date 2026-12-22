"""Regression for text-only items whose images arrive after initial layout."""
from PySide6 import QtCore as C, QtGui as G, QtWidgets as W
from PySide6.QtTest import QTest

from src.filmstrip import Filmstrip


def settle(app, view):
    view.doItemsLayout()
    app.processEvents()
    QTest.qWait(30)
    app.processEvents()


def rendered_color(view, point):
    shot = view.viewport().grab()
    scale = shot.devicePixelRatio()
    im = shot.toImage()
    return im.pixelColor(round(point.x() * scale), round(point.y() * scale))


def test_async_thumbnail_geometry_and_checkboxes(monkeypatch):
    monkeypatch.setenv("QT_QPA_PLATFORM", "offscreen")
    app = W.QApplication.instance() or W.QApplication([])
    strip = Filmstrip()
    strip.resize(720, strip.height())
    for i in range(40):
        item = W.QListWidgetItem(f"테스트_{i:04}.ARW", strip)
        item.setFlags(item.flags() | C.Qt.ItemIsUserCheckable)
    strip.show()
    settle(app, strip)
    item = strip.item(0)
    # Late arrivals: before this point the list had text only.
    landscape = G.QPixmap(160, 112)
    landscape.fill(G.QColor("#e23535"))
    portrait = G.QPixmap(80, 140)
    portrait.fill(G.QColor("#35e235"))
    item.setIcon(G.QIcon(landscape))
    item.setCheckState(C.Qt.Unchecked)
    strip.item(1).setIcon(G.QIcon(portrait))
    strip.item(1).setCheckState(C.Qt.Checked)
    for index, (w, h) in enumerate(strip.SIZES):
        strip.set_thumbnail_size(index)
        strip.setCurrentRow(0)
        strip.scrollToItem(item, W.QAbstractItemView.PositionAtTop)
        settle(app, strip)
        rect = strip.visualItemRect(item)
        assert rect.height() >= h + 55, (index, rect, strip.gridSize())
        card, image, filename, check = strip.itemDelegate().geometry(rect)
        assert strip.viewport().rect().contains(card), (index, card, strip.viewport().rect())
        assert card.contains(image) and card.contains(filename) and card.contains(check)
        # Verify paint output, not just the layout rectangle: center and lower
        # half of the actual image remain visible when the icon arrives late.
        for pt in (image.center(), C.QPoint(image.center().x(), image.bottom() - 12)):
            color = rendered_color(strip, pt)
            assert color.red() > 180 and color.green() < 90, (index, pt, color.name())
        second = strip.visualItemRect(strip.item(1))
        if strip.viewport().rect().contains(second):
            _, photo2, _, _ = strip.itemDelegate().geometry(second)
            color = rendered_color(strip, photo2.center())
            assert color.green() > 180 and color.red() < 90, color.name()
        item.setCheckState(C.Qt.Unchecked)
        QTest.mouseClick(strip.viewport(), C.Qt.LeftButton, pos=check.center())
        assert item.checkState() == C.Qt.Checked, (index, check)
        QTest.mouseClick(strip.viewport(), C.Qt.LeftButton, pos=check.center())
        assert item.checkState() == C.Qt.Unchecked
    strip.horizontalScrollBar().setValue(strip.horizontalScrollBar().maximum())
    settle(app, strip)
    assert strip.first_visible_row() > 0
    strip.close()
