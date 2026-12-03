from alembic import context

from app import models
from app.db import engine_for
from app.settings import Settings


def run():
    url = Settings().database_url
    if context.is_offline_mode():
        context.configure(url=url, target_metadata=models.Base.metadata, literal_binds=True)
        with context.begin_transaction():
            context.run_migrations()
    else:
        engine = engine_for(url)
        with engine.connect() as connection:
            context.configure(connection=connection, target_metadata=models.Base.metadata)
            with context.begin_transaction():
                context.run_migrations()
        engine.dispose()


run()
