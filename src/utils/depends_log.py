"""Запись событий зависимостей и авторизации в отдельные JSONL-файлы."""

from __future__ import annotations

import asyncio
import datetime
import json
import os
import threading

from src.core.config import LOG_DIR as APP_LOG_DIR

LOG_DIR = os.path.join(APP_LOG_DIR, "depends")
_append_lock = threading.Lock()


def _append_log_entry(log_file: str, log_entry: dict) -> None:
    """Атомарно добавить одну JSONL-запись в файл."""
    payload = (json.dumps(log_entry, ensure_ascii=False, separators=(",", ":")) + "\n").encode(
        "utf-8"
    )

    # O_APPEND защищает запись от перемешивания между процессами.
    # Блокировка дополнительно синхронизирует потоки внутри одного процесса.
    with _append_lock:
        os.makedirs(os.path.dirname(log_file), exist_ok=True)
        descriptor = os.open(
            log_file,
            os.O_APPEND | os.O_CREAT | os.O_WRONLY,
            0o640,
        )
        try:
            written = os.write(descriptor, payload)
            if written != len(payload):
                raise OSError(f"Записано только {written} из {len(payload)} байт лога")
        finally:
            os.close(descriptor)


async def log_request(
    session_id: int | None,
    path: str,
    success: bool,
    reason: str = "",
) -> None:
    """Записать результат проверки запроса в дневной JSONL-файл."""
    today = datetime.date.today().strftime("%Y-%m-%d")
    log_file = os.path.join(LOG_DIR, f"{today}.jsonl")
    log_entry = {
        "session_id": session_id,
        "path": path,
        "timestamp": datetime.datetime.now().isoformat(),
        "success": success,
        "reason": reason,
    }
    await asyncio.to_thread(_append_log_entry, log_file, log_entry)
