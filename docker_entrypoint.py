"""Подготовить каталог логов и запустить приложение без root-прав."""

from __future__ import annotations

import os
import pwd
import sys


LOG_DIR = "/app/logs"
DATA_DIR = "/app/data"
APP_USER = "app"


def _chown_runtime_directories(uid: int, gid: int) -> None:
    for path in (LOG_DIR, DATA_DIR):
        os.makedirs(path, exist_ok=True)
        for current_dir, directories, files in os.walk(path, followlinks=False):
            os.chown(current_dir, uid, gid, follow_symlinks=False)
            for name in (*directories, *files):
                os.chown(
                    os.path.join(current_dir, name),
                    uid,
                    gid,
                    follow_symlinks=False,
                )


def main() -> None:
    if len(sys.argv) < 2:
        raise SystemExit("Не указана команда запуска контейнера")

    app_user = pwd.getpwnam(APP_USER)
    if os.geteuid() == 0:
        try:
            _chown_runtime_directories(app_user.pw_uid, app_user.pw_gid)
        except OSError as error:
            raise SystemExit(f"Не удалось подготовить {LOG_DIR}: {error}") from error

        os.environ["HOME"] = app_user.pw_dir
        os.environ["USER"] = APP_USER
        os.environ["LOGNAME"] = APP_USER
        os.initgroups(APP_USER, app_user.pw_gid)
        os.setgid(app_user.pw_gid)
        os.setuid(app_user.pw_uid)

    os.execvp(sys.argv[1], sys.argv[1:])


if __name__ == "__main__":
    main()
