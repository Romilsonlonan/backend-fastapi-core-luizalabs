from typing import List, Optional
from fastapi import UploadFile
from .interfaces import IClubRepository
from .domain import ClubDomain
from ..common.file_service import FileService
from ... import schemas
from ...core.exceptions import NotFoundException, InfrastructureException

class ClubService:
    """
    Camada de Services: Orquestra a lógica de negócio, 
    chamando o Domain e o Repository.
    """
    def __init__(self, repository: IClubRepository, file_service: FileService):
        self.repository = repository
        self.file_service = file_service
        self.domain = ClubDomain()

    async def create_club(
        self, 
        club_schema: schemas.ClubCreate, 
        shield_file: Optional[UploadFile] = None, 
        banner_file: Optional[UploadFile] = None,
        shield_image_url: Optional[str] = None,
    ):
        club_data = club_schema.model_dump()
        self.domain.validate_club_data(club_data)

        if shield_file:
            shield_url = await self.file_service.save_image(shield_file, "shield")
        else:
            shield_url = shield_image_url.strip() if shield_image_url else None
        banner_url = await self.file_service.save_image(banner_file, "banner") if banner_file else None

        club_data["initials"] = self.domain.format_initials(club_schema.initials)
        club_data["shield_image_url"] = shield_url
        club_data["banner_image_url"] = banner_url

        return self.repository.create(club_data)

    def get_clubs(self, skip: int = 0, limit: int = 100):
        return self.repository.get_all(skip, limit)

    def get_club_by_id(self, club_id: int, with_players: bool = False):
        if with_players:
            club = self.repository.get_with_players(club_id)
        else:
            club = self.repository.get_by_id(club_id)
        
        if not club:
            raise NotFoundException("Clube não encontrado")
        return club

    async def update_club(
        self, 
        club_id: int, 
        club_update: schemas.ClubCreate, 
        shield_file: Optional[UploadFile] = None, 
        banner_file: Optional[UploadFile] = None
    ):
        db_club = self.get_club_by_id(club_id)
        
        update_data = club_update.model_dump(exclude_unset=True)
        
        if "initials" in update_data:
            update_data["initials"] = self.domain.format_initials(update_data["initials"])

        if shield_file:
            update_data["shield_image_url"] = await self.file_service.save_image(shield_file, "shield")
        
        if banner_file:
            update_data["banner_image_url"] = await self.file_service.save_image(banner_file, "banner")

        return self.repository.update(db_club, update_data)

    def delete_club(self, club_id: int):
        db_club = self.get_club_by_id(club_id)
        # Opcional: deletar arquivos físicos ao deletar o clube
        if db_club.shield_image_url:
            self.file_service.delete_file(db_club.shield_image_url)
        if db_club.banner_image_url:
            self.file_service.delete_file(db_club.banner_image_url)

        return self.repository.delete(db_club)

    def get_total_count(self) -> int:
        return self.repository.count()

    def enrich_espn_catalog_with_registration(self, catalog_teams: List[dict]) -> List[dict]:
        """Marca cada clube do catálogo ESPN indicando se já está cadastrado no banco."""
        existing_clubs = self.repository.get_all(skip=0, limit=500)
        by_name = {c.name.strip().lower(): c for c in existing_clubs if c.name}
        by_espn_url = {c.espn_url.strip().lower(): c for c in existing_clubs if c.espn_url}

        enriched: List[dict] = []
        for team in catalog_teams:
            name_key = (team.get("name") or "").strip().lower()
            url_key = (team.get("espn_url") or "").strip().lower()
            existing = by_name.get(name_key) or (by_espn_url.get(url_key) if url_key else None)

            enriched.append({
                **team,
                "is_registered": existing is not None,
                "club_id": existing.id if existing else None,
            })
        return enriched

    def sync_clubs_from_espn_catalog(
        self,
        catalog_teams: List[dict],
        selected_espn_ids: Optional[List[str]] = None,
    ) -> dict:
        """Sincroniza (upsert) clubes do catálogo ESPN para o banco sem duplicar."""
        selected_set = (
            {str(eid).strip() for eid in selected_espn_ids if str(eid).strip()}
            if selected_espn_ids
            else None
        )

        target_teams = [
            team
            for team in catalog_teams
            if selected_set is None or str(team.get("espn_id", "")).strip() in selected_set
        ]

        created_count = 0
        updated_count = 0
        skipped_count = 0
        synced_clubs = []

        for team in target_teams:
            name = (team.get("name") or "").strip()
            if not name:
                continue

            existing = self.repository.get_by_name(name)
            if existing:
                update_fields = {}
                if team.get("espn_url") and existing.espn_url != team["espn_url"]:
                    update_fields["espn_url"] = team["espn_url"]
                if team.get("shield_image_url") and not existing.shield_image_url:
                    update_fields["shield_image_url"] = team["shield_image_url"]
                if team.get("city") and (not existing.city or existing.city == "Brasil"):
                    update_fields["city"] = team["city"]

                if update_fields:
                    existing = self.repository.update(existing, update_fields)
                    updated_count += 1
                else:
                    skipped_count += 1
                synced_clubs.append(existing)
            else:
                club_data = {
                    "name": name,
                    "initials": self.domain.format_initials(team.get("initials") or name[:3]),
                    "city": team.get("city") or "Brasil",
                    "br_titles": 0,
                    "training_center": None,
                    "espn_url": team.get("espn_url"),
                    "shield_image_url": team.get("shield_image_url"),
                    "banner_image_url": None,
                }
                self.domain.validate_club_data(club_data)
                created = self.repository.create(club_data)
                created_count += 1
                synced_clubs.append(created)

        return {
            "created_count": created_count,
            "updated_count": updated_count,
            "skipped_count": skipped_count,
            "total_processed": len(synced_clubs),
        }
