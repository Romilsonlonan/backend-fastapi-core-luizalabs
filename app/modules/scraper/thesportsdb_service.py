"""
Serviço de enriquecimento de fotos de atletas via API pública TheSportsDB.

- Modo gratuito (THESPORTSDB_API_KEY="123"):
  1) Tenta buscar até 10 atletas do clube em 1 chamada (`lookup_all_players.php`).
  2) Para os atletas restantes sem foto, consulta individualmente (`searchplayers.php`)
     com throttle configurável e validação rigorosa de clube/nome para evitar homônimos.
- Modo premium (chave privada no .env):
  1) `lookup_all_players.php` retorna o elenco completo do clube em 1 única chamada.
  2) Apenas atletas ainda sem foto caem no fallback individual.
"""

from __future__ import annotations

import asyncio
import re
import unicodedata
from typing import Any, Dict, List, Optional, Sequence
from urllib.parse import quote

import httpx
from loguru import logger
from sqlalchemy.orm import Session

from ... import models
from ...config import settings

# Mapeamento de aliases comuns de clubes brasileiros entre ESPN e TheSportsDB
BRAZILIAN_CLUB_ALIASES: Dict[str, tuple[str, ...]] = {
    'athletico paranaense': ('athletico paranaense', 'athletico pr', 'atletico paranaense', 'athletico-pr'),
    'atletico mineiro': ('atletico mineiro', 'atletico mg', 'atletico-mg', 'clube atletico mineiro'),
    'atletico-mg': ('atletico mineiro', 'atletico mg', 'atletico-mg'),
    'botafogo': ('botafogo', 'botafogo rj', 'botafogo fr'),
    'red bull bragantino': ('red bull bragantino', 'bragantino', 'rb bragantino'),
    'bragantino': ('red bull bragantino', 'bragantino', 'rb bragantino'),
    'vasco da gama': ('vasco da gama', 'vasco', 'cr vasco da gama'),
    'flamengo': ('flamengo', 'cr flamengo', 'flamengo rj'),
    'fluminense': ('fluminense', 'fluminense fc', 'fluminense rj'),
    'palmeiras': ('palmeiras', 'se palmeiras'),
    'sao paulo': ('sao paulo', 'sao paulo fc'),
    'corinthians': ('corinthians', 'sc corinthians paulista', 'corinthians sp'),
    'santos': ('santos', 'santos fc'),
    'gremio': ('gremio', 'gremio fbpa'),
    'internacional': ('internacional', 'sc internacional', 'inter'),
    'cruzeiro': ('cruzeiro', 'cruzeiro ec'),
    'bahia': ('bahia', 'ec bahia'),
    'fortaleza': ('fortaleza', 'fortaleza ec'),
    'vitoria': ('vitoria', 'ec vitoria', 'vitoria ba'),
    'juventude': ('juventude', 'ec juventude'),
    'ceara': ('ceara', 'ceara sc'),
    'sport': ('sport', 'sport recife', 'sport club do recife'),
    'mirassol': ('mirassol', 'mirassol fc'),
    'coritiba': ('coritiba', 'coritiba fc'),
    'chapecoense': ('chapecoense', 'associacao chapecoense de futebol'),
    'remo': ('remo', 'clube do remo'),
}

NATIONALITY_ALIASES: Dict[str, tuple[str, ...]] = {
    'brazil': ('brazil', 'brasil', 'bra', 'brazilian'),
    'argentina': ('argentina', 'arg', 'argentinian', 'argentine'),
    'uruguay': ('uruguay', 'uruguai', 'uru', 'uruguayan'),
    'colombia': ('colombia', 'col', 'colombian'),
    'paraguay': ('paraguay', 'paraguai', 'par', 'paraguayan'),
    'chile': ('chile', 'chi', 'chilean'),
    'ecuador': ('ecuador', 'equador', 'ecu', 'ecuadorian'),
    'peru': ('peru', 'per', 'peruvian'),
    'venezuela': ('venezuela', 'ven', 'venezuelan'),
    'portugal': ('portugal', 'por', 'portuguese'),
    'spain': ('spain', 'espanha', 'esp', 'spanish'),
    'angola': ('angola', 'ang', 'angolan'),
}

FREE_PUBLIC_KEYS = {'1', '3', '123'}


def normalize_text(value: Optional[str]) -> str:
    """Remove acentos, pontuação redundante e normaliza espaços em minúsculas."""
    if not value:
        return ''
    decomposed = unicodedata.normalize('NFKD', value)
    ascii_only = ''.join(ch for ch in decomposed if not unicodedata.combining(ch))
    cleaned = re.sub(r'[^a-zA-Z0-9\s-]', ' ', ascii_only).lower()
    cleaned = cleaned.replace('-', ' ')
    return re.sub(r'\s+', ' ', cleaned).strip()


def _expand_club_variants(club_name: str) -> set[str]:
    norm = normalize_text(club_name)
    variants = {norm} if norm else set()
    for canonical, aliases in BRAZILIAN_CLUB_ALIASES.items():
        if norm == canonical or norm in aliases:
            variants.add(canonical)
            variants.update(aliases)
    return {v for v in variants if v}


def clubs_match(db_club_name: Optional[str], api_team_name: Optional[str]) -> bool:
    """Verifica se o clube do banco corresponde ao strTeam retornado pela TheSportsDB."""
    if not db_club_name or not api_team_name:
        return False
    db_variants = _expand_club_variants(db_club_name)
    api_norm = normalize_text(api_team_name)
    if not api_norm:
        return False

    if api_norm in db_variants:
        return True

    for variant in db_variants:
        if len(variant) >= 4 and (variant in api_norm or api_norm in variant):
            return True
    return False


def nationalities_match(db_nationality: Optional[str], api_nationality: Optional[str]) -> bool:
    """Compara nacionalidades aceitando abreviações e nomes em PT/EN."""
    if not db_nationality or not api_nationality:
        return False
    db_norm = normalize_text(db_nationality)
    api_norm = normalize_text(api_nationality)
    if db_norm == api_norm:
        return True

    for canonical, aliases in NATIONALITY_ALIASES.items():
        group = {canonical, *aliases}
        if db_norm in group and api_norm in group:
            return True
    return False


def names_match(db_player_name: str, api_player_name: str) -> tuple[bool, bool]:
    """
    Compara nomes de atletas.
    Retorna `(matched, is_exact)`.
    """
    db_norm = normalize_text(db_player_name)
    api_norm = normalize_text(api_player_name)
    if not db_norm or not api_norm:
        return False, False
    if db_norm == api_norm:
        return True, True

    db_tokens = [t for t in db_norm.split() if len(t) > 1]
    api_tokens = [t for t in api_norm.split() if len(t) > 1]
    if not db_tokens or not api_tokens:
        return False, False

    shorter, longer = (db_tokens, api_tokens) if len(db_tokens) <= len(api_tokens) else (api_tokens, db_tokens)
    longer_set = set(longer)
    if len(shorter) >= 2 and all(tok in longer_set for tok in shorter):
        return True, False

    return False, False


def extract_best_photo_url(player_payload: Dict[str, Any]) -> Optional[str]:
    """Prioriza recorte transparente (strCutout), depois thumbnail (strThumb) e render."""
    for field in ('strCutout', 'strThumb', 'strRender'):
        url = (player_payload.get(field) or '').strip()
        if url.startswith('http://') or url.startswith('https://'):
            return url
    return None


def select_best_player_photo(
    candidates: Sequence[Dict[str, Any]],
    player_name: str,
    club_name: str,
    nationality: Optional[str] = None,
) -> Optional[str]:
    """
    Seleciona a melhor URL de foto para um atleta evitando homônimos incorretos.

    Regras de segurança:
    - Apenas esporte Soccer.
    - Nomes de uma única palavra (ex.: "Pedro", "Rayan") EXIGEM correspondência de clube.
    - Nomes compostos (>= 2 palavras, ex.: "Léo Jardim", "Pablo Vegetti") aceitam
      correspondência exata mesmo após transferência recente, priorizando quem está no clube
      ou compartilha nacionalidade.
    """
    db_norm = normalize_text(player_name)
    is_single_word = len(db_norm.split()) <= 1

    best_score = -1
    best_url: Optional[str] = None

    for candidate in candidates:
        sport = normalize_text(candidate.get('strSport'))
        if sport and sport != 'soccer':
            continue

        photo_url = extract_best_photo_url(candidate)
        if not photo_url:
            continue

        api_name = candidate.get('strPlayer') or ''
        matched, is_exact = names_match(player_name, api_name)
        if not matched:
            continue

        api_team = candidate.get('strTeam') or ''
        team_ok = clubs_match(club_name, api_team)
        nat_ok = nationalities_match(nationality, candidate.get('strNationality'))
        is_retired = 'retired' in normalize_text(api_team)

        if is_single_word and not team_ok:
            # Nunca atribuir foto de homônimo de outro time para nomes curtos ("Pedro", "Rayan")
            continue

        if not is_exact and not team_ok:
            # Match parcial só é confiável se o clube bater
            continue

        if not team_ok and is_retired:
            continue

        score = 0
        if is_exact:
            score += 40
        if team_ok:
            score += 50
        if nat_ok:
            score += 20
        if candidate.get('strCutout'):
            score += 10

        # Se não bateu o clube, só aceita nome composto exato se nacionalidade bater
        # ou se o atleta não tem nacionalidade cadastrada no banco.
        if not team_ok and nationality and not nat_ok:
            continue

        if score > best_score:
            best_score = score
            best_url = photo_url

    return best_url


class TheSportsDBPhotoService:
    """Serviço assíncrono para enriquecer photo_url de atletas usando TheSportsDB."""

    def __init__(
        self,
        db: Session,
        api_key: Optional[str] = None,
        base_url: Optional[str] = None,
        request_delay: Optional[float] = None,
    ):
        self.db = db
        self.api_key = (api_key or settings.THESPORTSDB_API_KEY or '123').strip()
        self.base_url = (base_url or settings.THESPORTSDB_BASE_URL).rstrip('/')
        self.request_delay = (
            (2.1 if self.is_free_key else settings.THESPORTSDB_REQUEST_DELAY_SECONDS)
            if request_delay is None
            else request_delay
        )
        self.headers = {
            'User-Agent': 'Mozilla/5.0 (CBF-Manager/2.0)',
            'Accept': 'application/json',
        }

    @property
    def is_free_key(self) -> bool:
        return self.api_key in FREE_PUBLIC_KEYS

    def _endpoint(self, path: str) -> str:
        return f'{self.base_url}/{self.api_key}/{path.lstrip("/")}'

    async def _fetch_json(self, client: httpx.AsyncClient, path: str) -> tuple[Dict[str, Any], bool]:
        """Retorna `(payload, rate_limited)`."""
        url = self._endpoint(path)
        try:
            response = await client.get(url)
            if response.status_code == 429:
                logger.warning(f'TheSportsDB rate limit (429) em {path}; aguardando 2.5s...')
                await asyncio.sleep(2.5)
                response = await client.get(url)
            if response.status_code == 429:
                logger.warning(f'TheSportsDB HTTP 429 persistente em {path}')
                return {}, True
            if response.status_code != 200:
                logger.warning(f'TheSportsDB HTTP {response.status_code} em {path}')
                return {}, False
            return response.json() or {}, False
        except Exception as exc:
            logger.warning(f'Falha ao consultar TheSportsDB ({path}): {exc}')
            return {}, False

    async def _find_team_id(self, client: httpx.AsyncClient, club_name: str) -> Optional[str]:
        search_terms = [club_name]
        norm = normalize_text(club_name)
        for canonical, aliases in BRAZILIAN_CLUB_ALIASES.items():
            if norm == canonical or norm in aliases:
                if canonical not in [normalize_text(t) for t in search_terms]:
                    search_terms.append(canonical)
                break

        for term in search_terms:
            data, rate_limited = await self._fetch_json(client, f'searchteams.php?t={quote(term)}')
            if rate_limited:
                return None
            teams = data.get('teams') or []
            for team in teams:
                if normalize_text(team.get('strSport')) != 'soccer':
                    continue
                if clubs_match(club_name, team.get('strTeam')):
                    return str(team.get('idTeam'))
        return None

    async def enrich_club_photos(
        self,
        club: models.Club,
        season: Optional[int] = None,
        force: bool = False,
        max_lookups: Optional[int] = None,
    ) -> Dict[str, Any]:
        """
        Preenche photo_url dos goleiros e jogadores de linha de um clube.
        Agrupa atletas por nome normalizado para não consultar o mesmo jogador
        em múltiplas temporadas (2025/2026).
        """
        effective_max_lookups = max_lookups if max_lookups is not None else (20 if self.is_free_key else 60)
        gk_query = self.db.query(models.Goalkeeper).filter(models.Goalkeeper.club_id == club.id)
        fp_query = self.db.query(models.FieldPlayer).filter(models.FieldPlayer.club_id == club.id)
        if season is not None:
            gk_query = gk_query.filter(models.Goalkeeper.season == season)
            fp_query = fp_query.filter(models.FieldPlayer.season == season)

        all_rows: List[Any] = list(gk_query.all()) + list(fp_query.all())
        if not all_rows:
            return {
                'club_id': club.id,
                'club_name': club.name,
                'mode': 'free' if self.is_free_key else 'premium',
                'total_athletes_checked': 0,
                'already_had_photo': 0,
                'photos_found': 0,
                'not_found': 0,
                'rows_updated': 0,
                'rate_limited': False,
            }

        # Agrupa linhas pelo nome normalizado para evitar chamadas duplicadas entre temporadas
        grouped: Dict[str, List[Any]] = {}
        already_had_photo_names: set[str] = set()
        for row in all_rows:
            key = normalize_text(row.name)
            if not key:
                continue
            grouped.setdefault(key, []).append(row)
            if row.photo_url:
                already_had_photo_names.add(key)

        # Propaga photo_url já existente entre temporadas do mesmo atleta no mesmo clube
        rows_updated = 0
        for key, rows in grouped.items():
            existing_url = next((r.photo_url for r in rows if r.photo_url), None)
            if existing_url and not force:
                for r in rows:
                    if not r.photo_url:
                        r.photo_url = existing_url
                        rows_updated += 1

        pending_keys = [
            key
            for key, rows in grouped.items()
            if force or not any(r.photo_url for r in rows)
        ]

        photos_found = 0
        not_found = 0
        rate_limited_hit = False

        if pending_keys:
            async with httpx.AsyncClient(headers=self.headers, timeout=15) as client:
                # Passo 1: Busca em lote pelo elenco do clube (1 chamada!)
                roster_candidates: List[Dict[str, Any]] = []
                team_id = await self._find_team_id(client, club.name)
                if team_id:
                    roster_data, rl = await self._fetch_json(
                        client, f'lookup_all_players.php?id={quote(team_id)}'
                    )
                    if rl:
                        rate_limited_hit = True
                    roster_candidates = roster_data.get('player') or []
                    logger.info(
                        f'TheSportsDB roster | clube={club.name} | idTeam={team_id} | retornados={len(roster_candidates)}'
                    )

                remaining_keys: List[str] = []
                for key in pending_keys:
                    sample_row = grouped[key][0]
                    url = select_best_player_photo(
                        roster_candidates,
                        player_name=sample_row.name,
                        club_name=club.name,
                        nationality=sample_row.nationality,
                    )
                    if url:
                        for r in grouped[key]:
                            r.photo_url = url
                            rows_updated += 1
                        photos_found += 1
                    else:
                        remaining_keys.append(key)

                # Passo 2: Busca individual (searchplayers.php) para os que faltaram
                consecutive_429 = 0
                processed_individual = 0
                for idx, key in enumerate(remaining_keys[:effective_max_lookups]):
                    if idx > 0 and self.request_delay > 0:
                        await asyncio.sleep(self.request_delay)

                    sample_row = grouped[key][0]
                    search_data, rl = await self._fetch_json(
                        client, f'searchplayers.php?p={quote(sample_row.name)}'
                    )
                    processed_individual += 1
                    if rl:
                        consecutive_429 += 1
                        rate_limited_hit = True
                        if consecutive_429 >= 2:
                            logger.warning(
                                f'Interrompendo buscas individuais para {club.name} após limite 429 consecutivo.'
                            )
                            break
                        continue

                    consecutive_429 = 0
                    candidates = search_data.get('player') or []
                    url = select_best_player_photo(
                        candidates,
                        player_name=sample_row.name,
                        club_name=club.name,
                        nationality=sample_row.nationality,
                    )
                    if url:
                        for r in grouped[key]:
                            r.photo_url = url
                            rows_updated += 1
                        photos_found += 1
                    else:
                        not_found += 1

                unprocessed = max(0, len(remaining_keys) - processed_individual)
                not_found += unprocessed

        if rows_updated > 0:
            self.db.commit()

        return {
            'club_id': club.id,
            'club_name': club.name,
            'mode': 'free' if self.is_free_key else 'premium',
            'total_athletes_checked': len(grouped),
            'already_had_photo': len(already_had_photo_names),
            'photos_found': photos_found,
            'not_found': not_found,
            'rows_updated': rows_updated,
            'rate_limited': rate_limited_hit,
        }
