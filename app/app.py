"""
Ponto de entrada da aplicação FastAPI — CBF Manager API.
Utiliza lifespan para inicialização controlada de recursos.
"""
import os
from contextlib import asynccontextmanager
from fastapi import FastAPI
from fastapi.staticfiles import StaticFiles
from fastapi.middleware.cors import CORSMiddleware
from loguru import logger

from .config import settings
from .core.logging import setup_logging
from . import models
from .database import engine
from .core.setup import initialize_data

# Importação dos Routers Modulares
from .modules.clubs.router import router as clubs_router
from .modules.athletes.router import router as athletes_router
from .modules.training.router import router as training_router
from .modules.scraper.router import router as scraper_router
from .modules.appointments.router import router as appointments_router
from .modules.users.router import router as users_router
from .modules.payments.router import router as payments_router
from .modules.ml.router import router as ml_router


# =====================================================
# 🚀 Lifespan — Inicialização e Teardown controlados
# =====================================================
@asynccontextmanager
async def lifespan(app: FastAPI):
    """Executa setup na inicialização e teardown ao encerrar."""
    # Startup
    setup_logging()
    logger.info('🚀 CBF Manager API iniciando...', version=settings.ENV)

    models.Base.metadata.create_all(bind=engine)
    logger.info('📦 Banco de dados sincronizado')

    initialize_data()
    logger.info('✅ Dados iniciais carregados')

    # Garantir diretório de uploads
    os.makedirs('uploaded_images', exist_ok=True)

    logger.info('✅ CBF Manager API pronta para receber requisições')
    yield

    # Teardown (executado ao desligar)
    logger.info('🛑 CBF Manager API encerrando...')


# =====================================================
# 🏗️ Instanciação da Aplicação FastAPI
# =====================================================
app = FastAPI(
    title='CBF Manager API',
    description=(
        'API para gestão de clubes, atletas e agendamentos. '
        'Documentação completa em /docs.'
    ),
    version='2.0.0',
    lifespan=lifespan,
    docs_url='/docs' if not settings.is_production else None,
    redoc_url='/redoc' if not settings.is_production else None,
)


# =====================================================
# 🌐 Middleware CORS — dinâmico via settings
# =====================================================
app.add_middleware(
    CORSMiddleware,
    allow_origins=settings.cors_origins_list,
    allow_credentials=True,
    allow_methods=['*'],
    allow_headers=['*'],
    expose_headers=['*'],
    max_age=3600,
)


# =====================================================
# ❤️ Health Check
# =====================================================
@app.get('/health', tags=['System'])
async def health_check():
    """Verifica se a API está operacional."""
    return {
        'status': 'healthy',
        'version': '2.0.0',
        'env': settings.ENV,
    }


# =====================================================
# 🛣️ Registro de Rotas (Arquitetura Modular)
# =====================================================
app.include_router(clubs_router)
app.include_router(athletes_router)
app.include_router(training_router)
app.include_router(scraper_router)
app.include_router(appointments_router)
app.include_router(users_router)
app.include_router(payments_router)
app.include_router(ml_router)


# =====================================================
# 📁 Arquivos Estáticos (imagens enviadas)
# =====================================================
UPLOAD_DIRECTORY = 'uploaded_images'

app.mount(
    f'/{UPLOAD_DIRECTORY}',
    StaticFiles(directory=UPLOAD_DIRECTORY),
    name='static',
)
