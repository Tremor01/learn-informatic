# Учебный сайт для занятий в классе: план реализации

> **Для исполняющего агента:** применяй `superpowers:subagent-driven-development` при разрешённом делегировании или `superpowers:executing-plans` для последовательного исполнения. Выполняй задачи по порядку, отмечай шаги и проверяй результат каждого этапа.

**Цель:** развернуть учебный сайт, на котором преподаватель ведёт занятия по группам, а ученики без аккаунтов читают лекции, выполняют персональные варианты и получают оценки.

**Архитектура:** React обращается к FastAPI через `/api` на том же домене. PostgreSQL хранит журнал занятий, допуски, сессии, редакции, варианты и результаты. Только Caddy доступен извне и обслуживает HTTPS.

**Стек:** Python 3.13, FastAPI, Pydantic 2, SQLAlchemy 2, psycopg 3, Alembic, PostgreSQL 17, React 19, TypeScript, Vite, Node.js 24 LTS, Caddy 2, Docker Compose v2, pytest и Playwright. Конкретные версии Python/JS-зависимостей фиксируются в `uv.lock` и `package-lock.json`; команды сборки используют эти файлы.

**Спецификация:** [2026-12-01-classroom-learning-design.md](../specs/2026-12-01-classroom-learning-design.md).

## Общие ограничения

- У учеников нет аккаунтов, паролей и клиентских сертификатов. Вход — код занятия, группа, фамилия и имя; код не удостоверяет местоположение. Код — строка из шести ASCII-цифр, включая ведущие нули. Срок — два часа или до ручного закрытия.
- `lessons/` — исходники. Caddy их не публикует; импортируются девять нумерованных лекций и девять практических. Каждый стартовый банк даёт минимум 15 разных полных наборов суммарно по всем группам.
- Проведение учитывается по паре «группа — материал», прогресс и варианты — по паре «ученик — редакция». Менять опубликованные редакции нельзя. Повтор той же редакции не обнуляет результаты и не открывает новую попытку.
- Времена в PostgreSQL — `timestamptz`, в API — ISO 8601 UTC, в браузере — локальное время. Баллы — целые числа; числовые ответы проверяются через `Decimal`. API возвращает ошибки вида `{"error":{"code":"SESSION_CLOSED","message":"Занятие завершено"}}`.
- **Pydantic 2 — источник правил валидации.** Входные модели API, строки CSV, стартовые JSON и настройки проходят Pydantic; выходные модели FastAPI описываются отдельно от ORM. Ограничения, зависящие от состояния БД, например доступ к занятию, потолок баллов конкретного задания и уникальность вариантов, проверяются в транзакции. Фронтенд генерирует TypeScript-типы из OpenAPI, а сервер остаётся источником правил.
- Шаги разработки: тест на заявленное поведение → проверить наблюдаемую причину падения → реализация → повторный запуск. Коммиты — только если пользователь отдельно разрешил; без такого разрешения границами ревью служат задачи ниже.

## Что берём из готовых библиотек

| Задача | Решение |
|---|---|
| Валидация API и импорта | [Pydantic 2](https://docs.pydantic.dev/latest/concepts/unions/) + [FastAPI `UploadFile`](https://fastapi.tiangolo.com/tutorial/request-files/) / `python-multipart`. CSV разбирает стандартный [`csv.DictReader`](https://docs.python.org/3/library/csv.html#csv.DictReader); Pydantic валидирует каждую строку. `pydantic-settings` читает окружение. |
| HTML лекций | [`nh3.Cleaner`](https://nh3.readthedocs.io/en/latest/#nh3.Cleaner) сам разбирает HTML, убирает целые поддеревья и оставляет только разрешённые элементы; дополнительный HTML-парсер на сервере не нужен. Ручная адаптация исходных интерактивных блоков — часть подготовки материалов. |
| Пароль и сессии | [`argon2-cffi`](https://argon2-cffi.readthedocs.io/en/stable/howto.html) проверяет пароль, `secrets` создаёт токены, FastAPI устанавливает cookie. [Starlette `SessionMiddleware`](https://github.com/Kludex/starlette/blob/main/docs/middleware.md#sessionmiddleware) хранит состояние в подписанной cookie; чтобы отзыв токена при выходе и смене занятия проверялся сервером, храним хеш непрозрачного токена в PostgreSQL. |
| Ограничение запросов | У [`limits`](https://limits.readthedocs.io/en/stable/storage.html) нет документированного готового хранилища PostgreSQL; память процесса не даёт общего счётчика для нескольких воркеров. Оставить атомарный счётчик PostgreSQL и не добавлять Redis только для входа. Ограничение объёма тела целиком — [`request_body`](https://caddyserver.com/docs/caddyfile/directives/request_body) в Caddy, размер файла проверяется отдельно. |
| Формы и типы фронтенда | [React Hook Form 7](https://react-hook-form.com/docs/usefieldarray) — динамический редактор задач; [`@hey-api/openapi-ts`](https://heyapi.dev/docs/openapi/typescript/plugins/typescript) — генерация типов из локальной схемы FastAPI. Фронтенд отображает ошибки Pydantic по полям; второй набор бизнес-валидаторов не нужен. |
| Админка и учебные правила | [SQLAdmin](https://github.com/smithyhq/sqladmin) даёт CRUD над моделями SQLAlchemy, но здесь ключевые операции — начало и подтверждённый повтор занятия, выдача вариантов, импорт и оценивание. Их реализуем через доменные сервисы с тестами. Перебор наборов использует `itertools.combinations`, точность числовых ответов — стандартный `Decimal`. |

## Карта файлов и этапов

| Этап | Файлы | Проверяемый результат |
|---|---|---|
| A. Основа и публикация | `compose.yaml`, `Caddyfile`, `.env.example`, `.gitignore`, `.dockerignore`, `backend/{Dockerfile,pyproject.toml,uv.lock,alembic.ini}`, `backend/alembic/`, `backend/app/{main,settings,db,errors,auth,roster,materials}.py`, `backend/tests/`, `frontend/{Dockerfile,package.json,package-lock.json,index.html}`, `frontend/src/{main.tsx,api.ts}` | HTTPS-оболочка, вход преподавателя, импорт списка и публикация материалов через API |
| B. Учебный цикл | `backend/app/{variants,classrooms,student,grading,reports}.py`, `backend/alembic/versions/`, `backend/tests/` | Открытие и история занятий, допуск, выдача вариантов, сдача, оценивание и отчёт |
| C. Браузер и исходники | `frontend/src/{App.tsx,contracts.ts,styles.css}`, `frontend/src/{teacher,student,generated}/`, `frontend/e2e/`, `frontend/{playwright.config.ts,openapi-ts.config.ts,openapi.json}`, `backend/app/{export_openapi,seed}.py`, `backend/seed/{manifest.json,lectures,practices}/`, `docs/{content-format.md,deployment.md}`, `README.md` | Полный цикл в браузере, стартовый комплект, воспроизводимый запуск на сервере |

### Схема данных и соглашения

ORM-модели соответствующих таблиц определяются в файле домена; `app/db.py` содержит общий `Base`, фабрику `Session` и импорт всех моделей для Alembic. Первые три ревизии создают таблицы последовательно: `0001_catalog`, `0002_classroom`, `0003_progress`. В боевой среде `create_all()` не используется.

| Таблица | Ключевые поля и ограничения |
|---|---|
| `teacher_session` | Хеш случайного токена, `expires_at`; PK по хешу. Для MVP один преподаватель, Argon2id-хеш его пароля хранится вне БД в окружении. |
| `groups`, `student` | `groups(id, code, code_key UNIQUE)`; `student(id, group_id, last_name, first_name, last_key, first_key, UNIQUE(group_id,last_key,first_key))`. Исправление имени не меняет `id`. |
| `material`, `revision`, `task` | `material(id,kind,seed_key UNIQUE NULL)`; `revision(id,material_id,number,title,state,lecture_html,instructions,variant_size, UNIQUE(material_id,number))`; `task(id,revision_id,position,kind,prompt,points,options,grading_key,rubric, UNIQUE(revision_id,position))`. `grading_key` — JSONB, отдельное поле от публичных данных. |
| `assignment` | `(revision_id,student_id)` PK, `task_ids` — отсортированный `bigint[]`, `UNIQUE(revision_id,task_ids)`. В массив попадают только ID из выбранной редакции; набор не редактируется. |
| `classroom_run` | `id`, `group_id`, `material_id`, `revision_id`, `code` (`char(6)`), `opened_at`, `expires_at`, `closed_at NULL`, `request_id UUID UNIQUE`, `start_mode`, `expected_history_version NULL`; индексы `(group_id,material_id,id)` и `(code,expires_at)`. Проверять соответствие `revision_id` материалу составным FK. Последний `id` — версия истории пары. |
| `run_member`, `student_session` | `run_member(run_id,student_id,first_login_at NULL)` с составным PK. `student_session(token_hash PK,run_id,student_id,expires_at)` с составным FK на `run_member`. `first_login_at` пишется только впервые. |
| `login_bucket` | `(scope,key_hash,window_start)` PK, `count`; ключи — HMAC от адреса/номера группы, записи старше суток удаляются обслуживанием при попытке входа. |
| `progress` | `(revision_id,student_id)` PK, `started_at`, `read_at NULL`, `submitted_at NULL`, `graded_at NULL`. Только один черновик/одна сдача на пару. |
| `answer` | `(revision_id,student_id,task_id)` PK, `value`, `score NULL`, `feedback NULL`; составной FK на `progress`, принадлежность заданию и варианту проверяется сервером, диапазон балла проверяется перед записью. |

Внешние ID — целые числа, кроме `request_id`. Ограничения `points > 0`, `score >= 0`, `expires_at > opened_at` — в миграциях. Секреты, примеры с настоящими ФИО и резервные копии исключить из Git.

## Этап A. Основа и публикация

### Задача 1. Каркас, БД и HTTPS

**Файлы:** `compose.yaml`, `compose.test.yaml`, `Caddyfile`, `.env.example`, `.gitignore`, `.dockerignore`, `backend/{.dockerignore,Dockerfile,pyproject.toml,uv.lock,alembic.ini}`, `backend/alembic/{env.py,script.py.mako}`, `backend/app/{main,db,settings,errors,validation}.py`, `backend/tests/{conftest,test_health,test_validation}.py`, `frontend/{Dockerfile,package.json,package-lock.json,index.html,tsconfig.json,vite.config.ts}`, `frontend/src/{main.tsx,api.ts}`.

- [ ] Создать структуры каталогов. В `backend/` выполнить `uv init --bare --python 3.13`, `uv add fastapi 'uvicorn[standard]' sqlalchemy 'psycopg[binary]' alembic 'pydantic>=2,<3' pydantic-settings python-multipart argon2-cffi nh3`, `uv add --dev pytest httpx ruff`, `uv run alembic init alembic`. В `alembic/env.py` брать URL из настроек и metadata из `app.db.Base`; не записывать DSN в `alembic.ini`. Создать Vite React-TS в `frontend/` командой `npm create vite@latest . -- --template react-ts`, выполнить `npm install`. Убрать демонстрационные компоненты и логотипы.
- [ ] Записать и запустить тест `uv run --directory backend pytest -q tests/test_health.py`. `client` — `TestClient(create_app(test_settings))`; тестовые настройки читают отдельный `TEST_DATABASE_URL`.

```python
def test_health(client):
    response = client.get('/api/health')
    assert response.status_code == 200
    assert response.json() == {'status': 'ok'}
```

- [ ] Реализовать `create_app(settings: Settings | None = None) -> FastAPI`, `get_db(request: Request) -> Iterator[Session]`, `ApiError(status: int, code: str, message: str, details: dict | None = None)`. `get_db` выдаёт одну Session на запрос и не выполняет запросов. Обработчик открывает `with db.begin()` до первой операции с БД и включает в тот же блок проверку сессии и вызов сервиса; сервисы не начинают вложенную транзакцию и не делают `commit`. Ограничитель входа использует отдельную Session. Хранить настройки и движок приложения в `app.state`, инициализировать в lifespan. Нормализовать также ошибки валидации FastAPI в общий формат, не возвращать `input` из Pydantic-ошибок. В `GET /api/health` выполнить `SELECT 1`; с недоступной БД вернуть 503 без деталей подключения. `alembic upgrade head` выполняется до запуска backend.
- [ ] В `validation.py` определить общие типы ниже. Использовать модели `InputModel` во всех JSON-телах, `Path`/`Query` с `gt=0` для ID из URL (там данные приходят строкой), `BaseSettings` для окружения и отдельные `response_model` для JSON-ответов. Для FastAPI `RequestValidationError` и `ValidationError` при импорте формировать 422 `VALIDATION_ERROR` с `details.fields: [{path,code}]`: брать только путь и `type`, не возвращать `input`, `ctx`, необработанный текст исключения или присланные имена лишних полей. Для `extra_forbidden` передавать путь до родительского объекта; в CSV добавлять `line`. Тестировать отказ для лишнего поля и отсутствия исходных паролей, ключей и ФИО в JSON 422.

```python
from typing import Annotated

from pydantic import BaseModel, ConfigDict, Field, StringConstraints

RecordId = Annotated[int, Field(strict=True, gt=0)]
RosterText = Annotated[str, StringConstraints(strict=True, strip_whitespace=True,
                                               min_length=1, max_length=100)]
LessonCode = Annotated[str, StringConstraints(strict=True, min_length=6, max_length=6,
                                               pattern=r'^[0-9]{6}$')]
DecimalText = Annotated[str, StringConstraints(strict=True, strip_whitespace=True,
    pattern=r'^[+-]?([0-9]{1,18}([.,][0-9]{1,9})?|[.,][0-9]{1,9})$')]

class InputModel(BaseModel):
    model_config = ConfigDict(extra='forbid', hide_input_in_errors=True)
```
- [ ] Собрать Compose: `db` (`postgres:17`, healthcheck `pg_isready`, том `pgdata`), одноразовый `migrate` из образа backend (`alembic upgrade head`, после здоровой БД), `backend` после успешного `migrate`, `caddy` из `frontend/Dockerfile`. Backend-образ строить на Python 3.13 с `uv sync --frozen --no-dev`, старт `uv run --no-sync uvicorn app.main:app --host 0.0.0.0 --port 8000`. Принимать `X-Forwarded-For` только от Caddy: задать отдельную Docker-сеть `edge_internal` с фиксированным адресом Caddy `172.30.50.10`, указать `--forwarded-allow-ips 172.30.50.10`; БД держать в отдельной сети. Если подсеть конфликтует с серверной, менять её и доверенный адрес вместе. Собирать frontend через `npm ci && npm run build` на Node 24, копировать `dist` в `/srv` образа Caddy; Docker build context для этого образа — корень репозитория. Backend context — `./backend`. Доступ с хоста: только Caddy `80:80`, `443:443`, `443:443/udp`. Томам Caddy задать `/data` и `/config`.

```caddyfile
{$SITE_ADDRESS} {
	encode zstd gzip
	header {
		X-Content-Type-Options nosniff
		Referrer-Policy no-referrer
		Content-Security-Policy "default-src 'self'; img-src 'self'; object-src 'none'; base-uri 'none'; frame-ancestors 'none'"
	}
	handle /api/* {
		request_body {
			max_size 2MiB
		}
		reverse_proxy backend:8000
	}
	handle {
		root * /srv
		try_files {path} /index.html
		file_server
	}
}
```

- [ ] В `.env.example` описать `SITE_ADDRESS=https://localhost`, `PUBLIC_ORIGIN=https://localhost`, `POSTGRES_USER`, `POSTGRES_PASSWORD`, `POSTGRES_DB`, `DATABASE_URL`, `TEACHER_PASSWORD_HASH`, `APP_SECRET`. Для `DATABASE_URL` указывать закодированный пароль, если содержит специальные символы; для Argon2-хеша в Compose `.env` использовать одинарные кавычки. Локальный Caddy выдаёт сертификат от своей CA. Для Vite задать прокси `/api -> http://127.0.0.1:8000` для разработки с локальным Uvicorn; сценарии с сессиями проверять через Compose по HTTPS. `compose.test.yaml` добавляет к `db` порт `127.0.0.1:55432:5432` для тестов с хоста. Запустить PostgreSQL через оба Compose-файла, создать отдельную БД `classroom_test`, передать `TEST_DATABASE_URL` (пример в задаче 9) и повторить тест `test_health.py`. Проверки Compose: `docker compose config --quiet`, `docker compose up -d --build`, `curl.exe -kfsS https://localhost/api/health`, `npm --prefix frontend run build`. `-k` только для первого локального smoke; обычная проверка с CA описана в задаче 9.

### Задача 2. Преподаватель, группы и CSV

**Файлы:** `backend/app/{auth,roster,main}.py`, `backend/alembic/versions/0001_catalog.py`, `backend/tests/{conftest,test_auth,test_roster}.py`, `compose.test.yaml`.

**Контракты:** `POST /api/teacher/login {password}`, `POST /api/teacher/logout`, `GET /api/teacher/me`, `POST /api/teacher/roster/import` (`multipart` поле `file`), `GET /api/teacher/groups`, `GET /api/teacher/groups/{group_id}/students`, `PATCH /api/teacher/students/{id} {last_name,first_name}`.

- [ ] Тесты: анонимный импорт → 401, POST с чужим `Origin` → 403, корректный вход → `Secure; HttpOnly; SameSite=Lax`, выход отзывает токен. Импорт CSV дважды даёт `inserted=1` затем `skipped=1`; CSV с валидной и неверной строкой не меняет БД. Исправление имени сохраняет ID; значение, занятое тёзкой, → 409 `NAME_CONFLICT`.

```python
def test_normalized_repeat(teacher):
    first = 'group_code,last_name,first_name\n101,Семёнов,Иван\n'
    second = 'group_code,last_name,first_name\n101, семенов ,ИВАН\n'
    for data, inserted, skipped in [(first, 1, 0), (second, 0, 1)]:
        r = teacher.post('/api/teacher/roster/import', files={'file': ('roster.csv', data.encode())})
        assert r.status_code == 200
        assert (r.json()['inserted'], r.json()['skipped']) == (inserted, skipped)
```

- [ ] `TeacherLoginInput` наследует `InputModel`, хранит `password` как `SecretStr` с длиной `1..1024`; раскрывать значение только для `PasswordHasher().verify`. Реализовать `issue_teacher_session(db: Session) -> str`: `secrets.token_urlsafe(32)`, записать только `sha256(token.encode()).hexdigest()`, срок восемь часов; cookie `__Host-teacher`, `path='/'`, `secure=True`, `httponly=True`, `samesite='lax'`. `require_teacher(db, cookie) -> None` проверяет токен и время. `POST`/`PUT`/`PATCH`/`DELETE` требуют точного соответствия `Origin` значению `PUBLIC_ORIGIN`; ошибки 401/403 не раскрывают секретов. Отключить публичные `/docs`, `/redoc`, `/openapi.json`; `Cache-Control: no-store` на персональных API, включая ошибки. Вход ограничивать по адресу клиентского запроса (общий счётчик из задачи 5 до открытия сервиса наружу).
- [ ] Реализовать нормализацию и импорт. Разобрать `csv.DictReader(io.StringIO(raw.decode('utf-8-sig'), newline=''), strict=True)`: требовать точный заголовок `group_code,last_name,first_name`, запрещать недостающие и лишние ячейки, ограничить файл 1 МиБ через `UploadFile.read(limit + 1)`. Применять `RosterRow.model_validate(row)`; в ошибке указывать `reader.line_num` (для многострочной записи это её последняя физическая строка). Для исправления использовать ту же модель имени. Сначала собрать ошибки с номерами строк, затем писать одну транзакцию. Для повторов использовать `INSERT ... ON CONFLICT DO NOTHING RETURNING id`; возвращать `{inserted,skipped,duplicate_lines}`. Хранить оригинальное написание и использовать отдельные ключи. Для исправления — `UPDATE ... WHERE id = ...`; нарушение уникальности преобразовать в 409 после rollback.

```python
import unicodedata
from .validation import InputModel, RosterText

class StudentName(InputModel):
    last_name: RosterText
    first_name: RosterText

class RosterRow(StudentName):
    group_code: RosterText

def key(value: str, *, name: bool = False) -> str:
    result = ' '.join(unicodedata.normalize('NFKC', value).split()).casefold()
    return result.replace('ё', 'е') if name else result
```

- [ ] Запуск: `uv run --directory backend pytest -q tests/test_auth.py tests/test_roster.py`. `conftest.py` принимает только явно переданный URL БД с именем, оканчивающимся на `_test`; отдельную БД создать командой `docker compose exec -T db createdb -U classroom classroom_test` при `POSTGRES_USER=classroom`. Для запуска с хоста: `docker compose -f compose.yaml -f compose.test.yaml up -d db`; override публикует порт PostgreSQL только как `127.0.0.1:55432:5432`. Выставить `TEST_DATABASE_URL`. HTTPX использует `https://localhost` для Secure cookies и посылает `Origin: https://localhost` на запись. Fixture `teacher` логинится этим клиентом по тестовому паролю из настроек fixture, затем возвращает авторизованный клиент. Перед набором тестов применить миграции к тестовому URL, изолировать тесты очисткой таблиц между тестами; тесты гонок используют разные соединения одной тестовой БД.

### Задача 3. Редакции лекций и банки задач

**Файлы:** `backend/app/materials.py`, `backend/alembic/versions/0001_catalog.py`, `backend/tests/test_materials.py`, `docs/content-format.md`.

**Контракты:** `POST /api/teacher/materials/lectures` (multipart `title,file`, необязательный `material_id` для следующей редакции), `POST /api/teacher/materials/practices` (`PracticeInput`, одинаковое тело для формы и файла JSON; необязательный `material_id`), `GET /api/teacher/materials` (редакции и их состояния), `POST /api/teacher/revisions/{id}/publish`.

- [ ] Тесты: `<script>`, обработчики событий и формы исчезают из лекции, математический текст и заголовки остаются; некорректный ключ теста, размер варианта больше банка и нечисловой допуск → 422; публикация следующей редакции не меняет предыдущую. Параллельное создание редакций не присваивает одинаковый номер.
- [ ] Схема `PracticeInput`: `{title,instructions,variant_size,tasks,material_id?}`. Применять эту модель и к телу запроса (FastAPI), и к стартовым JSON (`PracticeInput.model_validate_json(raw)`). Для HTML использовать `UploadFile` и Pydantic-модель метаданных после разбора multipart. Размер файлов импорта HTML и JSON — до 1 МиБ; JSON-файл перед чтением проверяет интерфейс, а Caddy ограничивает тело любых запросов API до 2 МиБ. Использовать дискриминатор `kind` и валидаторы для межполевых правил; учительский ключ не включать в публичную модель.

```python
from decimal import Decimal
from typing import Annotated, Literal, Self

from pydantic import Field, StringConstraints, field_validator, model_validator

from .validation import DecimalText, InputModel, RecordId

Text = Annotated[str, StringConstraints(strict=True, strip_whitespace=True,
                                       min_length=1, max_length=4000)]

class TaskBase(InputModel):
    prompt: Text
    points: Annotated[int, Field(strict=True, gt=0, le=1000)]

class NumericTask(TaskBase):
    kind: Literal['numeric']
    answer: DecimalText
    tolerance: DecimalText

    @field_validator('tolerance')
    @classmethod
    def nonnegative(cls, value: str) -> str:
        if Decimal(value.replace(',', '.')) < 0:
            raise ValueError('Допуск не может быть отрицательным')
        return value

class ShortTask(TaskBase):
    kind: Literal['short']
    accepted: Annotated[list[Text], Field(min_length=1, max_length=100)]

class OptionInput(InputModel):
    id: Text
    label: Text

class ChoiceTask(TaskBase):
    kind: Literal['choice']
    options: Annotated[list[OptionInput], Field(min_length=2, max_length=20)]
    correct_option_id: Text

    @model_validator(mode='after')
    def valid_options(self) -> Self:
        ids = {option.id for option in self.options}
        if len(ids) != len(self.options) or self.correct_option_id not in ids:
            raise ValueError('Требуются уникальные ID и существующий правильный вариант')
        return self

class OpenTask(TaskBase):
    kind: Literal['open']
    rubric: Text

TaskInput = Annotated[NumericTask | ShortTask | ChoiceTask | OpenTask,
                      Field(discriminator='kind')]

class PracticeInput(InputModel):
    title: Text
    instructions: Text
    variant_size: Annotated[int, Field(strict=True, ge=1, le=100)]
    tasks: Annotated[list[TaskInput], Field(min_length=1, max_length=100)]
    material_id: RecordId | None = None

    @model_validator(mode='after')
    def valid_size(self) -> Self:
        if self.variant_size > len(self.tasks):
            raise ValueError('Размер варианта больше банка заданий')
        return self
```

- [ ] Применить встроенную очистку `nh3` после получения HTML. Проверять, что у банка с полем `answer` или `tolerance` JSON-число, `NaN` и отрицательный допуск отклоняются; строка `'3,66'` принимается. Для ключа хранить JSON через `model_dump(mode='json')`; при оценивании нормализовать запятую. Выдавать только очищенный HTML.

```python
import nh3

lecture_cleaner = nh3.Cleaner(tags={
    'article', 'section', 'div', 'span', 'h1', 'h2', 'h3', 'h4', 'p', 'br', 'hr',
    'strong', 'em', 'b', 'i', 'sub', 'sup', 'ul', 'ol', 'li', 'blockquote',
    'code', 'pre', 'table', 'thead', 'tbody', 'tr', 'th', 'td', 'details', 'summary',
}, clean_content_tags={'title', 'script', 'style', 'form', 'iframe', 'object',
                       'template', 'button', 'input'}, attributes={})

def sanitize_lecture(html: str) -> str:
    return lecture_cleaner.clean(html)
```

- [ ] Пример файла для `docs/content-format.md` и контрактного теста:

```json
{"title":"Системы счисления","instructions":"Переведи число.","variant_size":1,"tasks":[{"kind":"numeric","prompt":"Переведи 1011₂ в десятичную систему.","points":2,"answer":"11","tolerance":"0"},{"kind":"open","prompt":"Объясни роль основания системы счисления.","points":2,"rubric":"1 балл за определение, 1 балл за пример."}]}
```

- [ ] Реализовать `new_revision(db, material_id, kind, payload) -> Revision`, `publish_revision(db, revision_id) -> Revision`. Для существующего материала брать блокировку строки `material` при выделении номера, допустимый `kind` не менять. Каждая загрузка создаёт черновик; публикация односторонняя и идемпотентная. Опубликованных записей не обновлять. Результат `revision`: `{id,material_id,number,kind,title,state}`; ключи остаются в БД. Запуск: `uv run --directory backend pytest -q tests/test_materials.py`.

## Этап B. Учебный цикл

### Задача 4. Варианты, проведение и история

**Файлы:** `backend/app/{variants,classrooms,main}.py`, `backend/alembic/versions/0002_classroom.py`, `backend/tests/{test_variants,test_classrooms}.py`.

**Контракты:** `GET /api/teacher/groups/{group_id}/planning` возвращает для каждого материала `{material_id,title,kind,status,history_version,active,last_ended,revisions}`; `status` — `never`, `active`, `held`, `history_version` — ID последнего открытия или `null`. `GET /api/teacher/groups/{group_id}/materials/{material_id}/runs` выдаёт историю в порядке от новых к старым. Запуск: `POST /api/teacher/runs {group_id,material_id,revision_id,mode,expected_history_version,request_id}`, `mode` — `first|repeat`, `request_id` — UUID. Закрытие: `POST /api/teacher/runs/{id}/close`. DTO сеанса: `{id,group_id,material_id,revision_id,opened_at,expires_at,ended_at,joined_count,code}`; `code` только у активного сеанса в ответе преподавателю, иначе `null`.

Модель Pydantic `StartRun(InputModel)` объявляет три ID как `RecordId`, `mode: Literal['first','repeat']`, `expected_history_version: RecordId | None` (поле обязательно, допускается `null`) и `request_id: UUID`. `check_history` отдельно проверяет историю в БД под блокировкой.

- [ ] Тесты: A провела материал, B остаётся `never`; два первых открытия не создают две строки; повторный `request_id` после закрытия возвращает исходный сеанс без нового; тот же `request_id` с иным телом → 409; два подтверждения одного состояния, доставленные по разные стороны закрытия первого повтора, дают лишь один новый сеанс; запуск после истечения не показывает просроченный код; подтверждение v1 не приводит к запуску v2; при нехватке банка нет ни сеанса, ни частичных назначений. Гонки запускать через независимые транзакции и `Barrier`/`Event`, без ожидания `sleep`.

```python
from uuid import uuid4

def test_stale_repeat_cannot_open_another_run(teacher, published_lecture, group):
    # Fixtures: published_lecture — DTO опубликованной редакции, group — DTO группы.
    endpoint = '/api/teacher/runs'
    body = {
        'group_id': group['id'], 'material_id': published_lecture['material_id'],
        'revision_id': published_lecture['id'], 'mode': 'first',
        'expected_history_version': None, 'request_id': str(uuid4()),
    }
    response = teacher.post(endpoint, json=body)
    assert response.status_code == 200
    first = response.json()
    assert teacher.post(f"{endpoint}/{first['id']}/close").status_code == 200
    repeat = {**body, 'mode': 'repeat', 'expected_history_version': first['id'],
              'request_id': str(uuid4())}
    response = teacher.post(endpoint, json=repeat)
    assert response.status_code == 200
    second = response.json()
    assert second['code'] != first['code']
    assert teacher.post(f"{endpoint}/{second['id']}/close").status_code == 200
    replay = teacher.post(endpoint, json=repeat)
    assert replay.status_code == 200
    assert replay.json()['id'] == second['id']
    assert replay.json()['code'] is None
    stale = teacher.post(endpoint, json={**repeat, 'request_id': str(uuid4())})
    assert stale.status_code == 409
    assert stale.json()['error']['code'] == 'HISTORY_CHANGED'
```

```python
from itertools import combinations, islice
from math import comb

def free_sets(task_ids: list[int], size: int, used: set[tuple[int, ...]], needed: int):
    available = comb(len(task_ids), size) - len(used)
    if available < needed:
        raise ApiError(409, 'BANK_CAPACITY', 'Не хватает вариантов',
                       {'available': available, 'needed': needed})
    candidates = (ids for ids in combinations(sorted(task_ids), size) if ids not in used)
    return list(islice(candidates, needed))
```

- [ ] Реализовать `reserve_assignments(db: Session, revision_id: int, student_ids: list[int]) -> None`. Читать размер и задачи из опубликованной редакции. Выбрать учеников без назначения; `free_sets` работает с каноническими кортежами, не перебирает все комбинации, если уже набран нужный объём. Сопоставлять варианты с учениками в стабильном порядке ID; вторичный `UNIQUE` защищает от нарушения инварианта. Для MVP объём данных небольшой, поэтому все запуски сериализовать **одним PostgreSQL advisory lock** в транзакции. Это также защищает подбор уникального активного кода между группами; не держать этот lock на простом просмотре, логине или проверке ответов.

```python
from dataclasses import dataclass
from datetime import datetime
import secrets
from sqlalchemy import text

@dataclass(frozen=True)
class RunTimes:
    expires_at: datetime
    closed_at: datetime | None

def is_active(run: RunTimes, now: datetime) -> bool:
    return now < run.expires_at and (run.closed_at is None or now < run.closed_at)

def check_history(mode: str, expected: int | None, latest: int | None) -> None:
    first = mode == 'first' and expected is None and latest is None
    repeat = mode == 'repeat' and latest is not None and expected == latest
    if not (first or repeat):
        raise ApiError(409, 'HISTORY_CHANGED', 'История изменилась. Подтверди запуск заново.')

def lock_start(db):
    db.execute(text('select pg_advisory_xact_lock(70421501)'))

def new_code(reserved: set[str]) -> str:
    if len(reserved) >= 1_000_000:
        raise ApiError(503, 'NO_FREE_CODES', 'Нет свободных кодов')
    while (code := f'{secrets.randbelow(1_000_000):06d}') in reserved:
        pass
    return code
```

- [ ] Транзакция `open_run(db, body: StartRun) -> RunView`: взять `lock_start`, проверить существующий `request_id` и точное совпадение исходного тела (`mode` хранится как `start_mode`); затем проверить принадлежность и состояние редакции. Получить последнюю строку пары с `FOR UPDATE`, после захвата взять `clock_timestamp()` из PostgreSQL. Если последняя ещё активна — 409 `RUN_ACTIVE` с ID, фронт обновляет список и показывает код действующего сеанса. Иначе вызвать `check_history`. Получить список учеников группы, выдать варианты для практической, затем собрать множество кодов активных сеансов и исключить ещё код предыдущего сеанса этой пары. Записать `classroom_run`, `run_member` для каждого допущенного, всё одним commit. Время открытия и окончания считать в БД; `expires_at = opened_at + 2 часа`. `end_run(db,id)` берёт блокировку только строки сеанса, не берёт advisory lock; закрывает активный сеанс, закрытый/истёкший оставляет неизменным. Все присоединения и записи ответа берут блокировки в порядке сеанс → прогресс → ответ; ручная проверка берёт прогресс → ответ и не блокирует сеанс.
- [ ] Для истории считать `ended_at = min(expires_at, closed_at or expires_at)` только у неактивных. `joined_count = count(run_member.first_login_at)`. При активном повторе `active` и `last_ended` заполнены одновременно; время последнего завершённого проведения — его `opened_at`. Для теста времени корректировать `expires_at` и `opened_at` тестовыми SQL, не менять время ОС. Запуск: `uv run --directory backend pytest -q tests/test_variants.py tests/test_classrooms.py`.

### Задача 5. Вход ученика, допуск и ограничение попыток

**Файлы:** `backend/app/{auth,student,main}.py`, `backend/alembic/versions/0002_classroom.py`, `backend/tests/test_student_access.py`.

**Контракты:** `POST /api/student/login {code,group_code,last_name,first_name}`, `GET /api/student/me`, `POST /api/student/logout`. `me` возвращает `{student_id,group_code,display_name,run_id,material_title,kind,revision_id,expires_at}`. Без сессии — 401 `NO_SESSION`, завершённый сеанс — 403 `SESSION_CLOSED`, неверные данные — 401 `LOGIN_REJECTED`, превышение лимита — 429 `TOO_MANY_ATTEMPTS`.

- [ ] Тесты: код `004201` проходит только с правильной группой, ошибка в имени не создаёт строку и не выдаёт чужое имя, повторные входы не меняют явку, добавленный ученик не допускается до следующего открытия, новый успешный вход отзывает старую сессию этого браузера, закрытие/истечение лишает доступа, ограничитель учитывает неудачи даже после ответа 401.
- [ ] `StudentLoginInput` расширяет `RosterRow` полем `code: LessonCode`; FastAPI валидирует его до вызова сервисной функции. Реализовать ограничитель в отдельной транзакции **до** проверки логина в БД: для ученика 120 попыток на адрес и 300 на нормализованную группу за 5 минут; для преподавателя 10 на адрес за 5 минут. Считать все попытки, прошедшие структурную проверку, в том числе успешные; запрос 422 не проверяет код/пароль в БД. Ключ адреса брать из `request.client.host` с доверенной конфигурацией Uvicorn, не из присланного пользователем заголовка; ключ группы HMAC от `key(group_code)`. Окно вычислять по времени БД. Для 429 выдавать `Retry-After` до следующего окна. Строки с неизвестными группами не сохраняют исходные значения. Проверить, что строка `'004201'` принимается, а число `4201` и строка с шестью не-ASCII цифрами дают 422.

```sql
INSERT INTO login_bucket(scope, key_hash, window_start, count)
VALUES (:scope, :key_hash, date_bin('5 minutes', clock_timestamp(), TIMESTAMPTZ '2000-01-01'), 1)
ON CONFLICT (scope, key_hash, window_start)
DO UPDATE SET count = login_bucket.count + 1
RETURNING count;
```

- [ ] `login_student(db, form: StudentLoginInput, old_token) -> tuple[str, StudentSessionView]`: найти активный сеанс по коду и группе, взять `FOR UPDATE`, **после** захвата сверить серверное время. Ищется точное нормализованное имя в снимке `run_member` по актуальному написанию, без автоматического выбора по схожести. Универсальный текст отказа: «Проверь код, группу и написание имени. Если не получается, обратись к преподавателю». В одной транзакции зафиксировать первую явку, удалить старый токен и записать хеш нового; cookie `__Host-student` с теми же атрибутами, что у преподавателя, срок — до `expires_at`. Logout отзывает токен даже после закрытия.
- [ ] `require_student(db: Session, token: str, *, lock_run: bool) -> StudentContext` возвращает серверные `student_id,run_id,revision_id,kind`. Сначала определить `run_id` по токену, для мутаций взять `FOR UPDATE` у сеанса, повторно проверить, что токен ещё существует, затем взять `clock_timestamp()` и проверить срок. Не принимать ID ученика, сеанса или редакции из тела ученического запроса на материал. Для любого чтения проверять срок; открытие материала, которое создаёт прогресс, проводить как мутацию. Запуск: `uv run --directory backend pytest -q tests/test_student_access.py`.

### Задача 6. Прохождение, оценки и отчёт

**Файлы:** `backend/app/{student,grading,reports,main}.py`, `backend/alembic/versions/0003_progress.py`, `backend/tests/{test_grading,test_progress,test_reports}.py`.

**Контракты:**

| Маршрут | Вход и выход |
|---|---|
| `POST /api/student/work/open` | Без тела. Возвращает `WorkView`. При первом вызове выставляет `started_at`, при следующих не меняет отметку. |
| `POST /api/student/work/read` | Без тела. Только для лекции; идемпотентно фиксирует `read_at`, возвращает `WorkView`. |
| `PUT /api/student/work/draft` | `{answers:[{task_id,value}]}`. Целиком заменяет черновик, возвращает `WorkView`. |
| `POST /api/student/work/submit` | `{answers:[{task_id,value}]}` — финальная версия, независимо от последнего сохранения. Возвращает `WorkView`. |
| `GET /api/teacher/review?group_id=…&revision_id=…` | Список отправленных открытых ответов без оценки: `{student_id,student_name,task_id,prompt,rubric,points,value}[]`. |
| `PUT /api/teacher/review/{revision_id}/{student_id}/{task_id}` | `{score,feedback}`, только для открытого ответа уже сданной практической. Возвращает обновлённую строку отчёта. |
| `GET /api/teacher/reports?group_id=…&revision_id=…` | `{group_id,revision_id,revision_number,title,rows}`; строка `{student_id,student_name,status,started_at,read_at,submitted_at,graded_at,earned_points,max_points}`. |

`WorkView`: `{kind,title,status,started_at,read_at,submitted_at,graded_at,earned_points,max_points,lecture_html}` для лекции, или те же общие поля плюс `{instructions,tasks,answers}` для практики. Публичная задача — `{id,kind,prompt,points,options?}`; публичный ответ — `{task_id,value,score,feedback}`. Ученический `earned_points` равен `null` до завершения проверки. Строковые статусы: `not_started`, `in_progress`, `read`, `pending_review`, `graded`. У строки отчёта до выдачи варианта `max_points` равен `null`; после выдачи — сумма баллов назначенных задач. `earned_points` у несдавшего — `null`, у ожидающего проверки — сумма уже оценённых баллов (в том числе `0`). У лекций оба поля равны `null`.

- [ ] Написать серверные тесты на запятую в десятичном числе, точный допуск, бесконечность, неоднозначное значение теста и нормализацию короткого ответа. Интеграции: черновик переживает закрытие и повторный вход; чужой `task_id`/дубликат `task_id` → 422 без частичной записи; сданная работа после повторного запуска доступна только для чтения; учитель оценивает после закрытия; после последней оценки отчёт меняет `pending_review` на `graded`; строка не начавшего присутствует; публичный ответ не содержит `grading_key`, `answer`, `accepted`, `correct_option_id`, `rubric` ни на каком уровне.

```python
from decimal import Decimal
from pydantic import TypeAdapter, ValidationError

from .roster import key
from .validation import DecimalText

decimal_text = TypeAdapter(DecimalText)

def as_number(value: str) -> Decimal | None:
    try:
        return Decimal(decimal_text.validate_python(value).replace(',', '.'))
    except ValidationError:
        return None

def auto_score(kind: str, value: str, grading_key: dict, points: int) -> int | None:
    if kind == 'open':
        return None
    if kind == 'numeric':
        actual = as_number(value)
        expected = Decimal(grading_key['answer'].replace(',', '.'))
        tolerance = Decimal(grading_key['tolerance'].replace(',', '.'))
        correct = actual is not None and abs(actual - expected) <= tolerance
    elif kind == 'short':
        correct = bool(key(value)) and key(value) in {key(text) for text in grading_key['accepted']}
    elif kind == 'choice':
        correct = value == grading_key['correct_option_id']
    else:
        raise ValueError(f'Unsupported task kind: {kind}')
    return points if correct else 0

def test_numeric_tolerance():
    expected = {'answer': '3.67', 'tolerance': '0.01'}
    assert auto_score('numeric', '3,66', expected, 2) == 2
    assert auto_score('numeric', '3.659', expected, 2) == 0
    assert auto_score('numeric', 'NaN', expected, 2) == 0
```

- [ ] Реализовать явные публичные Pydantic DTO, не сериализовать ORM-модель задания напрямую. `AnswersInput` содержит до 100 `AnswerInput` (`task_id: RecordId`, строгая строка `value` до 4 000 символов), `model_validator` отклоняет повторные ID. `ManualGradeInput` проверяет строгий целый неотрицательный `score` и `feedback` до 4 000 символов; верхнюю границу задаёт конкретное задание в БД. Материал открывается из `require_student(..., lock_run=True)`, назначенные задания читаются только из сохранённого варианта. `read` ставит `read_at` один раз. В черновике допускаются незаполненные поля; перед сдачей требуются непустые значения для всех заданий. Формат `numeric` проверяется через `as_number`, `choice` — по публичным ID вариантов. Математически неверный, но корректно оформленный ответ получает ноль. `short` и `open` принимают текст; рубрика остаётся на стороне преподавателя.
- [ ] Сдача: захватить сеанс и прогресс, проверить набор ID и неизменяемость после `submitted_at`, посчитать оценки, заменить черновик и проставить `submitted_at` в одной транзакции. Для полностью автоматического варианта сразу выставить `graded_at`. При повторной сдаче ответить 409 `ALREADY_SUBMITTED`, ничего не перезаписывать. Ручная оценка: взять `FOR UPDATE` по прогрессу, проверить отправку, тип `open`, принадлежность заданию и `0 <= score <= points`, ограничить комментарий 4 000 символами, обновить оценку и при заполнении всех оценок поставить `graded_at`. Проверку ответа и итоговое состояние сохранять атомарно.
- [ ] Собрать отчёт от списка группы с `LEFT JOIN` к `progress` и `assignment` по редакции; статус берётся из отметок, а не наличия варианта. В тесте гонки удержать блокировку строки занятия одним соединением, попытаться выполнить сдачу или закрытие другим; проверить оба порядка, включая отсутствие отложенной записи после закрытия. Запуск: `uv run --directory backend pytest -q tests/test_grading.py tests/test_progress.py tests/test_reports.py`.

## Этап C. Браузер, материалы и развёртывание

### Задача 7. Ученический и преподавательский интерфейсы

**Файлы:** `backend/app/export_openapi.py`, `frontend/src/{main.tsx,App.tsx,api.ts,contracts.ts,styles.css}`, `frontend/src/generated/`, `frontend/src/student/{Login,Work}.tsx`, `frontend/src/teacher/{Login,Dashboard,Roster,Materials,Planning,Review,Report}.tsx`, `frontend/{playwright.config.ts,openapi-ts.config.ts,openapi.json,package.json,package-lock.json}`, `frontend/e2e/classroom.spec.ts`.

- [ ] Установить браузерные тесты: `npm --prefix frontend install -D @playwright/test`, из `frontend/` выполнить `npx playwright install chromium`. Скрипты пакета: `"test:e2e": "playwright test"`, `"typecheck": "tsc -b --pretty false"`. `playwright.config.ts`: `baseURL` из `E2E_BASE_URL` с локальным `https://localhost`, `workers: 1`, Chromium, `trace: 'retain-on-failure'`; разрешать `ignoreHTTPSErrors` только при `E2E_LOCAL_UNTRUSTED=1` и URL `https://localhost`. Запускать против выделенного тестового Compose-проекта/БД.
- [ ] В браузерном тесте подготовить группу и практику через API в отдельном teacher-context, отправляя `Origin`, тестовый пароль брать из `E2E_TEACHER_PASSWORD`. Использовать опубликованный тестовый банк: две задачи, размер варианта 2, один ученик; число `11` и открытый вопрос. Проверить сначала первый запуск, затем закрытие и явное подтверждение повтора через UI. Отдельный сценарий — импорт CSV и HTML через UI, вход ученика, «Ознакомился» и статус в отчёте. Настроить маршруты `/` и `/teacher`: одна SPA, на `/teacher` проверка учительской сессии, на `/` — ученической. Входы и выходы не переключают роль другого интерфейса.

```ts
import { expect, test } from '@playwright/test';

test('ученик видит вход без аккаунта', async ({ page }) => {
  await page.goto('/');
  await expect(page.getByLabel('Код занятия')).toBeVisible();
  await expect(page.getByLabel('Номер группы')).toBeVisible();
  await expect(page.getByLabel('Фамилия')).toBeVisible();
  await expect(page.getByLabel('Имя', { exact: true })).toBeVisible();
  await expect(page.getByRole('button', { name: 'Войти на занятие' })).toBeEnabled();
});
```

- [ ] Сгенерировать TypeScript-типы, а не дублировать DTO руками. В `app/export_openapi.py` писать `create_app().openapi()` в UTF-8 по пути из аргумента CLI через `json.dumps(schema, ensure_ascii=False, sort_keys=True, indent=2) + '\n'`. Экспорт не запускает lifespan и не требует БД. Вызывать `uv run --directory backend python -m app.export_openapi ../frontend/openapi.json`. Установить `npm --prefix frontend install -D -E @hey-api/openapi-ts`, ввести скрипт `"generate:api": "openapi-ts"`. Хранить схему и `types.gen.ts` вместе с исходниками; после каждого изменения контракта повторять обе команды и проверять, что повторная генерация не меняет файлы. `/openapi.json` на сервере оставлять отключённым. В `contracts.ts` только переэкспорт/алиасы типов и модели состояния UI, не копии Pydantic-моделей.

```ts
// frontend/openapi-ts.config.ts
export default {
  input: './openapi.json',
  output: './src/generated',
  plugins: ['@hey-api/typescript'],
};
```

- [ ] Общий клиент: отправлять cookie на тот же origin, сохранять машинные коды ошибок и `details.fields`. `npm --prefix frontend install react-hook-form@7`: в `Materials` использовать `useForm` и `useFieldArray` для банка, в зависимости от `kind` формировать payload только из полей выбранного типа; ошибки с путём `tasks[index]` отправлять в `setError`, невалидный корень — показывать общим сообщением. Остальным формам достаточно HTML-подсказок; сервер подтверждает все данные. Даты преобразовывать только для отображения.

```ts
export class ApiFailure extends Error {
  constructor(readonly status: number, readonly code: string, message: string,
              readonly fields: { path: (string | number)[]; code: string }[] = []) {
    super(message);
  }
}

export async function api<T>(path: string, init: RequestInit = {}): Promise<T> {
  const res = await fetch(`/api${path}`, { ...init, credentials: 'same-origin', cache: 'no-store' });
  if (!res.ok) {
    const body = await res.json().catch(() => null);
    throw new ApiFailure(res.status, body?.error?.code ?? 'HTTP_ERROR',
      body?.error?.message ?? 'Не удалось выполнить запрос', body?.error?.details?.fields ?? []);
  }
  return (res.status === 204 ? undefined : await res.json()) as T;
}

export function json(method: string, data: unknown): RequestInit {
  return { method, headers: { 'Content-Type': 'application/json' }, body: JSON.stringify(data) };
}

import type { StartRun } from './generated/types.gen';

// Вызвать при открытии подтверждения, а при повторе сетевого запроса
// переиспользовать сохранённый объект целиком.
export function prepareRepeat(input: Omit<StartRun, 'mode' | 'request_id'>): StartRun {
  return { ...input, mode: 'repeat', request_id: crypto.randomUUID() };
}
```

- [ ] `Login`: пользовательский код — `<input type="text" inputMode="numeric" maxLength={6} pattern="[0-9]{6}">`, сохранить ведущие нули. При 429 показать понятное сообщение и не повторять запрос автоматически. `Work`: после входа и восстановления сессии вызвать `POST /student/work/open`; лекцию отображать только из очищенного `lecture_html`. Для вариантов использовать подписанные поля, `radio` у теста, `textarea` у открытого задания, текстовое поле с `inputMode="decimal"` у чисел. Две кнопки: «Сохранить черновик» и «Сдать работу» с подтверждением. При 403 закрыть материал и показать «Занятие завершено». Делать один запрос записи за раз, не хранить код и ответы в `localStorage`. На `pageshow` при восстановлении из браузерного кеша заново проверить сессию. После выхода очищать состояние интерфейса.
- [ ] `Roster` показывает предпросмотр ошибок по номерам строк и редактирование имени; `Materials` принимает HTML, JSON и предоставляет форму для типов `numeric`, `short`, `choice`, `open`. Для JSON читается файл, разбирается JSON и отправляется тот же `PracticeInput`; ошибка схемы показывается рядом с полем или в общем блоке. `Planning` после выбора группы показывает материалы, активный сеанс и последнее завершённое проведение с явкой, включая «Никто не вошёл». История открывается из строки материала; у старых сеансов нет кода. Для `never` — «Начать занятие»; для `active` — «Показать код» и «Завершить занятие»; для `held` — «Провести повторно». Модалка повтора замораживает группу, редакцию и `history_version`, создаёт `crypto.randomUUID()` один раз на подтверждение и показывает, что статистика выбранной редакции сохранится, а данные иной редакции не переносятся. При сетевом повторе использовать тот же UUID и тело; при `RUN_ACTIVE`/`HISTORY_CHANGED` обновить данные, не повторять запуск автоматически.
- [ ] `Review` показывает рубрику и ответ, разрешает целый балл между нулём и максимумом; `Report` показывает выбранную редакцию, все строки и предварительные баллы отдельной отметкой. Проверить клавиатурную навигацию, подписи полей, видимые ошибки (`role="alert"`) и фокус после закрытия модалки. Команды: `npm --prefix frontend run typecheck`, `npm --prefix frontend run build`, `npm --prefix frontend run test:e2e`.

### Задача 8. Девять лекций и девять практических

**Файлы:** `backend/app/seed.py`, `backend/seed/manifest.json`, `backend/seed/lectures/01.html`–`09.html`, `backend/seed/practices/01.json`–`09.json`, `backend/tests/test_seed.py`, `docs/content-format.md`.

- [ ] Создать манифест с 18 записями `{key,kind,title,file,source}`. Ключи `lecture-01`…`lecture-09`, `practice-01`…`practice-09`; `source` содержит фактическое имя оригинала из `lessons/`, не путь, который будет опубликован. Перенести текст каждого пронумерованного занятия в соответствующий `backend/seed/lectures/NN.html`: сохранить определения, таблицы и формулы; самопроверку, которая ранее зависела от JS, представить вопросом и статическим разбором в `details/summary`. Не импортировать `informatics_1.html`; сравнить очищенный результат с оригиналом вручную.
- [ ] Для каждой строки таблицы подготовить JSON в формате задачи 3, с исходными баллами там, где они подходят к новому варианту. Сделать банк из **не менее семи** содержательно различных заданий, выбирать четыре; `C(7,4)=35`, запас относительно 15. Повторять тип упражнения можно, но условия и проверяемые решения должны действительно различаться. Если какое-либо исходное действие не даёт однозначного результата (система конкретного ПК, свободное объяснение), перенести его в `open` с рубрикой. Шаблон рубрики: явно перечислить проверяемый результат, обоснование и баллы за каждый критерий.

| № | Содержание банка | Проверка автора перед публикацией |
|---|---|---|
| 01 | Архитектуры многопроцессорных систем: классификация, параллелизм, сравнение сценариев | Терминология совпадает с лекцией, сравнение оценивается по объяснению |
| 02 | Закон Амдала: расчёт ускорения, предел и объяснение модели | Пересчитать `1 / ((1-p) + p/N)` для каждого набора исходных данных |
| 03 | Исследование компьютера: поиск характеристик, интерпретация и итоговый анализ | Не считать конфигурацию конкретного ПК универсальным правильным ответом |
| 04 | Кодирование и передача информации: объём, скорость, время передачи | Явно указать единицы и основание перевода, например байты/биты и KiB/kB |
| 05 | Системы управления: вход, состояние, выход, обратная связь | Различать наблюдение и управляющее воздействие; модели проверять по рубрике |
| 06 | Позиционная запись: разряды, основание, запись дроби | Пересчитать суммы; в исходнике работа 6 содержит несогласованные условия и ответы |
| 07 | Перевод и вычисления в системах счисления | Проверить задачи независимым переводом в десятичную систему |
| 08 | Числа в памяти и объём текста | Указать разрядность, знак и способ представления; уточнить кодировку текста |
| 09 | Изображения и звук: разрешение, глубина, частота и каналы | Указать округление и отсутствие сжатия, если используется расчёт сырого объёма |

Пример вычисляемого ключа для № 02:

```python
from decimal import Decimal

p = Decimal('0.8')
n = Decimal(4)
expected = (Decimal(1) / ((1 - p) + p / n)).quantize(Decimal('0.001'))
assert expected == Decimal('2.500')
# Условие: 80 % работы распараллеливается на 4 ядра; округли до тысячных.
# JSON: "kind": "numeric", "answer": "2.500", "tolerance": "0.001"
```

- [ ] `python -m app.seed`: читать манифест и валидировать все девять JSON и девять HTML перед любой записью; загрузить и опубликовать через функции задачи 3 в одной транзакции. Запуск параллельно сериализовать advisory lock с отдельным ключом. Повторный запуск пропускает существующий `material.seed_key`; редакции, вручную опубликованные преподавателем, не трогает. Docker-образ backend копирует только проверенные файлы `backend/seed/`, исходники остаются вне образа.
- [ ] Автотест: чистая БД после запуска содержит 18 опубликованных материалов, повторный запуск оставляет то же число; по каждой практической открыть занятия для нескольких групп общей численностью 15, убедиться в 15 разных отсортированных массивах, повторно открыть одну группу и сравнить исходный набор назначений ученика. Дополнить проверкой ключей на выборке вычислений по каждой числовой теме. Запуск: `uv run --directory backend pytest -q tests/test_seed.py`. Заполнение локального/тестового сервера: `docker compose exec -T backend uv run --no-sync python -m app.seed`.

### Задача 9. Приёмка, запуск на сервере и восстановление

**Файлы:** `docs/deployment.md`, `README.md`, `.env.example`, `compose.test.yaml`; исправления только в файлах той задачи, которую выявила проверка.

- [ ] В `README.md` описать запуск с нуля, роли, импорт CSV, загрузку материалов, планирование, историю и ручную проверку. В `docs/deployment.md` указать: Linux-сервер с Docker Compose v2, домен с корректными DNS A/AAAA, доступные 80/443, внешний URL в `SITE_ADDRESS`/`PUBLIC_ORIGIN`; `PUBLIC_ORIGIN` — `https://домен` без завершающего слеша. Не публиковать PostgreSQL и Uvicorn, не использовать `compose.test.yaml` на сервере. Сгенерировать `APP_SECRET` длиной не менее 32 случайных байт и Argon2id-хеш учительского пароля; хеш генерировать с `getpass`, не передавать пароль аргументом командной строки.

```powershell
# Из корня репозитория после установки зависимостей backend
uv run --directory backend python -c "import secrets; print(secrets.token_urlsafe(32))"
uv run --directory backend python -c "from getpass import getpass; from argon2 import PasswordHasher; print(PasswordHasher().hash(getpass()))"
docker compose config --quiet
docker compose up -d --build
docker compose exec -T backend uv run --no-sync python -m app.seed
```

- [ ] Проверить тестовую инсталляцию. На хосте запустить PostgreSQL с тестовым override, потом тесты с отдельной БД; при использовании Windows выставлять среду через `$env:TEST_DATABASE_URL = 'postgresql+psycopg://classroom:local-test@127.0.0.1:55432/classroom_test'`, указывая реальный пароль тестового окружения. Для HTTPS проверить доверие локальной CA, не отключая проверку TLS. Скопировать локальный публичный корневой сертификат командой `docker compose cp caddy:/data/caddy/pki/authorities/local/root.crt ./local-caddy-root.crt`; на Linux использовать `curl --cacert ./local-caddy-root.crt https://localhost/api/health`, на Windows — `curl.exe --cacert ./local-caddy-root.crt https://localhost/api/health`. На внешнем сервере `curl -fsS https://$DOMAIN/api/health` должен работать с обычным доверием браузера, без кастомной CA. Проверить с Linux-ПК класса после развёртывания.
- [ ] Выполнить приёмку в выделенном окружении: две группы, один материал, старт и закрытие в первой; во второй статус «Ещё не проводилось». В первой проверить дату, явку и диалог повтора; открыть повтор с новым кодом, убедиться, что старый код не даёт войти. Проверить сценарий автоматического истечения SQL-фикстурой, а не ожиданием двух часов. Закрыть практическую с открытым ответом, оценить затем у преподавателя, проверить итог в отчёте. Сверить 18 импортированных страниц, проверить лог FastAPI/Caddy: пароли, коды и имена не попадают в URL/лог тела запроса.
- [ ] На Linux описать резервное копирование и проверить восстановление **в отдельную БД**, а не поверх сайта. Перед миграциями сохранять дамп и защищать файл как персональные данные. Хранящийся отдельно от БД `.env` восстанавливать из защищённого хранилища. На Windows команды перенаправления бинарного дампа ниже не запускать в PowerShell 5.1.

```bash
umask 077
docker compose exec -T db pg_dump -U classroom -Fc classroom > classroom.dump
docker compose exec -T db createdb -U classroom classroom_restore
docker compose exec -T db pg_restore --exit-on-error -U classroom -d classroom_restore < classroom.dump
docker compose exec -T db psql -U classroom -d classroom_restore -c 'SELECT count(*) FROM material;'
```

- [ ] Финальный прогон: `uv run --directory backend ruff check app tests`, `uv run --directory backend pytest -q`, `uv run --directory backend python -m app.export_openapi ../frontend/openapi.json`, `npm --prefix frontend run generate:api`, `npm --prefix frontend run typecheck`, `npm --prefix frontend run build`, `npm --prefix frontend run test:e2e`, `docker compose config --quiet`. Сохранить результат прогонов и отдельно отметить, проверялся ли боевой домен и браузер в классе. Если домен или доступ к ПК ещё не предоставлен, приёмка HTTPS с публичным сертификатом и проверка из класса остаются отдельными шагами, а не считаются пройденными локально.
