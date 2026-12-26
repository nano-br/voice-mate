"""Threads for the slow work: each worker owns a model, and hands its results to the engine's queue."""

from __future__ import annotations

import heapq
import itertools
import logging
import threading
from collections.abc import Callable
from dataclasses import dataclass
from typing import Final

log = logging.getLogger(__name__)

URGENT: Final = 0
NORMAL: Final = 5


@dataclass(frozen=True)
class Loaded:
    worker: str


@dataclass(frozen=True)
class Failed:
    worker: str
    loading: bool
    error: str


class Worker[Model]:
    """Tasks are functions of the model. What they return, when it is not None, goes to `post`.

    With `helper` there is a second thread that only takes urgent tasks, so none of them waits for
    a long one to end: the models can be asked from two threads at once."""

    def __init__(self, name: str, post: Callable[[object], None], *, helper: bool = False) -> None:
        self.name = name
        self._post = post
        self._news = threading.Condition()
        self._tasks: list[tuple[int, int, Callable[[Model], object | None]]] = []  # a heap
        self._order = itertools.count()
        self._make: Callable[[], Model] | None = None
        self._leaving = False
        self._loading = False
        self._model: Model | None = None
        self._working = 0
        self._stopping = False
        runs = [self._run, self._help] if helper else [self._run]
        self._threads = [threading.Thread(target=run, name=name, daemon=True) for run in runs]
        for thread in self._threads:
            thread.start()

    def load(self, make: Callable[[], Model]) -> None:
        """Replaces the model. Tasks already queued wait for the new one."""
        with self._news:
            self._make, self._leaving = make, False
            self._news.notify_all()

    def unload(self) -> None:
        """Frees the memory of the model, once the tasks already queued are done."""
        with self._news:
            self._make = self._make if self._tasks else None
            self._leaving = True
            self._news.notify_all()

    def do(self, task: Callable[[Model], object | None], priority: int = NORMAL) -> None:
        with self._news:
            heapq.heappush(self._tasks, (priority, next(self._order), task))
            self._news.notify_all()

    @property
    def busy(self) -> bool:
        with self._news:
            return bool(self._tasks or self._working or self._make or self._leaving)

    def stop(self, timeout: float = 2.0) -> None:
        with self._news:
            self._stopping = True
            self._news.notify_all()
        for thread in self._threads:
            thread.join(timeout)

    def _run(self) -> None:
        while True:
            with self._news:
                self._news.wait_for(lambda: self._stopping or self._make or self._tasks or self._leaving)
                if self._stopping:
                    return
                if not self._make and not self._tasks:
                    self._model, self._leaving = None, False
                    continue
                make, self._make = self._make, None
                model = None if make else self._model
                task = None if make else heapq.heappop(self._tasks)[2]
                self._working += 1
                if make:
                    self._loading, self._model = True, None  # free the old one first
            if make:
                self._load(make)
            elif task:
                self._do(task, model)
            del model  # not to keep it alive while waiting
            self._done()

    def _help(self) -> None:
        while True:
            with self._news:
                self._news.wait_for(lambda: self._stopping or self._urgent())
                if self._stopping:
                    return
                task, model = heapq.heappop(self._tasks)[2], self._model
                self._working += 1
            self._do(task, model)
            del model
            self._done()

    def _urgent(self) -> bool:
        ready = not self._loading and self._make is None and self._model is not None
        return ready and bool(self._tasks) and self._tasks[0][0] < NORMAL

    def _done(self) -> None:
        with self._news:
            self._working -= 1

    def _do(self, task: Callable[[Model], object | None], model: Model | None) -> None:
        """`model` was taken together with the task: it may be replaced from now on."""
        if model is None:
            return
        try:
            result = task(model)
        except Exception as error:  # a broken clip must not end the conversation
            log.exception("%s failed", self.name)
            result = Failed(self.name, False, repr(error))
        if result is not None:
            self._post(result)

    def _load(self, make: Callable[[], Model]) -> None:
        try:
            model = make()
        except Exception as error:
            log.exception("%s could not load its model", self.name)
            self._post(Failed(self.name, True, repr(error)))
            model = None
        else:
            self._post(Loaded(self.name))
        with self._news:
            self._model, self._loading = model, False
            self._news.notify_all()
