"""
Configurações da aplicação via variáveis de ambiente.
Utiliza pydantic-settings para validação automática.
"""
from typing import List
from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    # =========================================================
    # 🗄️ Banco de Dados
    # =========================================================
    # SQLite para dev local: sqlite:///./sql_app.db
    # PostgreSQL para produção: postgresql://user:pass@host/db
    DATABASE_URL: str = 'sqlite:///./sql_app.db'

    # =========================================================
    # 🔐 Autenticação JWT
    # =========================================================
    SECRET_KEY: str
    ALGORITHM: str = 'HS256'
    ACCESS_TOKEN_EXPIRE_MINUTES: int = 1440  # 24h

    # =========================================================
    # 👤 Admin Inicial
    # =========================================================
    ADMIN_EMAIL: str
    ADMIN_PASSWORD: str
    ADMIN_NAME: str = 'Admin'

    # =========================================================
    # 🌍 CORS
    # =========================================================
    CORS_ORIGINS: str = (
        'http://localhost,http://localhost:3000,'
        'http://localhost:9002,http://127.0.0.1:3000'
    )

    # =========================================================
    # 🔗 URLs do sistema
    # =========================================================
    FRONTEND_BASE_URL: str = 'http://localhost:3000'

    # =========================================================
    # 🔑 Reset de Senha
    # =========================================================
    PASSWORD_RESET_TOKEN_EXPIRE_MINUTES: int = 15

    # =========================================================
    # ✉️ SMTP (Email)
    # =========================================================
    SMTP_HOST: str = ''
    SMTP_PORT: int = 465
    SMTP_USERNAME: str = ''
    SMTP_PASSWORD: str = ''
    SMTP_FROM: str = ''
    SMTP_USE_SSL: bool = True

    # =========================================================
    # 💳 Stripe (Pagamentos)
    # =========================================================
    STRIPE_SECRET_KEY: str = ''
    STRIPE_WEBHOOK_SECRET: str = ''

    # =========================================================
    # 📋 Ambiente
    # =========================================================
    ENV: str = 'development'
    LOG_LEVEL: str = 'INFO'
    DEFAULT_SEASON: int = 2026

    # =========================================================
    # 🖼️ TheSportsDB (Fotos de Atletas)
    # =========================================================
    # Chave pública gratuita padrão: '123' (limite 30 req/min).
    # Com chave privada (Premium), libera elenco completo em 1 chamada por clube.
    THESPORTSDB_API_KEY: str = '123'
    THESPORTSDB_BASE_URL: str = 'https://www.thesportsdb.com/api/v1/json'
    THESPORTSDB_REQUEST_DELAY_SECONDS: float = 0.25

    # =========================================================
    # ⚙️ Propriedades computadas
    # =========================================================
    @property
    def cors_origins_list(self) -> List[str]:
        """Retorna CORS_ORIGINS como lista de strings."""
        return [o.strip() for o in self.CORS_ORIGINS.split(',') if o.strip()]

    @property
    def is_sqlite(self) -> bool:
        """Verifica se o banco é SQLite."""
        return self.DATABASE_URL.startswith('sqlite')

    @property
    def is_production(self) -> bool:
        return self.ENV.lower() == 'production'

    model_config = SettingsConfigDict(
        env_file='.env',
        env_file_encoding='utf-8',
        case_sensitive=True,
        extra='ignore',  # Ignora variáveis extras no .env
    )


settings = Settings()
