import hashlib
import hmac
import secrets
from datetime import timedelta

from argon2 import PasswordHasher
from argon2.exceptions import InvalidHashError, VerificationError
from fastapi import APIRouter, Request, Response
from sqlalchemy import delete
from sqlalchemy.dialects.postgresql import insert as pg_insert
from sqlalchemy.dialects.sqlite import insert as sqlite_insert
from sqlalchemy.orm import Session

from .db import DB, now
from .errors import ApiError
from .models import LoginBucket, TeacherSession
from .validation import TeacherLogin

router = APIRouter(prefix='/api/teacher', tags=['teacher'])
TEACHER_COOKIE = '__Host-teacher'
STUDENT_COOKIE = '__Host-student'
COOKIE = dict(path='/', secure=True, httponly=True, samesite='lax')


def token_hash(token: str) -> str:
    return hashlib.sha256(token.encode()).hexdigest()


def token_from(request: Request, name: str) -> str:
    return token_hash(request.cookies.get(name, ''))


def issue_token():
    token = secrets.token_urlsafe(32)
    return token, token_hash(token)


def limit(request: Request, *rules: tuple[str, str, int]):
    over = False
    secret = request.app.state.settings.app_secret.get_secret_value().encode()
    with Session(request.app.state.engine) as db, db.begin():
        stamp = now(db)
        window = stamp.replace(minute=stamp.minute // 5 * 5, second=0, microsecond=0)
        db.execute(delete(LoginBucket).where(LoginBucket.window_start < window - timedelta(days=1)))
        insert = pg_insert if db.get_bind().dialect.name == 'postgresql' else sqlite_insert
        for scope, key, maximum in rules:
            digest = hmac.new(secret, key.encode(), 'sha256').hexdigest()
            stmt = insert(LoginBucket).values(scope=scope, key_hash=digest, window_start=window, count=1)
            count = db.scalar(stmt.on_conflict_do_update(
                index_elements=['scope', 'key_hash', 'window_start'], set_={'count': LoginBucket.count + 1},
            ).returning(LoginBucket.count))
            over |= count > maximum
    if over:
        seconds = max(1, int((window + timedelta(minutes=5) - stamp).total_seconds()) + 1)
        raise ApiError(429, 'TOO_MANY_ATTEMPTS', 'Слишком много попыток. Попробуйте через несколько минут.',
                       headers={'Retry-After': str(seconds)})


def require_teacher(db: Session, request: Request):
    session = db.get(TeacherSession, token_from(request, TEACHER_COOKIE))
    if session is None or session.expires_at <= now(db):
        raise ApiError(401, 'NO_SESSION', 'Войдите как преподаватель')


@router.post('/login', status_code=204)
def login(body: TeacherLogin, request: Request, response: Response, db: DB):
    limit(request, ('teacher', request.client.host if request.client else '-', 10))
    settings = request.app.state.settings
    username_matches = hmac.compare_digest(body.username.encode(), settings.teacher_username.encode())
    try:
        password_matches = PasswordHasher().verify(settings.teacher_password_hash.get_secret_value(),
                                                   body.password.get_secret_value())
    except (InvalidHashError, VerificationError):
        password_matches = False
    if not (username_matches and password_matches):
        raise ApiError(401, 'LOGIN_REJECTED', 'Неверный логин или пароль')
    token, digest = issue_token()
    with db.begin():
        db.execute(delete(TeacherSession).where(TeacherSession.token_hash == token_from(request, TEACHER_COOKIE)))
        stamp = now(db)
        db.execute(delete(TeacherSession).where(TeacherSession.expires_at <= stamp))
        db.add(TeacherSession(token_hash=digest, expires_at=stamp + timedelta(hours=8)))
    response.set_cookie(TEACHER_COOKIE, token, max_age=28800, **COOKIE)


@router.post('/logout', status_code=204)
def logout(request: Request, response: Response, db: DB):
    with db.begin():
        db.execute(delete(TeacherSession).where(TeacherSession.token_hash == token_from(request, TEACHER_COOKIE)))
    response.delete_cookie(TEACHER_COOKIE, **COOKIE)


@router.get('/me', status_code=204)
def me(request: Request, db: DB):
    require_teacher(db, request)
