# БЫЛ. · Карта путешествий

## React-сайт

Полноценный интерфейс находится в `frontend/`: карта России, дневник, поездки,
фотографии, достижения, коллекции, паспорт, сравнение с другом и личный кабинет.
Фотографии и посещения загружаются из API, демонстрационных данных нет.

Для разработки запустите `poetry run dev`, а в другом терминале:

```powershell
cd frontend
npm ci
npm run dev
```

Откройте http://127.0.0.1:5173. Требуется Node.js 22.
Для общего запуска выполните `npm run build` из `frontend/` и перезапустите
бэкенд: собранный сайт доступен по http://127.0.0.1:8000.
Docker собирает фронтенд автоматически. Подробности — в [frontend/README.md](frontend/README.md).

Ветка `origin/Emilia`, коммит `d193175`, интегрирована: сравнение карт доступно
в API `/api/v1/map/compare` и в разделе «Сравнить карты».

## Бэкенд

FastAPI, Tortoise ORM, SQLite для разработки и PostgreSQL для сервера.
Приложение хранит личный дневник и возвращает данные для карты в браузере или Telegram Mini App.
Название и описание API задаются через `APP_TITLE` и `APP_DESCRIPTION`.

## Локальный запуск

Из корня проекта в PowerShell с Python 3.13.7 и Poetry 2 выполните

```powershell
if (-not (Test-Path .env.dev)) { Copy-Item .env.dev.example .env.dev }
poetry install
poetry run dev
```

Доступен также запуск через `poetry run python -m src`. При первом запуске DEV с SQLite
приложение само применяет миграции к `db.sqlite3`. После старта откройте
[Swagger](http://127.0.0.1:8000/docs) или [проверку готовности](http://127.0.0.1:8000/health).
Префикс всех маршрутов ниже — `/api/v1`.

## Первый вход из браузера

1. Отправьте `POST /auth/code` с адресом почты и назначением кода.

   ```json
   {"email":"demo@example.org","purpose":"register"}
   ```

2. Пока в DEV пустой `SMTP_HOST`, письмо сохраняется в `.outbox/*.eml` локально. Откройте последнее
   письмо или прочитайте его в PowerShell.

   ```powershell
   Get-ChildItem .outbox -Filter *.eml | Sort-Object LastWriteTime -Descending | Select-Object -First 1 | Get-Content -Encoding utf8
   ```

3. Вызовите `POST /auth/register`, заменив пример кода на шесть цифр из письма.

   ```json
   {"email":"demo@example.org","code":"012345","password":"example-pass-25"}
   ```

4. Скопируйте `access_token` из ответа в **Authorize** в Swagger. В приложении передавайте
   `Authorization: Bearer <access_token>`. Профиль доступен по `GET /auth/me`.

Email обязателен для каждого аккаунта, включая регистрацию через Telegram. Регистр email не учитывается.
Пароль содержит от 8 до 128 символов. При повторном входе передайте email и пароль
в `POST /auth/login`. JWT действует 30 дней. `POST /auth/logout` отзывает все токены профиля.

### Смена или восстановление пароля

Запросите `POST /auth/code` с `purpose: "password"`, затем отправьте `POST /auth/password`.

```json
{"email":"demo@example.org","code":"123456","new_password":"another-example-pass"}
```

Код одноразовый, действует 10 минут, доступно пять попыток. Новый запрос заменяет предыдущий
код. Назначения кодов разделены. Смена пароля отзывает все старые JWT и возвращает новый.
Пароли хешируются через `hashlib.pbkdf2_hmac` (SHA-256, 600 000 итераций и случайная соль).
Для кода в БД сохраняется HMAC-SHA256. Ограничения SlowAPI удалены.

Функции `hash_password`, `verify_password` и `create_access_token` находятся в
`src/core/security.py`. Проверка JWT и получение пользователя — в `src/utils/auth.py`.
В `.env` задаются `SECRET_KEY` и `ACCESS_TOKEN_EXPIRE_MINUTES`.
Для нового окружения сгенерируйте ключ командой
`python -c "import secrets; print(secrets.token_hex(32))"`.

Генерация кода вынесена в `src/utils/generator.py`, сохранение, отправка и проверка — в
`src/utils/confirmation.py`. Чтобы получить код прямо в ответе `POST /auth/code`,
раскомментируйте `# return code` в `send_confirmation_code`. Код уже будет сохранён в БД,
а отправка письма будет пропущена. По умолчанию эта строка закомментирована.

### Telegram и единый профиль

Для Mini App заполните `TELEGRAM_BOT_TOKEN`. Для браузера укажите в BotFather разрешённый
домен и используйте Telegram Login с областью `openid profile` и алгоритмом RS256.
`TELEGRAM_CLIENT_ID` — числовой ID этого же бота, по умолчанию берётся из токена.
Без соответствующих настроек вход через Telegram вернёт 503.

- В Mini App передайте `{"init_data":"<Telegram.WebApp.initData>"}`. Нужна полная строка,
  полученная от Telegram. Сервер [проверяет подпись Mini App](https://core.telegram.org/bots/webapps#validating-data-received-via-the-mini-app).
- В браузере передайте `{"id_token":"<подписанный JWT>"}`. Сервер получает открытый ключ
  [Telegram Login](https://core.telegram.org/bots/telegram-login) и проверяет подпись, издателя,
  аудиторию и срок действия. Для обоих способов время с момента выдачи ограничено 10 минутами.
- `POST /auth/telegram` с одним из этих объектов открывает сессию. При 404 предложите
  войти по паролю и привязать Telegram либо зарегистрироваться.
- Для привязки отправьте объект в `POST /auth/telegram/link` с Bearer-токеном текущего
  профиля. Повторная привязка того же ID безопасна. Занятый ID или попытка подменить
  привязку вернёт 409. Идентификатором служит числовой Telegram ID.
- Для нового пользователя запросите код регистрации на почту. В `POST /auth/register`
  передайте обязательные `email`, `code` и поле `telegram` с одним из объектов выше.
  Пароль при этом необязателен. Чтобы добавить его позже, пройдите смену пароля по коду из письма.

## Карта и дневник

Публичный `GET /regions.geojson` возвращает GeoJSON с границами. Соедините `feature.id`
с `regions[].region_code` из личного `GET /map`. Поля `color`, `visited` и `first_visit`
задают заливку и дату открытия. Массив `timeline` содержит координаты и идентификаторы
записей в порядке посещения. Для снимка карты на выбранный день используйте
`GET /map?until=2024-12-31`. В GeoJSON первой идёт долгота.

Публичный поиск `GET /places?q=Суздаль&kind=city` поддерживает фильтры `region`,
`kind` (region, city, landmark), `offset` и `limit`.
`GET /places/nearby?latitude=55.7539&longitude=37.6208` предлагает регион, ближайший
город в радиусе 12 км и достопримечательность в радиусе 600 м. Границы обзорные,
поэтому возле берегов и границ подсказку можно исправить вручную.

Создайте запись через `POST /visits`. Для каталога передавайте `place_id` из поиска.

```json
{
  "location": {"place_id": "landmark:red-square"},
  "visited_on": "2025-05-01",
  "memory": "Успели к бою курантов",
  "emotions": ["восторг", "радость"],
  "rating": 5
}
```

Для своей точки укажите координаты. Регион определяется по полигону. Можно передать
`city_id` из каталога, если точка связана с городом, и `kind: "landmark"` для своей
достопримечательности.

```json
{
  "location": {"point": {"name": "Моя смотровая", "latitude": 55.75, "longitude": 37.62}},
  "visited_on": "2025-04-30"
}
```

| Маршрут | Назначение |
| --- | --- |
| `GET /visits` | Хронология с фильтрами `year`, `region`, `trip_id`, `offset`, `limit` |
| `GET, PATCH, DELETE /visits/{id}` | Чтение, частичное обновление и мягкое удаление |
| `POST, GET /trips` | Создание поездки с `title` и необязательным `description`, список поездок |
| `GET, PATCH, DELETE /trips/{id}` | Маршрут с записями, изменение и удаление поездки с сохранением дневника |
| `GET /stats` | Уникальные места, процент регионов, округа, активность по годам и уровень |
| `GET /passport` | Штампы за первое посещение регионов, городов и мест каталога |
| `GET /achievements` | Достижения, цели и текущий прогресс |
| `GET /collections` | Золотое кольцо, города-герои, столицы, природа и история |

Укажите `trip_id` при создании или изменении записи. Чтобы убрать посещение из поездки,
отправьте `{"trip_id":null}`. Сортировка идёт по дате, затем по `position` и ID.
Повторные посещения остаются в истории. Статистика пересчитывается по актуальным записям.
За отметку достопримечательности из каталога засчитывается также её регион и связанный город.

### Импорт фотографий

1. Отправьте снимок в `POST /photos` как `multipart/form-data`, поле `file`.
   Для нескольких фото повторите запрос. Поддерживаются JPEG, PNG и WebP до 12 МиБ и 32 Мп.
   Ответ содержит `id`, местное время `taken_at`, координаты и `suggestion`.
   Снимок сохраняется в черновиках. Карта на этом этапе не меняется.
2. Если подсказка верна, отправьте `POST /photos/{id}/import` с телом `{}`.
   Приоритет у достопримечательности, затем у города. Вне городов создаётся точка по GPS.
   Если EXIF отсутствует или неточен, передайте `visited_on` и/или `location`
   как при создании посещения. Поддерживаются `trip_id` и `position`.
3. Чтобы объединить несколько снимков в одной записи, передайте `photo_ids` в
   `POST /visits` или `PATCH /visits/{id}`. Список заменяется целиком, максимум 30 фото.
   Откреплённые снимки возвращаются в `GET /photos?drafts=true`.

`GET /photos` возвращает метаданные альбома. `GET /photos/{id}` возвращает JPEG
только владельцу по Bearer-токену, поэтому для показа в браузере используйте fetch и Blob.
В БД хранится копия до 2560 пикселей по длинной стороне без исходного EXIF.
Координаты и дата хранятся отдельно. `DELETE /photos/{id}` удаляет файл из БД.

## Справочник карты

В `src/data` входят 85 территорий, 1 117 городов и 20 стартовых достопримечательностей.
Процент открытия — число уникальных посещённых регионов, делённое на размер каталога.
Границы и регионы — выборка [Natural Earth Admin 1](https://github.com/nvkelso/natural-earth-vector/blob/master/geojson/ne_10m_admin_1_states_provinces.geojson)
([public domain](https://www.naturalearthdata.com/about/terms-of-use/)), отфильтрованная по
`adm0_a3=RUS` и сопоставленная со справочником городов. Для Москвы и области исправлены коды,
для двух объектов сохранены исходные идентификаторы UA-43 и UA-40. Состав и контуры
определяет этот набор данных.

Справочник городов и округов подготовлен на основе [HFLabs / DaData](https://github.com/hflabs/city).
Поля сокращены, добавлено сопоставление кодов регионов, скорректированы признаки центров
и округов. Производные данные городов и округов распространяются по
[CC BY-SA 4.0](https://creativecommons.org/licenses/by-sa/4.0/). Сохраните атрибуцию
в интерфейсе карты. Пересборка из скачанных исходных файлов выполняется командой
`poetry run python tools/build_map.py city.csv ne_10m_admin_1_states_provinces.geojson`.
Список достопримечательностей можно дополнять в `src/data/landmarks.csv`.
Достижения настраиваются в `src/data/achievements.json`, состав коллекций — в
`src/data/collections.json`.
Приложению для работы карты не нужен сетевой геокодер.

## Развёртывание

Для отправки почты заполните `SMTP_HOST`, `SMTP_PORT`, `SMTP_FROM`, `SMTP_USER`,
`SMTP_PASSWORD`. Используйте `SMTP_SECURITY=starttls` для STARTTLS или `ssl` для
TLS с момента подключения. В PROD без SMTP отправка вернёт 503. Письма в API и логах
не публикуются.

В production используйте `.env.prod.example` как основу для `.env.prod`, укажите URL
существующей PostgreSQL, CORS и параметры интеграций. Миграции выполняются один раз
до запуска рабочих процессов.

```bash
docker compose --env-file .env.prod build
docker compose --env-file .env.prod run --rm backend-template tortoise -c src.core.config.TORTOISE_ORM migrate
docker compose --env-file .env.prod up -d
```

Вне Docker выберите конфигурацию через `ENV_FILE`. Команды разработки и проверки

```powershell
poetry run tortoise -c src.core.config.TORTOISE_ORM makemigrations -n change_models
poetry run tortoise -c src.core.config.TORTOISE_ORM migrate
poetry run tortoise -c src.core.config.TORTOISE_ORM history
poetry run python -m unittest discover -s tests -v
poetry run ruff check src tools tests
```

Тесты применяют миграции в SQLite в памяти и не отправляют реальные письма.
Слои проекта сохранены из шаблона. HTTP-маршруты находятся в `src/api/v1`,
схемы в `src/schema`, бизнес-логика в `src/service`, модели и миграции в `src/database`.
Демонстрационный роутер задач отключён.

### Сравнение с другом

Авторизованный запрос `GET /api/v1/map/compare?friend_id=42` возвращает две карты
в виде списков городов и регионов, счёт, общие и уникальные города и победителя.
Друг может передать свой ID из `/api/v1/auth/me`. Закрытые профили недоступны.
Подробности — в ENDPOINTS.md и Swagger `/docs`. Миграции не нужны.
