from typing import Any, Dict, List, Optional, Union
from sqlalchemy.orm import Session
from sqlalchemy import desc
from ... import models
from .interfaces import IAthleteRepository

class AthleteRepository(IAthleteRepository):
    def __init__(self, db: Session):
        self.db = db

    def get_goalkeeper_by_id(self, athlete_id: int) -> Optional[models.Goalkeeper]:
        return self.db.query(models.Goalkeeper).filter(models.Goalkeeper.id == athlete_id).first()

    def get_field_player_by_id(self, athlete_id: int) -> Optional[models.FieldPlayer]:
        return self.db.query(models.FieldPlayer).filter(models.FieldPlayer.id == athlete_id).first()

    def update_health(self, athlete: Union[models.Goalkeeper, models.FieldPlayer], health_data: dict) -> Union[models.Goalkeeper, models.FieldPlayer]:
        for key, value in health_data.items():
            setattr(athlete, key, value)
        self.db.commit()
        self.db.refresh(athlete)
        return athlete

    def create_progress(self, progress_data: dict) -> models.AthleteProgress:
        db_progress = models.AthleteProgress(**progress_data)
        self.db.add(db_progress)
        self.db.commit()
        self.db.refresh(db_progress)
        return db_progress

    def get_progress(self, athlete_id: int, is_goalkeeper: bool) -> List[models.AthleteProgress]:
        if is_goalkeeper:
            return self.db.query(models.AthleteProgress).filter(models.AthleteProgress.goalkeeper_id == athlete_id).all()
        return self.db.query(models.AthleteProgress).filter(models.AthleteProgress.field_player_id == athlete_id).all()

    def create_nutritional_plan(self, plan_data: dict) -> models.NutritionalPlan:
        db_plan = models.NutritionalPlan(**plan_data)
        self.db.add(db_plan)
        self.db.commit()
        self.db.refresh(db_plan)
        return db_plan

    def get_nutritional_plans(self, athlete_id: int, is_goalkeeper: bool) -> List[models.NutritionalPlan]:
        if is_goalkeeper:
            return self.db.query(models.NutritionalPlan).filter(models.NutritionalPlan.goalkeeper_id == athlete_id).order_by(desc(models.NutritionalPlan.date)).all()
        return self.db.query(models.NutritionalPlan).filter(models.NutritionalPlan.field_player_id == athlete_id).order_by(desc(models.NutritionalPlan.date)).all()

    def delete_nutritional_plan(self, plan_id: int) -> bool:
        db_plan = self.db.query(models.NutritionalPlan).filter(models.NutritionalPlan.id == plan_id).first()
        if db_plan:
            self.db.delete(db_plan)
            self.db.commit()
            return True
        return False

    def get_top_goal_scorers(self, limit: int, position: Optional[str], club_id: Optional[int], season: Optional[int] = None) -> List[models.FieldPlayer]:
        query = self.db.query(models.FieldPlayer).filter(models.FieldPlayer.goals > 0)
        if position:
            query = query.filter(models.FieldPlayer.position == position)
        if club_id:
            query = query.filter(models.FieldPlayer.club_id == club_id)
        if season is not None:
            query = query.filter(models.FieldPlayer.season == season)
        return query.order_by(desc(models.FieldPlayer.goals)).limit(limit).all()

    def get_field_players(self, skip: int, limit: int, club_id: Optional[int], name: Optional[str], position: Optional[str], season: Optional[int] = None) -> List[models.FieldPlayer]:
        query = self.db.query(models.FieldPlayer)
        if club_id:
            query = query.filter(models.FieldPlayer.club_id == club_id)
        if name:
            query = query.filter(models.FieldPlayer.name.ilike(f"%{name}%"))
        if position:
            query = query.filter(models.FieldPlayer.position == position)
        if season is not None:
            query = query.filter(models.FieldPlayer.season == season)
        return query.offset(skip).limit(limit).all()

    def get_goalkeepers(self, skip: int, limit: int, club_id: Optional[int], name: Optional[str], season: Optional[int] = None) -> List[models.Goalkeeper]:
        query = self.db.query(models.Goalkeeper)
        if club_id:
            query = query.filter(models.Goalkeeper.club_id == club_id)
        if name:
            query = query.filter(models.Goalkeeper.name.ilike(f"%{name}%"))
        if season is not None:
            query = query.filter(models.Goalkeeper.season == season)
        return query.offset(skip).limit(limit).all()

    def count_total_athletes(self) -> int:
        total_field_players = self.db.query(models.FieldPlayer).count()
        total_goalkeepers = self.db.query(models.Goalkeeper).count()
        return total_field_players + total_goalkeepers

    def get_top_players_by_statistic(self, limit: int, statistic: Optional[str], club_id: Optional[int], season: Optional[int] = None) -> List[Union[models.FieldPlayer, models.Goalkeeper]]:
        valid_statistics = [
            'goals', 'assists', 'total_shots', 'shots_on_goal',
            'goals_conceded', 'saves', 'fouls_suffered',
            'fouls_committed', 'yellow_cards', 'red_cards',
        ]
        if statistic not in valid_statistics:
            raise ValueError(f"Estatística inválida: {statistic}")

        field_players: List[models.FieldPlayer] = []
        if hasattr(models.FieldPlayer, statistic):
            q = self.db.query(models.FieldPlayer).filter(getattr(models.FieldPlayer, statistic) >= 0)
            if club_id:
                q = q.filter(models.FieldPlayer.club_id == club_id)
            if season is not None:
                q = q.filter(models.FieldPlayer.season == season)
            field_players = q.order_by(desc(getattr(models.FieldPlayer, statistic))).all()

        goalkeepers: List[models.Goalkeeper] = []
        if hasattr(models.Goalkeeper, statistic):
            q = self.db.query(models.Goalkeeper).filter(getattr(models.Goalkeeper, statistic) >= 0)
            if club_id:
                q = q.filter(models.Goalkeeper.club_id == club_id)
            if season is not None:
                q = q.filter(models.Goalkeeper.season == season)
            goalkeepers = q.order_by(desc(getattr(models.Goalkeeper, statistic))).all()

        all_players: List[Union[models.FieldPlayer, models.Goalkeeper]] = field_players + goalkeepers  # type: ignore[assignment]
        all_players.sort(key=lambda p: getattr(p, statistic, 0), reverse=True)
        return all_players[:limit]

    def get_top_players_by_age(self, limit: int, age_filter: str, club_id: Optional[int], season: Optional[int] = None) -> List[Union[models.FieldPlayer, models.Goalkeeper]]:
        if age_filter not in ('oldest', 'youngest'):
            raise ValueError("Filtro de idade inválido. Use 'oldest' ou 'youngest'.")

        reverse = age_filter == 'oldest'
        fp_order = desc(models.FieldPlayer.age) if reverse else models.FieldPlayer.age
        gk_order = desc(models.Goalkeeper.age) if reverse else models.Goalkeeper.age

        fp_q = self.db.query(models.FieldPlayer).filter(models.FieldPlayer.age > 0)
        if club_id:
            fp_q = fp_q.filter(models.FieldPlayer.club_id == club_id)
        if season is not None:
            fp_q = fp_q.filter(models.FieldPlayer.season == season)
        field_players = fp_q.order_by(fp_order).all()

        gk_q = self.db.query(models.Goalkeeper).filter(models.Goalkeeper.age > 0)
        if club_id:
            gk_q = gk_q.filter(models.Goalkeeper.club_id == club_id)
        if season is not None:
            gk_q = gk_q.filter(models.Goalkeeper.season == season)
        goalkeepers = gk_q.order_by(gk_order).all()

        all_players: List[Union[models.FieldPlayer, models.Goalkeeper]] = field_players + goalkeepers  # type: ignore[assignment]
        all_players.sort(key=lambda p: p.age, reverse=reverse)
        return all_players[:limit]

    def get_athletes_with_health_data(self, skip: int = 0, limit: int = 100) -> List[Dict[str, Any]]:
        athletes: List[Dict[str, Any]] = []

        goalkeepers = self.db.query(models.Goalkeeper).offset(skip).limit(limit).all()
        for gk in goalkeepers:
            athletes.append({
                "id": gk.id,
                "name": gk.name,
                "position": gk.position,
                "age": gk.age,
                "height": gk.height,
                "weight": gk.weight,
                "nationality": gk.nationality,
                "club_id": gk.club_id,
                "club_name": gk.club.name if getattr(gk, "club", None) else None,
                "club_initials": gk.club.initials if getattr(gk, "club", None) else None,
                "is_goalkeeper": True,
                "body_fat": float(gk.body_fat or 0.0),
                "muscle_mass": float(gk.muscle_mass or 0.0),
                "hdl": float(gk.hdl or 0.0),
                "ldl": float(gk.ldl or 0.0),
                "total_cholesterol": float(gk.total_cholesterol or 0.0),
                "triglycerides": float(gk.triglycerides or 0.0),
            })

        field_players = self.db.query(models.FieldPlayer).offset(skip).limit(limit).all()
        for fp in field_players:
            athletes.append({
                "id": fp.id,
                "name": fp.name,
                "position": fp.position,
                "age": fp.age,
                "height": fp.height,
                "weight": fp.weight,
                "nationality": fp.nationality,
                "club_id": fp.club_id,
                "club_name": fp.club.name if getattr(fp, "club", None) else None,
                "club_initials": fp.club.initials if getattr(fp, "club", None) else None,
                "is_goalkeeper": False,
                "body_fat": float(fp.body_fat or 0.0),
                "muscle_mass": float(fp.muscle_mass or 0.0),
                "hdl": float(fp.hdl or 0.0),
                "ldl": float(fp.ldl or 0.0),
                "total_cholesterol": float(fp.total_cholesterol or 0.0),
                "triglycerides": float(fp.triglycerides or 0.0),
            })

        return athletes
