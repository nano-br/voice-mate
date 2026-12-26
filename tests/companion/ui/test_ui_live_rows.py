"""The lists of the live conversation change row by row."""

from __future__ import annotations

import pytest

pytest.importorskip("PySide6")

from PySide6.QtCore import QModelIndex, Qt  # noqa: E402
from PySide6.QtWidgets import QApplication  # noqa: E402

from app.companion.ui.live.rows import Row, Rows  # noqa: E402

_ID = Qt.ItemDataRole.UserRole + 1
_TEXT = _ID + 1


def _rows(ids: str, text: str = "") -> list[Row]:
    return [{"id": key, "text": text or key.upper()} for key in ids]


class Watched:
    """A model, the signals it sent, and a list that only follows those signals."""

    def __init__(self, start: str = "") -> None:
        self.model = Rows(("text",))
        self.model.show(_rows(start))
        self.mirror: list[Row] = list(self.model.rows)
        self.log: list[tuple[object, ...]] = []
        self.model.modelReset.connect(lambda: self.log.append(("reset",)))
        self.model.count_changed.connect(lambda: self.log.append(("count", len(self.model.rows))))
        self.model.rowsInserted.connect(self._inserted)
        self.model.rowsRemoved.connect(self._removed)
        self.model.rowsMoved.connect(self._moved)
        self.model.dataChanged.connect(self._changed)

    def _inserted(self, _parent: QModelIndex, first: int, last: int) -> None:
        self.log.append(("inserted", first, last))
        self.mirror[first:first] = self.model.rows[first : last + 1]

    def _removed(self, _parent: QModelIndex, first: int, last: int) -> None:
        self.log.append(("removed", first, last))
        del self.mirror[first : last + 1]

    def _moved(self, _parent: QModelIndex, first: int, last: int, _to: QModelIndex, row: int) -> None:
        self.log.append(("moved", first, row))
        moving = self.mirror[first : last + 1]
        del self.mirror[first : last + 1]
        at = row if row < first else row - len(moving)
        self.mirror[at:at] = moving

    def _changed(self, first: QModelIndex, last: QModelIndex) -> None:
        self.log.append(("changed", first.row(), last.row()))
        self.mirror[first.row() : last.row() + 1] = self.model.rows[first.row() : last.row() + 1]


@pytest.mark.parametrize(
    ("start", "end", "expected"),
    [
        ("", "ab", [("inserted", 0, 0), ("inserted", 1, 1), ("count", 2)]),
        ("abc", "ac", [("removed", 1, 1), ("count", 2)]),
        ("abc", "cab", [("moved", 2, 0)]),
        ("ab", "axb", [("inserted", 1, 1), ("count", 3)]),
        ("abc", "abc", []),
    ],
)
def test_each_change_is_told_by_its_own_signal(
    qapp: QApplication, start: str, end: str, expected: list[tuple[object, ...]]
) -> None:
    watched = Watched(start)
    watched.model.show(_rows(end))
    assert watched.log == expected


def test_only_the_row_that_changed_says_so(qapp: QApplication) -> None:
    watched = Watched("abc")
    watched.model.show([*_rows("a"), *_rows("b", "new"), *_rows("c")])
    assert watched.log == [("changed", 1, 1)]


@pytest.mark.parametrize(
    ("start", "end"),
    [("abcd", "dcba"), ("abcd", "bdae"), ("abc", "xyz"), ("abcde", "eca"), ("ab", ""), ("abcdef", "fabxdc")],
)
def test_a_shuffle_ends_in_the_asked_order(qapp: QApplication, start: str, end: str) -> None:
    watched = Watched(start)
    watched.model.show(_rows(end))
    assert list(watched.model.rows) == _rows(end) == watched.mirror
    assert ("reset",) not in watched.log


def test_qml_reads_the_rows_by_role_name(qapp: QApplication) -> None:
    model = Rows(("text",))
    model.show(_rows("ab"))
    assert {role: bytes(name.data()) for role, name in model.roleNames().items()} == {_ID: b"id", _TEXT: b"text"}
    assert model.data(model.index(1), _ID) == "b"
    assert model.data(model.index(1), _TEXT) == "B"
    assert model.data(model.index(1), _TEXT + 1) is None
    assert model.data(model.index(1)) is None
    assert model.data(QModelIndex(), _TEXT) is None
    assert model.property("count") == model.rowCount() == 2
    assert model.rowCount(model.index(0)) == 0
