"""
Configuração do banco de dados com SQLAlchemy.
Suporta SQLite (dev) e PostgreSQL (produção) via DATABASE_URL.
"""
from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker, DeclarativeBase
from .config import settings


def _build_engine():
    """Cria engine com argumentos corretos para cada banco."""
    kwargs = {}
    if settings.is_sqlite:
        # SQLite exige check_same_thread=False para uso com FastAPI/threads
        kwargs['connect_args'] = {'check_same_thread': False}
    else:
        # PostgreSQL: pool de conexões para melhor performance
        kwargs['pool_size'] = 10
        kwargs['max_overflow'] = 20
        kwargs['pool_pre_ping'] = True  # Verifica conexão antes de usar

    return create_engine(settings.DATABASE_URL, **kwargs)


engine = _build_engine()

SessionLocal = sessionmaker(autocommit=False, autoflush=False, bind=engine)


class Base(DeclarativeBase):
    """Base class para todos os modelos SQLAlchemy."""
    pass


def get_db():
    """Dependency do FastAPI para injetar sessão de banco por request."""
    db = SessionLocal()
    try:
        yield db
    finally:
        db.close()
