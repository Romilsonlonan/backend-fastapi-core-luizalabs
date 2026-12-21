"""
Testes do histórico de URLs da ESPN (2025, 2026 e 2027) e dos resultados do
Vasco da Gama no Brasileirão Série A via ScraperService.

Execução:
  - Todos os testes (unitários + integração ao vivo na ESPN):
      pytest tests/test_espn_seasons.py -v -s
  - Apenas testes unitários (sem rede, para CI offline):
      pytest tests/test_espn_seasons.py -v -m "not live_espn"
"""
import asyncio
import os
import pytest

# Garante variáveis mínimas para carregar Settings durante testes isolados
os.environ.setdefault("SECRET_KEY", "test-secret-key-for-pytest-only")
os.environ.setdefault("ADMIN_EMAIL", "admin@test.local")
os.environ.setdefault("ADMIN_PASSWORD", "test-password")

from app.core.exceptions import DomainException
from app.modules.scraper.seasons import (
    BRASILEIRAO_URL_HISTORY,
    DEFAULT_SEASON,
    SUPPORTED_SEASONS,
    get_season_entry,
    list_season_history,
)
from app.modules.scraper.service import ScraperService


def _find_vasco(classificacao: list[dict]) -> dict | None:
    for item in classificacao:
        if "vasco" in item.get("clube_nome", "").lower():
            return item
    return None


# ============================================================
# Testes unitários (offline)
# ============================================================
class TestEspnUrlHistory:
    def test_default_season_is_2026(self):
        assert DEFAULT_SEASON == 2026

    def test_supported_seasons_include_2025_2026_2027(self):
        assert SUPPORTED_SEASONS == (2025, 2026, 2027)
        for year in (2025, 2026, 2027):
            assert year in BRASILEIRAO_URL_HISTORY

    def test_season_entries_have_valid_urls_and_statuses(self):
        history = {item["season"]: item for item in list_season_history()}

        assert history[2025]["status"] == "completed"
        assert history[2025]["api_url"].endswith("season=2025")
        assert history[2025]["web_url"].endswith("temporada/2025")

        assert history[2026]["status"] == "current"
        assert history[2026]["api_url"].endswith("season=2026")
        assert history[2026]["web_url"].endswith("temporada/2026")

        assert history[2027]["status"] == "upcoming"
        assert history[2027]["api_url"].endswith("season=2027")
        assert history[2027]["web_url"].endswith("temporada/2027")

    def test_unsupported_season_raises_value_error(self):
        with pytest.raises(ValueError, match="não suportada"):
            get_season_entry(2020)

    def test_service_rejects_unsupported_season(self):
        service = ScraperService(athlete_repository=None)
        with pytest.raises(DomainException, match="não suportada"):
            asyncio.run(service.scrape_brasileirao_leaderboard(db=None, season=2020))

    def test_parse_standings_from_api_extracts_vasco_zeros_for_2027(self):
        service = ScraperService(athlete_repository=None)
        mock_payload_2027 = {
            "children": [
                {
                    "standings": {
                        "season": 2027,
                        "entries": [
                            {
                                "team": {"displayName": "Vasco da Gama"},
                                "stats": [
                                    {"name": "rank", "value": 18.0},
                                    {"name": "points", "value": 0.0},
                                    {"name": "gamesPlayed", "value": 0.0},
                                    {"name": "wins", "value": 0.0},
                                    {"name": "ties", "value": 0.0},
                                    {"name": "losses", "value": 0.0},
                                    {"name": "pointsFor", "value": 0.0},
                                    {"name": "pointsAgainst", "value": 0.0},
                                    {"name": "pointDifferential", "value": 0.0},
                                ],
                            }
                        ],
                    }
                }
            ]
        }

        classificacao = service._parse_standings_from_api(mock_payload_2027, db=None)
        vasco = _find_vasco(classificacao)
        assert vasco is not None
        assert vasco["jogos"] == 0
        assert vasco["pontos"] == 0
        assert vasco["vitorias"] == 0
        assert vasco["empates"] == 0
        assert vasco["derrotas"] == 0
        assert vasco["gols_pro"] == 0
        assert vasco["gols_contra"] == 0
        assert vasco["saldo_gols"] == 0


# ============================================================
# Testes de integração ao vivo na ESPN (2025, 2026 e 2027)
# ============================================================
@pytest.mark.live_espn
class TestLiveEspnVascoDaGama:
    def test_vasco_2025_live_espn(self):
        service = ScraperService(athlete_repository=None)
        result = asyncio.run(service.scrape_brasileirao_leaderboard(db=None, season=2025))

        assert result["season"] == 2025
        assert result["status"] == "completed"
        assert len(result["classificacao"]) == 20

        vasco = _find_vasco(result["classificacao"])
        assert vasco is not None, "Vasco da Gama não encontrado na tabela de 2025"
        assert vasco["jogos"] == 38
        assert vasco["pontos"] > 0
        print(f"\n[2025] Vasco da Gama: {vasco}")

    def test_vasco_2026_live_espn(self):
        service = ScraperService(athlete_repository=None)
        result = asyncio.run(service.scrape_brasileirao_leaderboard(db=None, season=2026))

        assert result["season"] == 2026
        assert result["status"] == "current"
        assert len(result["classificacao"]) == 20

        vasco = _find_vasco(result["classificacao"])
        assert vasco is not None, "Vasco da Gama não encontrado na tabela de 2026"
        assert vasco["jogos"] > 0
        assert vasco["pontos"] > 0
        print(f"\n[2026] Vasco da Gama: {vasco}")

    def test_vasco_2027_live_espn_returns_zero(self):
        service = ScraperService(athlete_repository=None)
        result = asyncio.run(service.scrape_brasileirao_leaderboard(db=None, season=2027))

        assert result["season"] == 2027
        assert result["status"] == "upcoming"

        vasco = _find_vasco(result["classificacao"])
        assert vasco is not None, "Vasco da Gama não encontrado na tabela de 2027"
        assert vasco["jogos"] == 0
        assert vasco["pontos"] == 0
        assert vasco["vitorias"] == 0
        assert vasco["empates"] == 0
        assert vasco["derrotas"] == 0
        assert vasco["gols_pro"] == 0
        assert vasco["gols_contra"] == 0
        assert vasco["saldo_gols"] == 0
        print(f"\n[2027] Vasco da Gama (zerado): {vasco}")


# ============================================================
# Testes do Catálogo ESPN e Sincronização de Clubes
# ============================================================
class _InMemoryClubRepo:
    """Repositório em memória para testar enriquecimento e sync sem banco externo."""

    def __init__(self):
        self._clubs = []
        self._next_id = 1

    def create(self, club_data: dict):
        from types import SimpleNamespace

        club = SimpleNamespace(id=self._next_id, **club_data)
        self._next_id += 1
        self._clubs.append(club)
        return club

    def get_all(self, skip: int = 0, limit: int = 100):
        return self._clubs[skip : skip + limit]

    def get_by_id(self, club_id: int):
        return next((c for c in self._clubs if c.id == club_id), None)

    def get_by_name(self, name: str):
        target = name.strip().lower()
        return next((c for c in self._clubs if c.name.strip().lower() == target), None)

    def get_with_players(self, club_id: int):
        return self.get_by_id(club_id)

    def update(self, db_club, update_data: dict):
        for k, v in update_data.items():
            setattr(db_club, k, v)
        return db_club

    def delete(self, db_club):
        self._clubs = [c for c in self._clubs if c.id != db_club.id]
        return True

    def count(self):
        return len(self._clubs)


class TestEspnClubsCatalogAndSync:
    def test_parse_catalog_and_sync_without_duplicates(self):
        from app.modules.clubs.service import ClubService

        scraper = ScraperService(athlete_repository=None)
        mock_payload = {
            "children": [
                {
                    "standings": {
                        "entries": [
                            {
                                "team": {
                                    "id": "3454",
                                    "displayName": "Vasco da Gama",
                                    "shortDisplayName": "Vasco",
                                    "abbreviation": "VAS",
                                    "logos": [{"href": "https://a.espncdn.com/i/teamlogos/soccer/500/3454.png"}],
                                }
                            },
                            {
                                "team": {
                                    "id": "819",
                                    "displayName": "Flamengo",
                                    "shortDisplayName": "Flamengo",
                                    "abbreviation": "FLA",
                                    "logos": [{"href": "https://a.espncdn.com/i/teamlogos/soccer/500/819.png"}],
                                }
                            },
                        ]
                    }
                }
            ]
        }

        teams = scraper._parse_clubs_catalog_from_api(mock_payload)
        assert len(teams) == 2
        vasco = next(t for t in teams if t["espn_id"] == "3454")
        assert vasco["name"] == "Vasco da Gama"
        assert vasco["initials"] == "VAS"
        assert vasco["city"] == "Rio de Janeiro"
        assert vasco["espn_url"].endswith("/id/3454")

        repo = _InMemoryClubRepo()
        club_service = ClubService(repository=repo, file_service=None)

        # Antes do sync, nenhum time está cadastrado
        enriched_before = club_service.enrich_espn_catalog_with_registration(teams)
        assert all(not t["is_registered"] for t in enriched_before)

        # Importa apenas Vasco
        first_sync = club_service.sync_clubs_from_espn_catalog(teams, selected_espn_ids=["3454"])
        assert first_sync["created_count"] == 1
        assert repo.count() == 1

        # Enriquecimento agora marca Vasco como cadastrado e Flamengo como disponível
        enriched_mid = club_service.enrich_espn_catalog_with_registration(teams)
        status_by_id = {t["espn_id"]: t["is_registered"] for t in enriched_mid}
        assert status_by_id["3454"] is True
        assert status_by_id["819"] is False

        # Sincroniza todos: cria apenas Flamengo e pula Vasco sem duplicar
        second_sync = club_service.sync_clubs_from_espn_catalog(teams)
        assert second_sync["created_count"] == 1
        assert second_sync["skipped_count"] == 1
        assert repo.count() == 2

    @pytest.mark.live_espn
    def test_live_espn_clubs_catalog_2026_has_20_teams_including_vasco(self):
        scraper = ScraperService(athlete_repository=None)
        catalog = asyncio.run(scraper.fetch_espn_clubs_catalog(season=2026))

        assert catalog["season"] == 2026
        assert catalog["total_count"] == 20
        vasco = next((t for t in catalog["teams"] if "vasco" in t["name"].lower()), None)
        assert vasco is not None
        assert vasco["initials"] == "VAS"
        assert vasco["shield_image_url"] is not None
        assert vasco["espn_url"] is not None
        print(f"\n[Catalogo 2026] Vasco da Gama: {vasco}")
