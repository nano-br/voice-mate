"""The threads that own the models."""

from __future__ import annotations

import queue
import threading
import time
import weakref

import pytest

from app.light.workers import URGENT, Failed, Loaded, Worker


class Desk:
    """A worker and what it hands over."""

    def __init__(self, *, helper: bool = False) -> None:
        self.given: queue.Queue[object] = queue.Queue()
        self.worker: Worker[str] = Worker("recognition", self.given.put, helper=helper)

    def next(self) -> object:
        return self.given.get(timeout=2)


def test_tasks_wait_for_the_model_and_the_urgent_ones_go_first() -> None:
    desk = Desk()
    gate = threading.Event()

    def load() -> str:
        gate.wait(2)
        return "model"

    desk.worker.load(load)
    desk.worker.do(lambda model: f"{model}: later")
    desk.worker.do(lambda model: f"{model}: now", URGENT)
    assert desk.worker.busy
    gate.set()

    assert [desk.next() for _ in range(3)] == [Loaded("recognition"), "model: now", "model: later"]
    desk.worker.stop()
    assert not desk.worker.busy


def test_what_is_urgent_does_not_wait_for_a_long_task() -> None:
    desk = Desk(helper=True)
    desk.worker.load(lambda: "model")
    assert desk.next() == Loaded("recognition")
    gate, begun = threading.Event(), threading.Event()

    def long(_model: str) -> str:
        begun.set()
        gate.wait(2)
        return "long"

    desk.worker.do(long)
    assert begun.wait(2)
    desk.worker.do(lambda _model: "normal")
    desk.worker.do(lambda _model: "urgent", URGENT)
    assert desk.next() == "urgent"

    gate.set()
    assert [desk.next(), desk.next()] == ["long", "normal"]
    desk.worker.stop()


def test_a_model_that_does_not_load_does_no_work() -> None:
    desk = Desk(helper=True)

    def broken() -> str:
        raise OSError("not a model")

    desk.worker.load(broken)
    failed = desk.next()
    assert isinstance(failed, Failed) and failed.loading

    desk.worker.do(lambda model: model)
    desk.worker.load(lambda: "another")
    assert desk.next() == Loaded("recognition")


class Model:
    """Something that can be watched until it is gone."""


def test_a_model_that_is_not_needed_any_more_is_freed_after_its_last_task() -> None:
    given: queue.Queue[object] = queue.Queue()
    worker: Worker[Model] = Worker("voice", given.put, helper=True)
    worker.load(Model)
    worker.do(lambda model: weakref.ref(model))
    worker.do(lambda _model: "last")
    worker.unload()

    assert given.get(timeout=2) == Loaded("voice")
    model = given.get(timeout=2)
    assert given.get(timeout=2) == "last"
    while worker.busy:
        time.sleep(0.001)
    assert isinstance(model, weakref.ref)
    assert model() is None

    worker.load(Model)
    worker.do(lambda _model: "again")
    assert [given.get(timeout=2), given.get(timeout=2)] == [Loaded("voice"), "again"]
    worker.stop()


def test_the_old_model_is_freed_before_the_new_one_is_loaded() -> None:
    given: queue.Queue[object] = queue.Queue()
    worker: Worker[Model] = Worker("voice", given.put)
    worker.load(Model)
    worker.do(lambda model: weakref.ref(model))
    assert given.get(timeout=2) == Loaded("voice")
    old = given.get(timeout=2)
    assert isinstance(old, weakref.ref)
    there: list[object] = []

    def load() -> Model:
        there.append(old())
        return Model()

    worker.load(load)
    assert given.get(timeout=2) == Loaded("voice")
    assert there == [None]
    worker.stop()


def test_a_task_that_breaks_is_told_and_the_next_one_runs() -> None:
    desk = Desk()
    desk.worker.load(lambda: "model")
    desk.worker.do(lambda _model: 1 / 0)
    desk.worker.do(lambda model: model)

    assert desk.next() == Loaded("recognition")
    failed = desk.next()
    assert isinstance(failed, Failed) and not failed.loading and "division" in failed.error
    assert desk.next() == "model"


@pytest.mark.parametrize("helper", [False, True])
def test_it_ends(helper: bool) -> None:
    desk = Desk(helper=helper)
    desk.worker.stop()
    assert not any(thread.is_alive() for thread in desk.worker._threads)
