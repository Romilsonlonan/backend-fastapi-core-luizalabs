"""
Módulo de logging centralizado com Loguru.
Em produção: JSON estruturado. Em dev: colorido e legível.
"""
import sys
import os
from loguru import logger


def setup_logging() -> None:
    """Configura o logger global da aplicação."""
    # Remove o handler padrão
    logger.remove()

    log_level = os.getenv('LOG_LEVEL', 'INFO').upper()
    is_production = os.getenv('ENV', 'development').lower() == 'production'

    if is_production:
        # Produção: JSON estruturado para ingestão por Loki, ELK, etc.
        logger.add(
            sys.stdout,
            level=log_level,
            format=(
                '{{"time": "{time:YYYY-MM-DDTHH:mm:ss.SSSZ}", '
                '"level": "{level}", '
                '"name": "{name}", '
                '"message": "{message}", '
                '"file": "{file.name}", '
                '"line": {line}}}'
            ),
            serialize=False,
            backtrace=False,
            diagnose=False,
        )
    else:
        # Desenvolvimento: formato colorido e legível
        logger.add(
            sys.stdout,
            level=log_level,
            format=(
                '<green>{time:YYYY-MM-DD HH:mm:ss}</green> | '
                '<level>{level: <8}</level> | '
                '<cyan>{name}</cyan>:<cyan>{function}</cyan>:<cyan>{line}</cyan> - '
                '<level>{message}</level>'
            ),
            colorize=True,
            backtrace=True,
            diagnose=True,
        )

    # Arquivo de log rotativo (apenas em produção)
    if is_production:
        logger.add(
            'logs/app.log',
            level=log_level,
            rotation='50 MB',
            retention='30 days',
            compression='gz',
            serialize=True,
        )

    logger.info(
        'Logging configurado',
        extra={'level': log_level, 'env': os.getenv('ENV', 'development')},
    )
