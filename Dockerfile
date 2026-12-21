# ============================================================
# Stage 1: Builder — instala dependências com Poetry
# ============================================================
FROM python:3.12-slim AS builder

WORKDIR /app

# Variáveis de ambiente para Poetry
ENV POETRY_VERSION=1.8.3 \
    POETRY_HOME="/opt/poetry" \
    POETRY_VIRTUALENVS_IN_PROJECT=true \
    POETRY_NO_INTERACTION=1 \
    POETRY_CACHE_DIR=/tmp/poetry_cache

# Instalar dependências do sistema necessárias para build
RUN apt-get update && apt-get install -y --no-install-recommends \
    curl \
    build-essential \
    && rm -rf /var/lib/apt/lists/*

# Instalar Poetry
RUN curl -sSL https://install.python-poetry.org | python3 - \
    && ln -s ${POETRY_HOME}/bin/poetry /usr/local/bin/poetry

# Copiar arquivos de dependências primeiro (cache layer)
COPY pyproject.toml poetry.lock ./

# Instalar dependências (sem dev, sem root)
RUN poetry install --only=main --no-root && rm -rf $POETRY_CACHE_DIR

# ============================================================
# Stage 2: Production — imagem mínima, sem ferramentas de build
# ============================================================
FROM python:3.12-slim AS production

WORKDIR /app

# Labels OCI
LABEL org.opencontainers.image.title="CBF Manager Backend" \
      org.opencontainers.image.description="FastAPI backend para gestão de clubes e atletas" \
      org.opencontainers.image.version="2.0.0" \
      org.opencontainers.image.authors="Romilson Luis"

# Criar usuário não-root para segurança
RUN groupadd --gid 1001 appgroup \
    && useradd --uid 1001 --gid appgroup --shell /bin/bash --create-home appuser

# Copiar virtualenv com dependências do builder
COPY --from=builder /app/.venv /app/.venv

# Copiar código da aplicação
COPY --chown=appuser:appgroup app/ ./app/
COPY --chown=appuser:appgroup alembic/ ./alembic/
COPY --chown=appuser:appgroup alembic.ini ./

# Criar diretório de uploads com permissão correta
RUN mkdir -p uploaded_images && chown appuser:appgroup uploaded_images

# Ativar virtualenv no PATH
ENV PATH="/app/.venv/bin:$PATH" \
    PYTHONPATH="/app" \
    PYTHONUNBUFFERED=1 \
    PYTHONDONTWRITEBYTECODE=1

# Trocar para usuário não-root
USER appuser

# Expor porta
EXPOSE 8000

# Health check
HEALTHCHECK --interval=30s --timeout=10s --start-period=40s --retries=3 \
    CMD python -c "import urllib.request; urllib.request.urlopen('http://localhost:8000/health')" || exit 1

# Entrypoint: rodar migrations e iniciar servidor
CMD ["sh", "-c", "alembic upgrade head && uvicorn app.app:app --host 0.0.0.0 --port 8000 --workers 2"]
