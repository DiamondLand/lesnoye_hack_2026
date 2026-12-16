# Единый Docker-запуск

Dockerfile собирает React-приложение и встраивает его в FastAPI. Backend и
frontend запускаются одним контейнером и открываются по одному адресу.

Нужен Docker Desktop с Compose. Из корня проекта выполните:

~~~powershell
docker compose up --build -d
~~~

Откройте http://localhost:8000. Остановка выполняется командой:

~~~powershell
docker compose down
~~~

SQLite и логи сохраняются в Docker volumes punktir-data и punktir-logs.
