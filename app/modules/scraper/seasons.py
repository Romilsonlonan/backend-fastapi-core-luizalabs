"""
Histórico e registro centralizado das URLs da ESPN para o Brasileirão (Série A - bra.1).

Mantém compatibilidade com temporadas anteriores (2025), temporada atual (2026)
e preparação antecipada para a próxima temporada (2027).
"""
from dataclasses import dataclass
from typing import Dict, List


ESPN_LEAGUE_CODE = "bra.1"
ESPN_STANDINGS_API_TEMPLATE = (
    "https://site.web.api.espn.com/apis/v2/sports/soccer/{league}/standings?season={season}"
)
ESPN_STANDINGS_WEB_TEMPLATE = (
    "https://www.espn.com.br/futebol/classificacao/_/liga/{league}/temporada/{season}"
)
ESPN_TEAM_ROSTER_URL_TEMPLATE = (
    "https://www.espn.com.br/futebol/time/elenco/_/id/{team_id}"
)
ESPN_TEAM_ROSTER_API_TEMPLATE = (
    "https://site.api.espn.com/apis/site/v2/sports/soccer/{league}/teams/{team_id}/roster?season={season}"
)


def extract_espn_team_id(espn_url: str) -> str | None:
    """Extrai o ID numérico do time a partir de uma URL da ESPN (web ou API)."""
    import re

    if not espn_url:
        return None
    match = re.search(r"/(?:id|teams)/(\d+)", espn_url)
    return match.group(1) if match else None

DEFAULT_SEASON = 2026
SUPPORTED_SEASONS = (2025, 2026, 2027)

# Mapa auxiliar de cidades para clubes recorrentes do Brasileirão Série A
BRAZILIAN_CLUB_CITIES: Dict[str, str] = {
    "athletico paranaense": "Curitiba",
    "athletico-pr": "Curitiba",
    "atletico goianiense": "Goiânia",
    "atletico mineiro": "Belo Horizonte",
    "atlético mineiro": "Belo Horizonte",
    "atlético-mg": "Belo Horizonte",
    "bahia": "Salvador",
    "botafogo": "Rio de Janeiro",
    "bragantino": "Bragança Paulista",
    "ceara": "Fortaleza",
    "ceará": "Fortaleza",
    "chapecoense": "Chapecó",
    "corinthians": "São Paulo",
    "coritiba": "Curitiba",
    "criciuma": "Criciúma",
    "criciúma": "Criciúma",
    "cruzeiro": "Belo Horizonte",
    "cuiaba": "Cuiabá",
    "cuiabá": "Cuiabá",
    "flamengo": "Rio de Janeiro",
    "fluminense": "Rio de Janeiro",
    "fortaleza": "Fortaleza",
    "gremio": "Porto Alegre",
    "grêmio": "Porto Alegre",
    "internacional": "Porto Alegre",
    "juventude": "Caxias do Sul",
    "mirassol": "Mirassol",
    "palmeiras": "São Paulo",
    "red bull bragantino": "Bragança Paulista",
    "remo": "Belém",
    "santos": "Santos",
    "sao paulo": "São Paulo",
    "são paulo": "São Paulo",
    "sport": "Recife",
    "sport recife": "Recife",
    "vasco da gama": "Rio de Janeiro",
    "vitoria": "Salvador",
    "vitória": "Salvador",
}


def resolve_club_city(club_name: str) -> str:
    """Retorna a cidade conhecida de um clube brasileiro ou 'Brasil' como fallback."""
    if not club_name:
        return "Brasil"
    normalized = club_name.strip().lower()
    if normalized in BRAZILIAN_CLUB_CITIES:
        return BRAZILIAN_CLUB_CITIES[normalized]
    for key, city in BRAZILIAN_CLUB_CITIES.items():
        if key in normalized:
            return city
    return "Brasil"


@dataclass(frozen=True)
class SeasonUrlEntry:
    season: int
    status: str  # "completed" | "current" | "upcoming"
    api_url: str
    web_url: str
    description: str

    def to_dict(self) -> dict:
        return {
            "season": self.season,
            "status": self.status,
            "api_url": self.api_url,
            "web_url": self.web_url,
            "description": self.description,
        }


def build_season_urls(season: int) -> tuple[str, str]:
    """Constrói (api_url, web_url) da ESPN para uma temporada do Brasileirão."""
    api_url = ESPN_STANDINGS_API_TEMPLATE.format(league=ESPN_LEAGUE_CODE, season=season)
    web_url = ESPN_STANDINGS_WEB_TEMPLATE.format(league=ESPN_LEAGUE_CODE, season=season)
    return api_url, web_url


BRASILEIRAO_URL_HISTORY: Dict[int, SeasonUrlEntry] = {
    2025: SeasonUrlEntry(
        season=2025,
        status="completed",
        api_url=ESPN_STANDINGS_API_TEMPLATE.format(league=ESPN_LEAGUE_CODE, season=2025),
        web_url=ESPN_STANDINGS_WEB_TEMPLATE.format(league=ESPN_LEAGUE_CODE, season=2025),
        description="Brasileirão Série A 2025 (temporada encerrada)",
    ),
    2026: SeasonUrlEntry(
        season=2026,
        status="current",
        api_url=ESPN_STANDINGS_API_TEMPLATE.format(league=ESPN_LEAGUE_CODE, season=2026),
        web_url=ESPN_STANDINGS_WEB_TEMPLATE.format(league=ESPN_LEAGUE_CODE, season=2026),
        description="Brasileirão Série A 2026 (temporada atual)",
    ),
    2027: SeasonUrlEntry(
        season=2027,
        status="upcoming",
        api_url=ESPN_STANDINGS_API_TEMPLATE.format(league=ESPN_LEAGUE_CODE, season=2027),
        web_url=ESPN_STANDINGS_WEB_TEMPLATE.format(league=ESPN_LEAGUE_CODE, season=2027),
        description="Brasileirão Série A 2027 (preparada para próxima temporada)",
    ),
}


def get_season_entry(season: int) -> SeasonUrlEntry:
    """Retorna o registro da temporada solicitada ou lança ValueError se não suportada."""
    if season not in BRASILEIRAO_URL_HISTORY:
        valid = ", ".join(str(y) for y in sorted(BRASILEIRAO_URL_HISTORY.keys()))
        raise ValueError(f"Temporada {season} não suportada. Temporadas disponíveis: {valid}.")
    return BRASILEIRAO_URL_HISTORY[season]


def list_season_history() -> List[dict]:
    """Retorna o histórico completo de URLs ordenado por temporada."""
    return [BRASILEIRAO_URL_HISTORY[year].to_dict() for year in sorted(BRASILEIRAO_URL_HISTORY.keys())]
