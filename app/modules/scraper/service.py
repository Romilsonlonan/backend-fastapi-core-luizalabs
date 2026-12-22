import httpx
import re
from bs4 import BeautifulSoup
from typing import List, Tuple, Optional, Union, Dict
from loguru import logger
from ... import models, schemas
from ..athletes.interfaces import IAthleteRepository
from ...core.exceptions import InfrastructureException, DomainException

class ScraperService:
    def __init__(self, athlete_repository: IAthleteRepository):
        self.athlete_repository = athlete_repository
        self.headers = {
            "User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/120.0.0.0 Safari/537.36",
            "Accept-Language": "pt-BR,pt;q=0.9,en-US;q=0.8,en;q=0.7",
        }

    async def scrape_club_players(self, espn_url: str, club_id: int, season: Optional[int] = None):
        """Importa o elenco do clube via API JSON pública da ESPN (com fallback HTML)."""
        from ...config import settings
        from .seasons import (
            ESPN_LEAGUE_CODE,
            ESPN_TEAM_ROSTER_API_TEMPLATE,
            extract_espn_team_id,
        )

        target_season = season if season is not None else settings.DEFAULT_SEASON
        team_id = extract_espn_team_id(espn_url)
        logger.info(
            f"Iniciando importação de elenco | clube={club_id} | team_id={team_id} | temporada={target_season}"
        )

        accumulated_players: dict[tuple[str, bool], dict] = {}

        if team_id:
            api_url = ESPN_TEAM_ROSTER_API_TEMPLATE.format(
                league=ESPN_LEAGUE_CODE,
                team_id=team_id,
                season=target_season,
            )
            try:
                async with httpx.AsyncClient(headers=self.headers, timeout=20) as client:
                    response = await client.get(api_url)
                    response.raise_for_status()
                    payload = response.json()
                accumulated_players = self._parse_roster_from_api(payload)
            except (httpx.HTTPError, ValueError) as e:
                logger.error(f"Erro ao acessar API de elenco da ESPN ({api_url}): {e}")
                raise InfrastructureException(f"Erro ao acessar a ESPN: {str(e)}")

        if not accumulated_players:
            raise DomainException(
                f"Nenhum dado de atleta encontrado na ESPN para a temporada {target_season}."
            )

        new_count = 0
        updated_count = 0

        for (name, is_gk), data in accumulated_players.items():
            data["club_id"] = club_id
            data["season"] = target_season
            if is_gk:
                is_new = self._save_goalkeeper(data)
            else:
                is_new = self._save_field_player(data)

            if is_new:
                new_count += 1
            else:
                updated_count += 1

        return {
            "new_count": new_count,
            "updated_count": updated_count,
            "total_count": len(accumulated_players),
            "season": target_season,
        }

    def _parse_roster_from_api(self, payload: dict) -> dict[tuple[str, bool], dict]:
        """Converte o payload JSON oficial do elenco da ESPN em atletas normalizados."""
        position_map = {
            "goalkeeper": "Goleiro",
            "gk": "Goleiro",
            "g": "Goleiro",
            "defender": "Defensor",
            "d": "Defensor",
            "midfielder": "Meio-Campista",
            "m": "Meio-Campista",
            "forward": "Atacante",
            "f": "Atacante",
            "a": "Atacante",
        }

        athletes = payload.get("athletes") or []
        parsed: dict[tuple[str, bool], dict] = {}

        for athlete in athletes:
            name = (
                athlete.get("fullName")
                or athlete.get("displayName")
                or athlete.get("shortName")
                or ""
            ).strip()
            if not name:
                continue

            pos_obj = athlete.get("position") or {}
            pos_raw = (
                pos_obj.get("displayName")
                or pos_obj.get("name")
                or pos_obj.get("abbreviation")
                or ""
            ).strip()
            normalized_pos = position_map.get(pos_raw.lower(), pos_raw or "Jogador")
            is_gk = normalized_pos == "Goleiro"

            # Altura em metros (ESPN envia em polegadas no campo numérico `height`)
            height_m = 0.0
            raw_height = athlete.get("height")
            if raw_height:
                try:
                    height_m = round(float(raw_height) * 0.0254, 2)
                except (ValueError, TypeError):
                    height_m = 0.0

            # Peso em kg (ESPN envia em libras no campo numérico `weight`)
            weight_kg = 0.0
            raw_weight = athlete.get("weight")
            if raw_weight:
                try:
                    weight_kg = round(float(raw_weight) * 0.453592, 1)
                except (ValueError, TypeError):
                    weight_kg = 0.0

            nationality = (
                athlete.get("citizenship")
                or (athlete.get("citizenshipCountry") or {}).get("abbreviation")
                or "N/A"
            )

            # Achata todas as estatísticas do atleta
            stats_flat: dict[str, float] = {}
            categories = (
                (athlete.get("statistics") or {})
                .get("splits", {})
                .get("categories", [])
            )
            for cat in categories:
                for st in cat.get("stats", []):
                    st_name = st.get("name")
                    if st_name:
                        try:
                            stats_flat[st_name] = float(st.get("value", 0) or 0)
                        except (ValueError, TypeError):
                            stats_flat[st_name] = 0.0

            def _stat(key: str) -> int:
                return int(round(stats_flat.get(key, 0.0)))

            headshot = athlete.get("headshot")
            photo_url = headshot.get("href") if isinstance(headshot, dict) else None

            base_data: dict = {
                "name": name,
                "age": int(athlete.get("age") or 0),
                "height": height_m,
                "weight": weight_kg,
                "nationality": str(nationality).strip() or "N/A",
                "photo_url": photo_url,
                "games": _stat("appearances"),
                "substitutions": _stat("subIns"),
            }

            if is_gk:
                base_data.update({
                    "position": "Goleiro",
                    "saves": _stat("saves"),
                    "goals_conceded": _stat("goalsConceded"),
                    "assists": _stat("goalAssists"),
                    "fouls_committed": _stat("foulsCommitted"),
                    "fouls_suffered": _stat("foulsSuffered"),
                    "yellow_cards": _stat("yellowCards"),
                    "red_cards": _stat("redCards"),
                })
            else:
                base_data.update({
                    "position": normalized_pos,
                    "goals": _stat("totalGoals"),
                    "assists": _stat("goalAssists"),
                    "total_shots": _stat("totalShots"),
                    "shots_on_goal": _stat("shotsOnTarget"),
                    "fouls_committed": _stat("foulsCommitted"),
                    "fouls_suffered": _stat("foulsSuffered"),
                    "yellow_cards": _stat("yellowCards"),
                    "red_cards": _stat("redCards"),
                })

            parsed[(name, is_gk)] = base_data

        return parsed

    def _save_goalkeeper(self, data: dict) -> bool:
        from ... import models
        existing = self.athlete_repository.db.query(models.Goalkeeper).filter(
            models.Goalkeeper.name == data["name"],
            models.Goalkeeper.club_id == data["club_id"],
            models.Goalkeeper.season == data.get("season", 2026),
        ).first()
        
        is_new = False
        if existing:
            for key, value in data.items():
                setattr(existing, key, value)
            self.athlete_repository.db.add(existing)
        else:
            new_gk = models.Goalkeeper(**data)
            self.athlete_repository.db.add(new_gk)
            is_new = True
        self.athlete_repository.db.commit()
        return is_new

    def _save_field_player(self, data: dict) -> bool:
        from ... import models
        existing = self.athlete_repository.db.query(models.FieldPlayer).filter(
            models.FieldPlayer.name == data["name"],
            models.FieldPlayer.club_id == data["club_id"],
            models.FieldPlayer.season == data.get("season", 2026),
        ).first()
        
        is_new = False
        if existing:
            for key, value in data.items():
                setattr(existing, key, value)
            self.athlete_repository.db.add(existing)
        else:
            new_fp = models.FieldPlayer(**data)
            self.athlete_repository.db.add(new_fp)
            is_new = True
        self.athlete_repository.db.commit()
        return is_new

    def _extract_player_from_row(self, row, is_goalkeeper: bool, header_map: dict) -> Optional[dict]:
        cols = row.find_all("td")
        if len(cols) < 5: # Mínimo de colunas para ser válido
            return None

        name_text = cols[0].text.strip()
        # Limpeza de nome (remove números de camisa grudados)
        name = re.sub(r'\d+$', '', name_text).strip()
        
        try:
            def get_val(possible_headers, default=0, is_float=False):
                for h in possible_headers:
                    if h in header_map:
                        idx = header_map[h]
                        if idx < len(cols):
                            val_text = cols[idx].text.strip()
                            return self._parse_float(val_text, "") if is_float else self._parse_int(val_text)
                return default

            # Extração robusta de nacionalidade
            nationality = "N/A"
            if "NAC" in header_map or "NAT" in header_map:
                idx = header_map.get("NAC") or header_map.get("NAT")
                if idx < len(cols):
                    cell = cols[idx]
                    text = cell.text.strip()
                    img = cell.find("img")
                    if img:
                        nationality = img.get("title") or img.get("alt") or text
                    else:
                        nationality = text
            
            if not nationality or nationality.strip() in ["", "--", "0", "N / D"]:
                nationality = "N/A"

            data = {
                "name": name,
                "age": get_val(["IDADE", "AGE"]),
                "height": get_val(["ALT", "HT", "ALT"], 0.0, True),
                "weight": get_val(["WT", "P"], 0.0, True),
                "nationality": nationality.strip(),
                "games": get_val(["J", "P", "APP"]),
                "substitutions": get_val(["SUB", "SB"]),
            }

            if is_goalkeeper:
                data.update({
                    "position": "Goleiro",
                    "saves": get_val(["S", "D", "SV", "SAVES"]),
                    "goals_conceded": get_val(["GC", "GS", "GA"]),
                    "assists": get_val(["A", "AST"]),
                    "fouls_committed": get_val(["FC"]),
                    "fouls_suffered": get_val(["FA", "FS"]),
                    "yellow_cards": get_val(["YC", "CA"]),
                    "red_cards": get_val(["RC", "CV"]),
                })
            else:
                pos_raw = cols[header_map["POS"]].get_text(strip=True) if "POS" in header_map and header_map["POS"] < len(cols) else ""
                position_map = {"D": "Defensor", "M": "Meio-Campista", "A": "Atacante"}
                data.update({
                    "position": position_map.get(pos_raw, pos_raw or "Jogador"),
                    "goals": get_val(["G", "GLS"]),
                    "assists": get_val(["A", "AST"]),
                    "total_shots": get_val(["TC", "SH"]),
                    "shots_on_goal": get_val(["CG", "ST"]),
                    "fouls_committed": get_val(["FC"]),
                    "fouls_suffered": get_val(["FA", "FS"]),
                    "yellow_cards": get_val(["YC", "CA"]),
                    "red_cards": get_val(["RC", "CV"]),
                })
            
            # Log para depuração
            logger.debug(f"Atleta extraído: {data['name']} | G={data.get('goals', 0)} | A={data.get('assists', 0)} | FC={data.get('fouls_committed', 0)} | FS={data.get('fouls_suffered', 0)} | YC={data.get('yellow_cards', 0)} | RC={data.get('red_cards', 0)}")
            
            return data
        except Exception as e:
            logger.debug(f"Pulando linha devido a erro de parse: {e}")
            return None

    def _parse_int(self, text: str) -> int:
        try:
            clean = re.sub(r"[^\d]", "", text)
            return int(clean) if clean else 0
        except:
            return 0

    def _parse_float(self, text: str, unit: str) -> float:
        try:
            if not text or text.strip() in ["", "--"]:
                return 0.0
            # Remove any non-numeric characters except dot and comma
            clean = re.sub(r"[^\d.,]", "", text).replace(",", ".")
            return float(clean) if clean else 0.0
        except:
            return 0.0

    async def scrape_brasileirao_leaderboard(self, db=None, season: Optional[int] = None) -> dict:
        """Obtém a classificação do Brasileirão na ESPN para a temporada informada (2025, 2026, 2027)."""
        from datetime import datetime
        from ...config import settings
        from .seasons import get_season_entry

        target_season = season if season is not None else settings.DEFAULT_SEASON
        try:
            season_entry = get_season_entry(target_season)
        except ValueError as e:
            raise DomainException(str(e))

        logger.info(
            f"Obtendo classificação do Brasileirão | temporada={target_season} | url={season_entry.api_url}"
        )

        try:
            async with httpx.AsyncClient(headers=self.headers, timeout=15) as client:
                response = await client.get(season_entry.api_url)
                response.raise_for_status()
                payload = response.json()
        except (httpx.HTTPError, ValueError) as e:
            logger.error(f"Erro ao acessar API de classificação da ESPN ({target_season}): {e}")
            raise InfrastructureException(f"Erro ao acessar ESPN: {str(e)}")

        classificacao = self._parse_standings_from_api(payload, db)

        return {
            "message": f"Classificação do Brasileirão {target_season} obtida com sucesso",
            "season": target_season,
            "status": season_entry.status,
            "url": season_entry.api_url,
            "web_url": season_entry.web_url,
            "classificacao": classificacao,
            "data_atualizacao": datetime.now().isoformat(),
            "fonte": "ESPN",
        }

    def _parse_standings_from_api(self, payload: dict, db=None) -> List[dict]:
        """Extrai a classificação a partir do payload JSON oficial da API pública da ESPN."""
        children = payload.get("children", [])
        if not children:
            return []

        standings = children[0].get("standings", {})
        entries = standings.get("entries", [])
        if not entries:
            return []

        clubs_by_name: List[tuple[str, int]] = []
        if db is not None:
            clubs_by_name = [
                (club.name.lower(), club.id)
                for club in db.query(models.Club).all()
                if club.name
            ]

        classificacao: List[dict] = []
        for idx, entry in enumerate(entries, start=1):
            team = entry.get("team", {})
            clube_nome = (
                team.get("displayName")
                or team.get("name")
                or team.get("shortDisplayName")
                or ""
            ).strip()
            if not clube_nome:
                continue

            stats_map = {
                stat.get("name"): stat.get("value", 0)
                for stat in entry.get("stats", [])
                if stat.get("name")
            }

            def _int_stat(key: str, default: int = 0) -> int:
                val = stats_map.get(key, default)
                try:
                    return int(round(float(val))) if val is not None else default
                except (ValueError, TypeError):
                    return default

            posicao = _int_stat("rank", idx)
            pontos = _int_stat("points", 0)
            jogos = _int_stat("gamesPlayed", 0)
            vitorias = _int_stat("wins", 0)
            empates = _int_stat("ties", 0)
            derrotas = _int_stat("losses", 0)
            gp = _int_stat("pointsFor", 0)
            gc = _int_stat("pointsAgainst", 0)
            saldo_gols = _int_stat("pointDifferential", gp - gc)

            clube_id = None
            clube_nome_lower = clube_nome.lower()
            for club_name_lower, club_id in clubs_by_name:
                if clube_nome_lower in club_name_lower:
                    clube_id = club_id
                    break

            classificacao.append({
                "posicao": posicao,
                "clube_nome": clube_nome,
                "clube_id": clube_id,
                "pontos": pontos,
                "jogos": jogos,
                "vitorias": vitorias,
                "empates": empates,
                "derrotas": derrotas,
                "gols_pro": gp,
                "gols_contra": gc,
                "saldo_gols": saldo_gols,
            })

        classificacao.sort(key=lambda item: (item["posicao"], -item["pontos"], item["clube_nome"]))
        return classificacao

    async def fetch_espn_clubs_catalog(self, season: Optional[int] = None) -> dict:
        """Retorna o catálogo de clubes do Brasileirão na ESPN para uma temporada."""
        from ...config import settings
        from .seasons import get_season_entry

        target_season = season if season is not None else settings.DEFAULT_SEASON
        try:
            season_entry = get_season_entry(target_season)
        except ValueError as e:
            raise DomainException(str(e))

        logger.info(
            f"Buscando catálogo de clubes ESPN | temporada={target_season} | url={season_entry.api_url}"
        )

        try:
            async with httpx.AsyncClient(headers=self.headers, timeout=15) as client:
                response = await client.get(season_entry.api_url)
                response.raise_for_status()
                payload = response.json()
        except (httpx.HTTPError, ValueError) as e:
            logger.error(f"Erro ao buscar catálogo de clubes ESPN ({target_season}): {e}")
            raise InfrastructureException(f"Erro ao acessar ESPN: {str(e)}")

        teams = self._parse_clubs_catalog_from_api(payload)
        return {
            "season": target_season,
            "status": season_entry.status,
            "url": season_entry.api_url,
            "web_url": season_entry.web_url,
            "total_count": len(teams),
            "teams": teams,
        }

    def _parse_clubs_catalog_from_api(self, payload: dict) -> List[dict]:
        """Extrai o catálogo de clubes (nome, sigla, escudo, URL de elenco) do payload da ESPN."""
        from .seasons import ESPN_TEAM_ROSTER_URL_TEMPLATE, resolve_club_city

        children = payload.get("children", [])
        if not children:
            return []

        entries = children[0].get("standings", {}).get("entries", [])
        teams: List[dict] = []
        seen_ids: set[str] = set()

        for entry in entries:
            team = entry.get("team", {})
            espn_id = str(team.get("id") or "").strip()
            name = (
                team.get("displayName")
                or team.get("name")
                or team.get("shortDisplayName")
                or ""
            ).strip()
            if not name:
                continue
            if espn_id and espn_id in seen_ids:
                continue
            if espn_id:
                seen_ids.add(espn_id)

            raw_abbr = (team.get("abbreviation") or name[:3]).strip().upper()
            initials = re.sub(r"[^A-Z0-9]", "", raw_abbr)[:3] or name[:3].upper()

            logos = team.get("logos") or []
            shield_image_url = logos[0].get("href") if logos and isinstance(logos[0], dict) else None

            espn_url = (
                ESPN_TEAM_ROSTER_URL_TEMPLATE.format(team_id=espn_id)
                if espn_id
                else None
            )

            teams.append({
                "espn_id": espn_id or name.lower(),
                "name": name,
                "short_name": (team.get("shortDisplayName") or name).strip(),
                "initials": initials,
                "city": resolve_club_city(name),
                "shield_image_url": shield_image_url,
                "espn_url": espn_url,
            })

        teams.sort(key=lambda t: t["name"].lower())
        return teams


