from alembic import context
from sqlalchemy import create_engine
from sqlalchemy.pool import NullPool

from sahut.config import Settings
from sahut.database import Base, database_url

url = context.config.attributes.get("url")
if url is None:
    url = database_url(Settings())

engine = create_engine(url, poolclass=NullPool, hide_parameters=True)
with engine.connect() as connection:
    context.configure(connection=connection, target_metadata=Base.metadata)
    with context.begin_transaction():
        context.run_migrations()
