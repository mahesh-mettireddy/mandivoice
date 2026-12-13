from alembic import context
from adapters.access import engine

with engine.connect() as connection:
    context.configure(connection=connection,transactional_ddl=True)
    with context.begin_transaction():
        connection.exec_driver_sql("SELECT pg_advisory_xact_lock(4161212)")
        context.run_migrations()
