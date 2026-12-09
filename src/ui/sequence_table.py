"""Print-order table: drag to reorder, edit occurrences inline."""

from __future__ import annotations

from pathlib import Path

from PySide6.QtCore import QModelIndex, QRect, QRectF, QSize, Qt, QTimer, Signal
from PySide6.QtGui import QColor, QFont, QPainter, QPen
from PySide6.QtWidgets import (
    QAbstractItemView, QAbstractSpinBox, QFrame, QHeaderView, QSpinBox, QStyle,
    QStyledItemDelegate, QStyleOptionViewItem, QTreeWidget, QTreeWidgetItem,
)

import gcode_meta
from ui import icons, theme

COL_RANK, COL_FILE, COL_TIME, COL_FIL, COL_COUNT = 0, 1, 2, 3, 4
MAX_OCCURRENCES = 999
ROW_HEIGHT = 46
PATH_ROLE = Qt.ItemDataRole.UserRole


def _blank_background(delegate: QStyledItemDelegate, painter: QPainter,
                      option: QStyleOptionViewItem, index: QModelIndex) -> None:
    """Paint hover / selection background of a cell without its text."""
    opt = QStyleOptionViewItem(option)
    delegate.initStyleOption(opt, index)
    opt.text = ""
    widget = opt.widget
    style = widget.style() if widget is not None else None
    if style is not None:
        style.drawControl(QStyle.ControlElement.CE_ItemViewItem, opt, painter, widget)


class RankDelegate(QStyledItemDelegate):
    """Drag handle + row number."""

    def paint(self, painter, option, index):
        _blank_background(self, painter, option, index)
        t = theme.tokens()
        r = option.rect
        painter.save()
        painter.setRenderHint(QPainter.RenderHint.Antialiasing)
        handle = icons.pixmap("drag", t.outline, 18)
        painter.drawPixmap(r.left() + 10, r.center().y() - 9, handle)
        painter.setPen(QColor(t.muted))
        f = QFont(option.font)
        f.setWeight(QFont.Weight.DemiBold)
        painter.setFont(f)
        text_rect = QRect(r.left() + 32, r.top(), r.width() - 36, r.height())
        painter.drawText(text_rect, Qt.AlignmentFlag.AlignVCenter | Qt.AlignmentFlag.AlignLeft,
                         str(index.data(Qt.ItemDataRole.DisplayRole)))
        painter.restore()

    def sizeHint(self, option, index):  # noqa: N802
        return QSize(72, ROW_HEIGHT)


class FileDelegate(QStyledItemDelegate):
    def sizeHint(self, option, index):  # noqa: N802
        hint = super().sizeHint(option, index)
        return QSize(hint.width(), ROW_HEIGHT)


class MutedDelegate(QStyledItemDelegate):
    """Secondary value (slicer estimate), right-aligned in the muted color."""

    def paint(self, painter, option, index):
        _blank_background(self, painter, option, index)
        painter.save()
        painter.setPen(QColor(theme.tokens().muted))
        painter.setFont(option.font)
        painter.drawText(option.rect.adjusted(6, 0, -12, 0),
                         Qt.AlignmentFlag.AlignVCenter | Qt.AlignmentFlag.AlignRight,
                         str(index.data(Qt.ItemDataRole.DisplayRole) or ""))
        painter.restore()

    def sizeHint(self, option, index):  # noqa: N802
        return QSize(96, ROW_HEIGHT)


class CountDelegate(QStyledItemDelegate):
    """Occurrence count drawn as an outlined box (filled when > 0)."""

    BOX = QSize(64, 30)

    def _box(self, rect: QRect) -> QRect:
        return QRect(rect.center().x() - self.BOX.width() // 2,
                     rect.center().y() - self.BOX.height() // 2,
                     self.BOX.width(), self.BOX.height())

    def paint(self, painter, option, index):
        _blank_background(self, painter, option, index)
        t = theme.tokens()
        value = int(index.data(Qt.ItemDataRole.DisplayRole) or 0)
        box = QRectF(self._box(option.rect)).adjusted(0.5, 0.5, -0.5, -0.5)
        painter.save()
        painter.setRenderHint(QPainter.RenderHint.Antialiasing)
        if value > 0:
            painter.setPen(QPen(QColor(t.fg), 1))
            painter.setBrush(QColor(t.fg))
        else:
            painter.setPen(QPen(QColor(t.outline), 1))
            painter.setBrush(Qt.BrushStyle.NoBrush)
        painter.drawRoundedRect(box, 10, 10)
        f = QFont(option.font)
        f.setWeight(QFont.Weight.Bold)
        painter.setFont(f)
        painter.setPen(QColor(t.bg if value > 0 else t.muted))
        painter.drawText(box, Qt.AlignmentFlag.AlignCenter, str(value))
        painter.restore()

    def sizeHint(self, option, index):  # noqa: N802
        return QSize(140, ROW_HEIGHT)

    def createEditor(self, parent, option, index):  # noqa: N802
        spin = QSpinBox(parent)
        spin.setObjectName("CellSpin")
        spin.setRange(0, MAX_OCCURRENCES)
        spin.setAlignment(Qt.AlignmentFlag.AlignCenter)
        spin.setButtonSymbols(QAbstractSpinBox.ButtonSymbols.NoButtons)
        spin.setAccessibleName("Occurrences")
        return spin

    def setEditorData(self, editor, index):  # noqa: N802
        editor.setValue(int(index.data(Qt.ItemDataRole.DisplayRole) or 0))
        editor.selectAll()

    def setModelData(self, editor, model, index):  # noqa: N802
        editor.interpretText()
        model.setData(index, int(editor.value()), Qt.ItemDataRole.DisplayRole)

    def updateEditorGeometry(self, editor, option, index):  # noqa: N802
        editor.setGeometry(self._box(option.rect).adjusted(-6, -2, 6, 2))


class SequenceTable(QTreeWidget):
    """Flat list of (file, occurrences) rows in print order."""

    changed = Signal()
    urls_dropped = Signal(list)  # list[Path] dropped from outside the app

    def __init__(self, parent=None):
        super().__init__(parent)
        self.setColumnCount(5)
        self.setHeaderLabels(["#", "File", "Time", "Filament", "Occurrences"])
        self.setRootIsDecorated(False)
        self.setUniformRowHeights(True)
        self.setAllColumnsShowFocus(True)
        self.setSelectionMode(QAbstractItemView.SelectionMode.SingleSelection)
        self.setEditTriggers(QAbstractItemView.EditTrigger.NoEditTriggers)
        self.setDragEnabled(True)
        self.setAcceptDrops(True)
        self.viewport().setAcceptDrops(True)
        self.setDropIndicatorShown(True)
        self.setDragDropMode(QAbstractItemView.DragDropMode.InternalMove)
        self.setDefaultDropAction(Qt.DropAction.MoveAction)
        self.setDragDropOverwriteMode(False)
        self.setVerticalScrollMode(QAbstractItemView.ScrollMode.ScrollPerPixel)
        self.setFrameShape(QFrame.Shape.NoFrame)
        self.invisibleRootItem().setFlags(
            Qt.ItemFlag.ItemIsEnabled | Qt.ItemFlag.ItemIsDropEnabled)

        self.setItemDelegateForColumn(COL_RANK, RankDelegate(self))
        self.setItemDelegateForColumn(COL_FILE, FileDelegate(self))
        self.setItemDelegateForColumn(COL_TIME, MutedDelegate(self))
        self.setItemDelegateForColumn(COL_FIL, MutedDelegate(self))
        self.setItemDelegateForColumn(COL_COUNT, CountDelegate(self))

        header = self.header()
        header.setStretchLastSection(False)
        header.setSectionsMovable(False)
        header.setSectionResizeMode(COL_RANK, QHeaderView.ResizeMode.Fixed)
        header.setSectionResizeMode(COL_FILE, QHeaderView.ResizeMode.Stretch)
        for col, width in ((COL_TIME, 96), (COL_FIL, 96), (COL_COUNT, 140)):
            header.setSectionResizeMode(col, QHeaderView.ResizeMode.Fixed)
            header.resizeSection(col, width)
        header.resizeSection(COL_RANK, 72)
        header.setDefaultAlignment(Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignVCenter)
        self.headerItem().setTextAlignment(COL_COUNT, Qt.AlignmentFlag.AlignCenter)
        for col in (COL_TIME, COL_FIL):
            self.headerItem().setTextAlignment(col, Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignVCenter)

        self.itemDoubleClicked.connect(self._on_double_click)
        self.itemChanged.connect(self._on_item_changed)
        theme.manager().changed.connect(lambda *_: self.viewport().update())

    # ------------------------------------------------------------------ data

    def set_rows(self, rows: list[tuple[Path, int]], metas: dict | None = None) -> None:
        """``metas``: {path: FileMeta} for the Time and Filament columns."""
        metas = metas or {}
        self.blockSignals(True)
        try:
            self.clear()
            flags = (Qt.ItemFlag.ItemIsSelectable | Qt.ItemFlag.ItemIsEnabled
                     | Qt.ItemFlag.ItemIsDragEnabled | Qt.ItemFlag.ItemIsEditable
                     | Qt.ItemFlag.ItemNeverHasChildren)
            for rank, (path, count) in enumerate(rows, start=1):
                item = QTreeWidgetItem()
                item.setData(COL_RANK, Qt.ItemDataRole.DisplayRole, rank)
                item.setText(COL_FILE, path.name)
                item.setToolTip(COL_FILE, path.name)
                item.setData(COL_FILE, PATH_ROLE, str(path))
                meta = metas.get(path)
                if meta is not None:
                    item.setText(COL_TIME, gcode_meta.format_duration(meta.time_s))
                    item.setText(COL_FIL, gcode_meta.format_mass(meta.filament_g))
                    if meta.filament_g_derived:
                        item.setToolTip(COL_FIL, "Derived from the filament length, density and diameter stated in the file")
                    if meta.time_s is None:
                        item.setToolTip(COL_TIME, "The file states no print time estimate")
                item.setData(COL_COUNT, Qt.ItemDataRole.DisplayRole, int(count))
                item.setFlags(flags)
                self.addTopLevelItem(item)
        finally:
            self.blockSignals(False)
        self.changed.emit()

    def rows(self) -> list[tuple[Path, int]]:
        out = []
        for i in range(self.topLevelItemCount()):
            item = self.topLevelItem(i)
            out.append((Path(item.data(COL_FILE, PATH_ROLE)),
                        int(item.data(COL_COUNT, Qt.ItemDataRole.DisplayRole) or 0)))
        return out

    def parts_per_cycle(self) -> int:
        return sum(count for _, count in self.rows())

    # ---------------------------------------------------------------- editing

    def _on_double_click(self, item: QTreeWidgetItem, column: int) -> None:
        if column == COL_COUNT:
            self.editItem(item, COL_COUNT)

    def _on_item_changed(self, item: QTreeWidgetItem, column: int) -> None:
        if column == COL_COUNT:
            self.changed.emit()

    def _bump(self, delta: int) -> None:
        item = self.currentItem()
        if item is None:
            return
        value = int(item.data(COL_COUNT, Qt.ItemDataRole.DisplayRole) or 0)
        new = max(0, min(MAX_OCCURRENCES, value + delta))
        item.setData(COL_COUNT, Qt.ItemDataRole.DisplayRole, new)

    def keyPressEvent(self, event):  # noqa: N802
        key = event.key()
        item = self.currentItem()
        if item is not None and self.state() != QAbstractItemView.State.EditingState:
            if key in (Qt.Key.Key_Return, Qt.Key.Key_Enter, Qt.Key.Key_F2):
                self.editItem(item, COL_COUNT)
                return
            if key in (Qt.Key.Key_Plus, Qt.Key.Key_Equal):
                self._bump(1)
                return
            if key in (Qt.Key.Key_Minus, Qt.Key.Key_Underscore):
                self._bump(-1)
                return
        super().keyPressEvent(event)

    # ---------------------------------------------------------- drag and drop

    @staticmethod
    def _external(event) -> bool:
        return event.source() is None and event.mimeData().hasUrls()

    def dragEnterEvent(self, event):  # noqa: N802
        if self._external(event):
            event.acceptProposedAction()
        else:
            super().dragEnterEvent(event)

    def dragMoveEvent(self, event):  # noqa: N802
        if self._external(event):
            event.acceptProposedAction()
        else:
            super().dragMoveEvent(event)

    def dropEvent(self, event):  # noqa: N802
        if self._external(event):
            paths = [Path(u.toLocalFile()) for u in event.mimeData().urls() if u.isLocalFile()]
            event.acceptProposedAction()
            self.urls_dropped.emit(paths)
            return
        super().dropEvent(event)
        QTimer.singleShot(0, self._renumber)

    def _renumber(self) -> None:
        self.blockSignals(True)
        try:
            for i in range(self.topLevelItemCount()):
                self.topLevelItem(i).setData(COL_RANK, Qt.ItemDataRole.DisplayRole, i + 1)
        finally:
            self.blockSignals(False)
        self.viewport().update()
        self.changed.emit()
