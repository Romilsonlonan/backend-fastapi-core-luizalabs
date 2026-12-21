from ..config import settings
from ..security import get_password_hash
from ..dependencies import get_db
from ..core.container import DIContainer
from ..modules.appointments.repository import AppointmentRepository


def initialize_data():
    """
    Inicializa dados básicos do sistema (Admin e Seeds).
    """
    db_gen = get_db()
    db = next(db_gen)
    try:
        user_service = DIContainer.get_user_service(db)
        user_service.repository.get_or_create_admin(
            email=settings.ADMIN_EMAIL,
            name=settings.ADMIN_NAME,
            hashed_password=get_password_hash(settings.ADMIN_PASSWORD),
        )

        AppointmentRepository(db).seed_initial_data()
    finally:
        db.close()
