from typing import List, Optional, Union
from fastapi import APIRouter, Depends, HTTPException, Query
from sqlalchemy.orm import Session
from ...config import settings
from ...dependencies import get_db
from ...core.container import DIContainer
from ... import schemas
from .seasons import list_season_history
from .service import ScraperService
from ..clubs.service import ClubService

# Mantendo o prefixo esperado pelo frontend
router = APIRouter(prefix="/api/scraper", tags=["Scraper"])

def get_scraper_service(db: Session = Depends(get_db)) -> ScraperService:
    return DIContainer.get_scraper_service(db)

def get_club_service(db: Session = Depends(get_db)) -> ClubService:
    return DIContainer.get_club_service(db)

@router.post("/scrape-athletes/{club_id}")
async def scrape_athletes_legacy_path(
    club_id: int,
    url: str,
    scraper_service: ScraperService = Depends(get_scraper_service),
):
    """
    Endpoint para compatibilidade com o caminho legado /scrape-athletes/{club_id}
    """
    return await scraper_service.scrape_club_players(url, club_id)

@router.post("/clubs/{club_id}/scrape_players")
async def scrape_players(
    club_id: int,
    scraper_service: ScraperService = Depends(get_scraper_service),
    club_service: ClubService = Depends(get_club_service),
):
    club = club_service.get_club_by_id(club_id)
    if not club.espn_url:
        raise HTTPException(status_code=400, detail="URL da ESPN não configurada para este clube.")

    try:
        return await scraper_service.scrape_club_players(club.espn_url, club_id)
    except Exception as e:
        if "conexão" in str(e).lower() or "dns" in str(e).lower():
            raise HTTPException(status_code=503, detail=str(e))
        raise HTTPException(status_code=500, detail=f"Erro no scraping: {str(e)}")

@router.get("/brasileirao-seasons")
async def get_brasileirao_seasons():
    """Retorna o histórico de URLs da ESPN e as temporadas suportadas (2025, 2026 e 2027)."""
    return {
        "default_season": settings.DEFAULT_SEASON,
        "seasons": list_season_history(),
    }


@router.post("/brasileirao-leaderboard")
async def scrape_brasileirao_leaderboard(
    season: Optional[int] = Query(
        default=None,
        description="Temporada do Brasileirão (2025, 2026 ou 2027). Padrão: temporada atual configurada.",
    ),
    db: Session = Depends(get_db),
    scraper_service: ScraperService = Depends(get_scraper_service),
):
    """Obtém a classificação do Brasileirão na ESPN para a temporada informada."""
    return await scraper_service.scrape_brasileirao_leaderboard(db, season=season)
