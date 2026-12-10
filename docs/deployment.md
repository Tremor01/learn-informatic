# Развёртывание и проверка

## Настройка

Из корня репозитория выполните `cp .env.example .env` (PowerShell: `Copy-Item .env.example .env`). В `.env` задайте `POSTGRES_PASSWORD`, обновите пароль в `DATABASE_URL` (URL-кодирование для специальных символов), установите случайный `APP_SECRET`, задайте `TEACHER_USERNAME` (по умолчанию `teacher`) и `TEACHER_PASSWORD_HASH`. Для Compose поместите Argon2-хеш в одинарные кавычки: в нём встречается `$`.

```sh
uv run --directory backend python -c "import secrets; print(secrets.token_urlsafe(32))"
uv run --directory backend python -c "from getpass import getpass; from argon2 import PasswordHasher; print(PasswordHasher().hash(getpass()))"
```

На сервере настройте DNS A/AAAA вашего домена на адрес сервера и откройте TCP 80/443 (UDP 443 опционален для HTTP/3). Для `study.example.org` задайте `SITE_ADDRESS=study.example.org` и `PUBLIC_ORIGIN=https://study.example.org` без завершающего слеша. Caddy получает сертификат автоматически. Если подсеть `172.30.50.0/24` уже используется, измените её вместе с доверенным адресом прокси в `compose.yaml` и `backend/Dockerfile`.

```sh
docker compose config --quiet
docker compose up -d --build
curl -fsS https://study.example.org/api/health
```

При запуске PostgreSQL проходит healthcheck, `migrate` применяет Alembic и загружает недостающие материалы курса, затем стартует приложение. Для проверки импорта выполните `docker compose logs migrate`. На хосте опубликованы только порты Caddy. Не запускайте `compose.test.yaml` на сервере. Для `https://localhost` Caddy использует локальную CA: публичный корень можно получить командой `docker compose cp caddy:/data/caddy/pki/authorities/local/root.crt ./local-caddy-root.crt` и проверить соединение `curl --cacert local-caddy-root.crt https://localhost/api/health`.

## Тесты

```sh
uv run --directory backend pytest -q
npm --prefix frontend ci
npm --prefix frontend run build
```

По умолчанию тесты API используют изолированный SQLite. Для проверки реальных миграций, блокировок и PostgreSQL запустите `docker compose -f compose.yaml -f compose.test.yaml up -d db`, создайте `docker compose exec -T db createdb -U classroom classroom_test` и передайте `TEST_DATABASE_URL=postgresql+psycopg://classroom:ВАШ_ПАРОЛЬ@127.0.0.1:55432/classroom_test` в окружении. Тесты очищают **только** переданную тестовую БД; имя должно оканчиваться на `_test`.

Для Playwright используйте выделенный локальный экземпляр сайта. В `frontend/` один раз выполните `npx playwright install --only-shell chromium`, затем `npm run test:e2e`. Передайте `E2E_BASE_URL`, `E2E_TEACHER_PASSWORD` и `E2E_TEACHER_USERNAME`, если он отличается от `teacher`. Для локального Caddy без доверия OS задайте `E2E_LOCAL_UNTRUSTED=1`. Тесты создают свои группы и материалы.

После изменения схемы API:

```sh
uv run --directory backend python -m app.export_openapi ../frontend/openapi.json
npm --prefix frontend run generate:api
npm --prefix frontend run typecheck
```

## Резервная копия

На Linux сохраните дамп перед обновлением схемы. Храните `.env` отдельно в защищённом месте. Проверьте копию восстановлением в новую, пустую БД:

```sh
umask 077
docker compose exec -T db pg_dump -U classroom -Fc classroom > classroom.dump
docker compose exec -T db createdb -U classroom classroom_restore
docker compose exec -T db pg_restore --exit-on-error -U classroom -d classroom_restore < classroom.dump
docker compose exec -T db psql -U classroom -d classroom_restore -c 'SELECT count(*) FROM material;'
```
