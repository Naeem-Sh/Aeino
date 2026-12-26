"""Async SQLAlchemy engine and session factory."""

from collections.abc import AsyncGenerator

from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker, create_async_engine

from settings import settings

engine = create_async_engine(
    settings.database_url,
    echo=settings.environment == "dev",
    pool_pre_ping=True,
    pool_size=10,
    max_overflow=20,
    # PgBouncer in transaction mode multiplexes one client connection across
    # many backend connections. asyncpg's prepared-statement cache assumes a
    # stable backend connection, so cached PS names (`__asyncpg_stmt_NNN__`)
    # vanish whenever pgbouncer hands the next query to a different backend
    # → `InvalidSQLStatementNameError`. Disabling both caches forces every
    # query to be sent as plain SQL, which pgbouncer handles correctly.
    # See: https://magicstack.github.io/asyncpg/current/faq.html#why-am-i-getting-prepared-statement-errors
    connect_args={
        "statement_cache_size": 0,
        "prepared_statement_cache_size": 0,
    },
)

AsyncSessionLocal = async_sessionmaker(
    engine,
    class_=AsyncSession,
    expire_on_commit=False,
)


async def get_db_session() -> AsyncGenerator[AsyncSession]:
    async with AsyncSessionLocal() as session:
        try:
            yield session
            await session.commit()
        except Exception:
            await session.rollback()
            raise
