import logging
from contextlib import asynccontextmanager

from fastapi import FastAPI, Request
from fastapi.exceptions import RequestValidationError
from fastapi.responses import JSONResponse
from pydantic import ValidationError
from sqlalchemy import select
from sqlalchemy.exc import SQLAlchemyError
from sqlalchemy.orm import Session

from . import auth, classrooms, materials, reports, roster, student
from .db import DB, engine_for
from .demo_student import prepare_demo
from .errors import ApiError, invalid_fields
from .settings import Settings

logger = logging.getLogger('uvicorn.error')


def create_app(settings: Settings | None = None, *, testing=False) -> FastAPI:
    @asynccontextmanager
    async def lifespan(app):
        if settings is None:
            configure(app, Settings())
        try:
            if app.state.settings.auto_create_demo_student:
                try:
                    with Session(app.state.engine) as db, db.begin():
                        prepare_demo(db)
                except ApiError as exc:
                    logger.warning('Демозанятие не открыто: %s', exc.body['error']['message'])
            yield
        finally:
            app.state.engine.dispose()

    def configure(app, config):
        app.state.settings = config
        app.state.engine = engine_for(config.database_url, testing=testing)

    app = FastAPI(title='Учебный класс', docs_url=None, redoc_url=None, openapi_url=None, lifespan=lifespan)
    if settings is not None:
        configure(app, settings)

    @app.middleware('http')
    async def access_headers(request: Request, call_next):
        private_api = request.url.path.startswith('/api/')
        if private_api and request.method in {'POST', 'PUT', 'PATCH', 'DELETE'} and (
            request.headers.get('origin') != request.app.state.settings.public_origin
        ):
            return JSONResponse(ApiError(403, 'ORIGIN_REJECTED', 'Запрос с другого сайта отклонён').body,
                                status_code=403, headers={'Cache-Control': 'no-store'})
        response = await call_next(request)
        if private_api:
            response.headers['Cache-Control'] = 'no-store'
        return response

    @app.exception_handler(ApiError)
    async def api_error(_request, exc):
        return JSONResponse(exc.body, status_code=exc.status, headers=exc.headers)

    @app.exception_handler(RequestValidationError)
    @app.exception_handler(ValidationError)
    async def validation_error(_request, exc):
        return JSONResponse(ApiError(422, 'VALIDATION_ERROR', 'Проверьте введённые данные',
                                     {'fields': invalid_fields(exc)}).body, status_code=422)

    @app.get('/api/health')
    def health(db: DB) -> dict[str, str]:
        try:
            db.execute(select(1))
        except SQLAlchemyError:
            raise ApiError(503, 'DATABASE_UNAVAILABLE', 'База данных недоступна') from None
        return {'status': 'ok'}

    for router in (auth.router, roster.router, materials.router, classrooms.router, student.router, reports.router):
        app.include_router(router)
    return app


app = create_app()
