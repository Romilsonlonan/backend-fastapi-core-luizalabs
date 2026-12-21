import os
import sys
from logging.config import fileConfig

from sqlalchemy import create_engine, pool

from alembic import context

# Adicionar o diretório raiz do projeto ao sys.path
sys.path.append(os.path.abspath(os.path.join(os.path.dirname(__file__), '..')))

# Importar settings e modelos
from app.config import settings
from app import models  # noqa: F401 — garante que todos os modelos são registrados
from app.database import Base

# this is the Alembic Config object
config = context.config

# Override da URL do banco via settings (respeita a variável de ambiente)
config.set_main_option('sqlalchemy.url', settings.DATABASE_URL)

# Configurar logging
if config.config_file_name is not None:
    fileConfig(config.config_file_name)

# Metadata para suporte a autogenerate
target_metadata = Base.metadata


def run_migrations_offline() -> None:
    """Executa migrations em modo offline (sem conexão real ao banco)."""
    url = config.get_main_option('sqlalchemy.url')
    context.configure(
        url=url,
        target_metadata=target_metadata,
        literal_binds=True,
        dialect_opts={'paramstyle': 'named'},
    )

    with context.begin_transaction():
        context.run_migrations()


def run_migrations_online() -> None:
    """Executa migrations em modo online (com conexão real ao banco)."""
    connect_args = {}
    if settings.is_sqlite:
        connect_args['check_same_thread'] = False

    connectable = create_engine(
        settings.DATABASE_URL,
        connect_args=connect_args,
        poolclass=pool.NullPool,
    )

    with connectable.connect() as connection:
        context.configure(
            connection=connection,
            target_metadata=target_metadata,
        )

        with context.begin_transaction():
            context.run_migrations()


if context.is_offline_mode():
    run_migrations_offline()
else:
    run_migrations_online()
