from typing import Optional
from fastapi import APIRouter, Depends
from pydantic import BaseModel
from sqlalchemy.orm import Session

from ...dependencies import get_current_active_user, get_db
from ... import schemas
from ...core.container import DIContainer
from .injury_risk import AthleteMLInput, predict_injury_risk, train_model, InjuryRiskResult

router = APIRouter(prefix='/ml', tags=['Machine Learning'])


# ─── Schemas ──────────────────────────────────────────────────────────────────

class InjuryRiskRequest(BaseModel):
    athlete_id: int
    is_goalkeeper: bool


class InjuryRiskResponse(BaseModel):
    athlete_id: int
    risk_level: int
    risk_label: str
    risk_color: str
    probability: float
    probabilities: list[float]
    top_risk_factors: list[str]
    model_type: str


class TrainModelResponse(BaseModel):
    success: bool
    message: str
    athletes_used: int


# ─── Endpoints ────────────────────────────────────────────────────────────────

@router.post('/injury-risk', response_model=InjuryRiskResponse)
def predict_athlete_injury_risk(
    body: InjuryRiskRequest,
    db: Session = Depends(get_db),
    current_user: schemas.User = Depends(get_current_active_user),
):
    """
    Prediz o risco de lesão de um atleta com base nos dados de saúde e desempenho.
    """
    service = DIContainer.get_athlete_service(db)

    if body.is_goalkeeper:
        athlete = service.repository.get_goalkeeper_by_id(body.athlete_id)
    else:
        athlete = service.repository.get_field_player_by_id(body.athlete_id)

    if not athlete:
        from fastapi import HTTPException
        raise HTTPException(status_code=404, detail='Atleta não encontrado')

    ml_input = AthleteMLInput(
        age=athlete.age or 0,
        weight=float(athlete.weight or 0),
        body_fat=float(athlete.body_fat or 0),
        muscle_mass=float(athlete.muscle_mass or 0),
        hdl=float(athlete.hdl or 0),
        ldl=float(athlete.ldl or 0),
        total_cholesterol=float(athlete.total_cholesterol or 0),
        triglycerides=float(athlete.triglycerides or 0),
        games=athlete.games or 0,
        yellow_cards=athlete.yellow_cards or 0,
        red_cards=athlete.red_cards or 0,
    )

    result: InjuryRiskResult = predict_injury_risk(ml_input)

    return InjuryRiskResponse(
        athlete_id=body.athlete_id,
        risk_level=result.risk_level,
        risk_label=result.risk_label,
        risk_color=result.risk_color,
        probability=result.probability,
        probabilities=result.probabilities,
        top_risk_factors=result.top_risk_factors,
        model_type=result.model_type,
    )


@router.post('/train', response_model=TrainModelResponse)
def train_injury_model(
    db: Session = Depends(get_db),
    current_user: schemas.User = Depends(get_current_active_user),
):
    """
    Treina (ou re-treina) o modelo de predição de risco de lesão com os dados
    atuais do banco. Requer pelo menos 30 atletas com dados de saúde preenchidos.
    """
    service = DIContainer.get_athlete_service(db)
    athletes = service.get_athletes_with_health_data(skip=0, limit=10000)

    success = train_model(athletes)

    if success:
        return TrainModelResponse(
            success=True,
            message=f'Modelo treinado com sucesso usando {len(athletes)} atletas.',
            athletes_used=len(athletes),
        )
    return TrainModelResponse(
        success=False,
        message='Dados insuficientes (mínimo 30 atletas com dados de saúde) ou scikit-learn não instalado.',
        athletes_used=len(athletes),
    )
