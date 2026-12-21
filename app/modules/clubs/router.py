from datetime import date
from typing import List, Optional
from fastapi import APIRouter, Body, Depends, File, Form, HTTPException, Query, UploadFile, status
from pydantic import BaseModel
from sqlalchemy.orm import Session

from ...database import SessionLocal
from ... import schemas
from .service import ClubService
from ...dependencies import get_current_active_user, get_db
from ...core.container import DIContainer

router = APIRouter(prefix="/clubs", tags=["Clubs"])

def get_club_service(db: Session = Depends(get_db)) -> ClubService:
    return DIContainer.get_club_service(db)

def get_scraper_service(db: Session = Depends(get_db)):
    return DIContainer.get_scraper_service(db)

def get_training_service(db: Session = Depends(get_db)):
    return DIContainer.get_training_service(db)

class SyncEspnClubsRequest(BaseModel):
    espn_ids: Optional[List[str]] = None


@router.post("/", response_model=schemas.ClubResponse)
async def create_club(
    name: str = Form(...),
    initials: str = Form(...),
    city: str = Form(...),
    foundation_date: Optional[str] = Form(None),
    br_titles: Optional[int] = Form(0),
    training_center: Optional[str] = Form(None),
    espn_url: Optional[str] = Form(None),
    shield_image_url: Optional[str] = Form(None),
    shield_image: Optional[UploadFile] = File(None),
    banner_image: Optional[UploadFile] = File(None),
    service: ClubService = Depends(get_club_service),
):
    club_data = schemas.ClubCreate(
        name=name,
        initials=initials,
        city=city,
        foundation_date=date.fromisoformat(foundation_date) if foundation_date else None,
        br_titles=br_titles,
        training_center=training_center,
        espn_url=espn_url,
    )
    return await service.create_club(
        club_data,
        shield_image,
        banner_image,
        shield_image_url=shield_image_url,
    )

@router.get("/", response_model=List[schemas.ClubResponse])
def read_clubs(
    skip: int = 0, 
    limit: int = 100, 
    service: ClubService = Depends(get_club_service)
):
    return service.get_clubs(skip=skip, limit=limit)

@router.get("/espn-catalog")
async def get_espn_clubs_catalog(
    season: Optional[int] = Query(
        default=None,
        description="Temporada do Brasileirão (2025, 2026 ou 2027). Padrão: temporada atual.",
    ),
    service: ClubService = Depends(get_club_service),
    scraper_service=Depends(get_scraper_service),
):
    """Lista todos os clubes do Brasileirão na ESPN indicando quais já estão cadastrados no banco."""
    catalog = await scraper_service.fetch_espn_clubs_catalog(season=season)
    enriched_teams = service.enrich_espn_catalog_with_registration(catalog["teams"])
    registered_count = sum(1 for t in enriched_teams if t["is_registered"])
    return {
        "season": catalog["season"],
        "status": catalog["status"],
        "url": catalog["url"],
        "web_url": catalog["web_url"],
        "total_count": len(enriched_teams),
        "registered_count": registered_count,
        "teams": enriched_teams,
    }

@router.post("/sync-espn")
async def sync_clubs_from_espn(
    season: Optional[int] = Query(
        default=None,
        description="Temporada do Brasileirão (2025, 2026 ou 2027). Padrão: temporada atual.",
    ),
    payload: Optional[SyncEspnClubsRequest] = Body(default=None),
    service: ClubService = Depends(get_club_service),
    scraper_service=Depends(get_scraper_service),
):
    """Sincroniza automaticamente os clubes do Brasileirão da ESPN (todos ou selecionados) sem duplicar."""
    catalog = await scraper_service.fetch_espn_clubs_catalog(season=season)
    selected_ids = payload.espn_ids if payload else None
    result = service.sync_clubs_from_espn_catalog(
        catalog["teams"],
        selected_espn_ids=selected_ids,
    )
    return {
        "message": f"Sincronização de clubes da temporada {catalog['season']} concluída.",
        "season": catalog["season"],
        **result,
    }

@router.get("/{club_id}", response_model=schemas.ClubResponse)
def read_club(
    club_id: int, 
    service: ClubService = Depends(get_club_service)
):
    return service.get_club_by_id(club_id, with_players=True)

@router.patch("/{club_id}", response_model=schemas.ClubResponse)
async def update_club(
    club_id: int,
    name: Optional[str] = Form(None),
    initials: Optional[str] = Form(None),
    city: Optional[str] = Form(None),
    foundation_date: Optional[str] = Form(None),
    br_titles: Optional[int] = Form(None),
    training_center: Optional[str] = Form(None),
    espn_url: Optional[str] = Form(None),
    shield_image: Optional[UploadFile] = File(None),
    banner_image: Optional[UploadFile] = File(None),
    service: ClubService = Depends(get_club_service),
    current_user: schemas.User = Depends(get_current_active_user),
):
    club_update_data = {
        "name": name,
        "initials": initials,
        "city": city,
        "br_titles": br_titles,
        "training_center": training_center,
        "espn_url": espn_url,
    }

    if foundation_date:
        club_update_data["foundation_date"] = date.fromisoformat(foundation_date)

    club_update_data = {k: v for k, v in club_update_data.items() if v is not None}
    club_update_schema = schemas.ClubCreate(**club_update_data)

    return await service.update_club(club_id, club_update_schema, shield_image, banner_image)

@router.delete("/{club_id}", status_code=status.HTTP_204_NO_CONTENT)
def delete_club(
    club_id: int,
    service: ClubService = Depends(get_club_service),
    current_user: schemas.User = Depends(get_current_active_user),
):
    service.delete_club(club_id)

@router.get("/statistics/total_count/", response_model=schemas.TotalCountResponse)
def get_total_clubs_count(
    service: ClubService = Depends(get_club_service),
    current_user: schemas.User = Depends(get_current_active_user),
):
    return {"total_count": service.get_total_count()}

@router.post("/{club_id}/scrape_players")
async def scrape_club_players_frontend_path(
    club_id: int,
    scraper_service = Depends(get_scraper_service),
    club_service: ClubService = Depends(get_club_service),
):
    """
    Endpoint esperado pelo frontend em /clubs/{club_id}/scrape_players
    """
    club = club_service.get_club_by_id(club_id)
    if not club.espn_url:
        raise HTTPException(status_code=400, detail="URL da ESPN não configurada.")
    
    # Chama o serviço de scraping
    return await scraper_service.scrape_club_players(club.espn_url, club_id)

@router.post("/{club_id}/training_routines")
async def add_training_routine_frontend_path(
    club_id: int,
    routine_data: schemas.TrainingRoutineCreate,
    training_service = Depends(get_training_service),
):
    """
    Endpoint esperado pelo frontend em /clubs/{club_id}/training_routines
    """
    routine_data.club_id = club_id
    return training_service.create_routine(routine_data)
