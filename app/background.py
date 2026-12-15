"""
Запуск фоновой корутины из обработчика запроса без потери ссылки.

`asyncio.create_task(...)` без сохранённой ссылки может быть собран GC
до завершения, а исключение внутри такой задачи всплывает только как
"Task exception was never retrieved" при сборке мусора — то есть тихо.
Здесь держим ссылку до конца задачи и явно логируем любое исключение.
"""

from __future__ import annotations

import asyncio
from collections.abc import Coroutine
from typing import Any

from loguru import logger

_tasks: set[asyncio.Task] = set()


def _on_done(task: asyncio.Task) -> None:
    _tasks.discard(task)
    if task.cancelled():
        return
    exc = task.exception()
    if exc is not None:
        logger.opt(exception=exc).error("background: фоновая задача {} упала", task.get_name())


def spawn(coro: Coroutine[Any, Any, Any], *, name: str) -> asyncio.Task:
    task = asyncio.create_task(coro, name=name)
    _tasks.add(task)
    task.add_done_callback(_on_done)
    return task
