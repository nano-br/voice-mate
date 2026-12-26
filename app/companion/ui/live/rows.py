"""Lists for QML that change row by row, so that every row can come and go with its own animation."""

from __future__ import annotations

from collections.abc import Mapping, Sequence
from typing import Any, Final

from PySide6.QtCore import Property as QtProperty
from PySide6.QtCore import QAbstractListModel, QByteArray, QModelIndex, QObject, QPersistentModelIndex, Qt, Signal

Row = Mapping[str, Any]
_KEY: Final = "id"
_FIRST_ROLE: Final = Qt.ItemDataRole.UserRole + 1
type _Index = QModelIndex | QPersistentModelIndex


class Rows(QAbstractListModel):
    """`roles` are the names QML uses; "id" tells which row is which between two versions."""

    count_changed = Signal()

    def __init__(self, roles: Sequence[str], parent: QObject | None = None) -> None:
        super().__init__(parent)
        self._roles = (_KEY, *roles)
        self._rows: list[Row] = []

    @property
    def rows(self) -> tuple[Row, ...]:
        return tuple(self._rows)

    def show(self, rows: Sequence[Row]) -> None:
        before = len(self._rows)
        wanted = {row[_KEY] for row in rows}
        for i in range(len(self._rows) - 1, -1, -1):
            if self._rows[i][_KEY] not in wanted:
                self.beginRemoveRows(QModelIndex(), i, i)
                del self._rows[i]
                self.endRemoveRows()
        for i, row in enumerate(rows):
            at = next((j for j in range(i, len(self._rows)) if self._rows[j][_KEY] == row[_KEY]), -1)
            if at < 0:
                self.beginInsertRows(QModelIndex(), i, i)
                self._rows.insert(i, row)
                self.endInsertRows()
                continue
            if at != i:
                self.beginMoveRows(QModelIndex(), at, at, QModelIndex(), i)
                self._rows.insert(i, self._rows.pop(at))
                self.endMoveRows()
            if self._rows[i] != row:
                self._rows[i] = row
                index = self.index(i)
                self.dataChanged.emit(index, index)
        if len(self._rows) != before:
            self.count_changed.emit()

    # --- Qt -------------------------------------------------------------------------------------

    def _count(self) -> int:
        return len(self._rows)

    count = QtProperty(int, _count, notify=count_changed)

    def rowCount(self, parent: _Index | None = None) -> int:  # noqa: N802 (Qt)
        return 0 if parent is not None and parent.isValid() else len(self._rows)

    def data(self, index: _Index, role: int = Qt.ItemDataRole.DisplayRole) -> object:
        if not index.isValid() or not 0 <= role - _FIRST_ROLE < len(self._roles):
            return None
        return self._rows[index.row()].get(self._roles[role - _FIRST_ROLE])

    def roleNames(self) -> dict[int, QByteArray]:  # noqa: N802 (Qt)
        return {_FIRST_ROLE + i: QByteArray(name.encode()) for i, name in enumerate(self._roles)}
