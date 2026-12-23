"""A fixed-height, virtualized thumbnail strip.

The stock QListWidget icon delegate may cache the height of a text-only item
before asynchronous thumbnail and check-state data arrive. Own the geometry
and painting so filling an icon later cannot shrink or clip a cell.
"""
from PySide6 import QtCore as C, QtGui as G, QtWidgets as W


class FilmstripDelegate(W.QStyledItemDelegate):
    def __init__(self, view):
        super().__init__(view)
        self.view = view

    def sizeHint(self, option, index):
        return self.view.gridSize()

    def geometry(self, rect):
        card = rect.adjusted(3, 3, -3, -3)
        image = C.QRect(card.left() + 5, card.top() + 5,
                        card.width() - 10, self.view.iconSize().height())
        name = C.QRect(image.left(), image.bottom() + 3, image.width(), 20)
        check = C.QRect(image.left(), name.bottom() + 1, image.width(), 22)
        return card, image, name, check

    def paint(self, painter, option, index):
        card, image, name, check = self.geometry(option.rect)
        selected = bool(option.state & W.QStyle.State_Selected)
        painter.save()
        painter.setClipRect(option.rect)
        painter.setRenderHint(G.QPainter.Antialiasing, True)
        painter.setRenderHint(G.QPainter.SmoothPixmapTransform, True)
        painter.setPen(G.QPen(G.QColor("#a9daca" if selected else "#353a41"), 1))
        painter.setBrush(G.QColor("#30433f" if selected else "#24272c"))
        painter.drawRoundedRect(card, 5, 5)
        painter.fillRect(image, G.QColor("#121416"))

        icon = index.data(C.Qt.DecorationRole)
        if isinstance(icon, G.QIcon) and not icon.isNull():
            pix = icon.pixmap(image.size())
            if not pix.isNull():
                size = pix.size().scaled(image.size(), C.Qt.KeepAspectRatio)
                target = C.QRect(C.QPoint(0, 0), size)
                target.moveCenter(image.center())
                painter.drawPixmap(target, pix)
        else:
            painter.setPen(G.QColor("#a0a5ad"))
            painter.drawText(image, C.Qt.AlignCenter, "불러오는 중")

        painter.setFont(option.font)
        painter.setPen(G.QColor("#f0f4f6"))
        label = str(index.data(C.Qt.DisplayRole) or "")
        label = option.fontMetrics.elidedText(label, C.Qt.ElideMiddle, name.width())
        painter.drawText(name, C.Qt.AlignCenter, label)

        state = index.data(C.Qt.CheckStateRole)
        if state is not None:
            checked = C.Qt.CheckState(state) == C.Qt.Checked
            box = C.QRect(check.left() + 2, check.top() + 3, 16, 16)
            painter.setPen(G.QPen(G.QColor("#a9daca" if checked else "#a0a5ad"), 1))
            painter.setBrush(G.QColor("#a9daca" if checked else "#17191c"))
            painter.drawRoundedRect(box, 3, 3)
            if checked:
                painter.setPen(G.QPen(G.QColor("#152822"), 2))
                painter.drawLine(box.left() + 3, box.top() + 8, box.left() + 7, box.top() + 12)
                painter.drawLine(box.left() + 7, box.top() + 12, box.left() + 13, box.top() + 4)
            text_rect = check.adjusted(24, 0, 0, 0)
            painter.setPen(G.QColor("#e2e5e9"))
            painter.drawText(text_rect, C.Qt.AlignVCenter | C.Qt.AlignLeft, "저장 선택")
        painter.restore()

    def editorEvent(self, event, model, option, index):
        if not self.view.save_selection_enabled:
            return False
        state = index.data(C.Qt.CheckStateRole)
        flags = index.flags()
        if state is None or not (flags & C.Qt.ItemIsEnabled and flags & C.Qt.ItemIsUserCheckable):
            return False
        kind = event.type()
        if kind in (C.QEvent.MouseButtonPress, C.QEvent.MouseButtonRelease, C.QEvent.MouseButtonDblClick):
            if event.button() != C.Qt.LeftButton or not self.geometry(option.rect)[3].contains(event.position().toPoint()):
                return False
            if kind != C.QEvent.MouseButtonRelease:
                return True
        elif kind == C.QEvent.KeyPress and event.key() in (C.Qt.Key_Space, C.Qt.Key_Select):
            pass
        else:
            return False
        next_state = C.Qt.Unchecked if C.Qt.CheckState(state) == C.Qt.Checked else C.Qt.Checked
        return model.setData(index, next_state.value, C.Qt.CheckStateRole)


class Filmstrip(W.QListWidget):
    SIZES = ((110, 78), (160, 112), (216, 152))

    def __init__(self, parent=None):
        super().__init__(parent)
        self.save_selection_enabled = True
        self.setViewMode(W.QListView.IconMode)
        self.setMovement(W.QListView.Static)
        self.setWrapping(False)
        self.setFlow(W.QListView.LeftToRight)
        self.setResizeMode(W.QListView.Adjust)
        self.setHorizontalScrollMode(W.QAbstractItemView.ScrollPerPixel)
        self.setHorizontalScrollBarPolicy(C.Qt.ScrollBarAlwaysOn)
        self.setVerticalScrollBarPolicy(C.Qt.ScrollBarAlwaysOff)
        self.setLayoutMode(W.QListView.Batched)
        self.setBatchSize(100)
        self.setSpacing(0)
        self.setUniformItemSizes(True)
        self.setWordWrap(False)
        self.setItemDelegate(FilmstripDelegate(self))
        self.set_thumbnail_size(1)

    def set_thumbnail_size(self, index):
        w, h = self.SIZES[index]
        self.setIconSize(C.QSize(w, h))
        self.setGridSize(C.QSize(w + 20, h + 62))
        extent = self.style().pixelMetric(W.QStyle.PM_ScrollBarExtent, None, self)
        self.setFixedHeight(self.gridSize().height() + max(16, extent) + 8)
        self.doItemsLayout()
        if self.currentItem():
            self.scrollToItem(self.currentItem(), W.QAbstractItemView.EnsureVisible)
        self.viewport().update()

    def first_visible_row(self):
        # A partially visible first card is still a candidate for lazy loading.
        for x in (2, 12, 30, 60):
            row = self.indexAt(C.QPoint(x, 10)).row()
            if row >= 0:
                return row
        return min(max(0, self.count() - 1),
                   self.horizontalScrollBar().value() // max(1, self.gridSize().width()))
