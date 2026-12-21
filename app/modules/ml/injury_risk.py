"""
Módulo de Machine Learning — Predição de Risco de Lesão.

Modelo: Regressão Logística com features de saúde e desempenho.

Features usadas:
  - Dados físicos: age, height, weight, body_fat, muscle_mass
  - Dados laboratoriais: hdl, ldl, total_cholesterol, triglycerides
  - Carga de jogo: games, substitutions, yellow_cards, red_cards

Labels (sintéticas para bootstrap):
  - 0 = baixo risco
  - 1 = risco moderado
  - 2 = alto risco

O modelo treina com dados reais do banco quando há pelo menos 30 atletas,
caso contrário usa heurística rule-based como fallback.
"""
from __future__ import annotations

import json
import os
from dataclasses import dataclass
from pathlib import Path
from typing import Optional

import numpy as np

MODEL_PATH = Path(__file__).parent / 'injury_risk_model.pkl'

# Features usadas — DEVE ser consistente entre treino e predição
FEATURES = [
    'age', 'weight', 'body_fat', 'muscle_mass',
    'hdl', 'ldl', 'total_cholesterol', 'triglycerides',
    'games', 'yellow_cards', 'red_cards',
]

RISK_LABELS = ['Baixo', 'Moderado', 'Alto']
RISK_COLORS = ['green', 'yellow', 'red']


# ─── Schema de entrada ────────────────────────────────────────────────────────

@dataclass
class AthleteMLInput:
    age: int = 0
    weight: float = 0.0
    body_fat: float = 0.0
    muscle_mass: float = 0.0
    hdl: float = 0.0
    ldl: float = 0.0
    total_cholesterol: float = 0.0
    triglycerides: float = 0.0
    games: int = 0
    yellow_cards: int = 0
    red_cards: int = 0

    def to_feature_vector(self) -> list[float]:
        return [
            float(self.age),
            float(self.weight),
            float(self.body_fat),
            float(self.muscle_mass),
            float(self.hdl),
            float(self.ldl),
            float(self.total_cholesterol),
            float(self.triglycerides),
            float(self.games),
            float(self.yellow_cards),
            float(self.red_cards),
        ]


@dataclass
class InjuryRiskResult:
    risk_level: int          # 0, 1, 2
    risk_label: str          # Baixo, Moderado, Alto
    risk_color: str          # green, yellow, red
    probability: float       # probabilidade da classe predita (0-1)
    probabilities: list[float]  # prob para cada classe [baixo, moderado, alto]
    top_risk_factors: list[str] # fatores que mais contribuíram
    model_type: str          # 'ml' | 'heuristic'


# ─── Heurística (fallback sem modelo treinado) ───────────────────────────────

def _heuristic_risk(athlete: AthleteMLInput) -> InjuryRiskResult:
    """Regras simples baseadas em literatura médico-esportiva."""
    score = 0

    # Faixa etária
    if athlete.age >= 34:
        score += 2
    elif athlete.age >= 30:
        score += 1

    # Composição corporal
    if athlete.body_fat > 20:
        score += 2
    elif athlete.body_fat > 16:
        score += 1

    # Colesterol e triglicerídeos
    if athlete.ldl > 160 or athlete.triglycerides > 200:
        score += 2
    elif athlete.ldl > 130 or athlete.triglycerides > 150:
        score += 1

    # Carga de jogo + disciplinar
    if athlete.red_cards >= 2:
        score += 2
    if athlete.yellow_cards >= 8:
        score += 1
    if athlete.games > 40:
        score += 1

    # Classificação
    if score <= 2:
        level = 0
    elif score <= 5:
        level = 1
    else:
        level = 2

    prob = [0.7, 0.2, 0.1]
    if level == 1:
        prob = [0.2, 0.6, 0.2]
    elif level == 2:
        prob = [0.1, 0.2, 0.7]

    factors = []
    if athlete.age >= 30:
        factors.append(f'Idade avançada ({athlete.age} anos)')
    if athlete.body_fat and athlete.body_fat > 16:
        factors.append(f'% gordura elevada ({athlete.body_fat}%)')
    if athlete.ldl and athlete.ldl > 130:
        factors.append(f'LDL elevado ({athlete.ldl} mg/dL)')
    if athlete.triglycerides and athlete.triglycerides > 150:
        factors.append(f'Triglicerídeos altos ({athlete.triglycerides} mg/dL)')
    if athlete.games > 40:
        factors.append(f'Alta carga de jogos ({athlete.games} jogos)')

    return InjuryRiskResult(
        risk_level=level,
        risk_label=RISK_LABELS[level],
        risk_color=RISK_COLORS[level],
        probability=prob[level],
        probabilities=prob,
        top_risk_factors=factors[:3],
        model_type='heuristic',
    )


# ─── Treino do modelo ML ──────────────────────────────────────────────────────

def _generate_synthetic_labels(X: np.ndarray) -> np.ndarray:
    """
    Gera rótulos sintéticos para bootstrap baseados nas heurísticas.
    Substitui por labels reais quando disponíveis.
    """
    y = np.zeros(len(X), dtype=int)
    for i, row in enumerate(X):
        # row = [age, weight, body_fat, muscle_mass, hdl, ldl, total_chol, trig, games, yc, rc]
        score = 0
        age, _, body_fat, _, _, ldl, _, trig, games, yc, rc = row
        if age >= 34: score += 2
        elif age >= 30: score += 1
        if body_fat > 20: score += 2
        elif body_fat > 16: score += 1
        if ldl > 160 or trig > 200: score += 2
        elif ldl > 130 or trig > 150: score += 1
        if rc >= 2: score += 2
        if yc >= 8: score += 1
        if games > 40: score += 1

        if score <= 2:
            y[i] = 0
        elif score <= 5:
            y[i] = 1
        else:
            y[i] = 2
    return y


def train_model(athletes_data: list[dict]) -> bool:
    """
    Treina e salva o modelo. Retorna True se treinou com sucesso.
    Requer pelo menos 30 atletas com dados de saúde.
    """
    try:
        from sklearn.linear_model import LogisticRegression
        from sklearn.preprocessing import StandardScaler
        from sklearn.pipeline import Pipeline
        import pickle
    except ImportError:
        return False

    valid = [
        a for a in athletes_data
        if a.get('body_fat') and a.get('ldl') and a.get('games') is not None
    ]

    if len(valid) < 30:
        return False

    X = np.array([
        AthleteMLInput(
            age=int(a.get('age', 0)),
            weight=float(a.get('weight', 0) or 0),
            body_fat=float(a.get('body_fat', 0) or 0),
            muscle_mass=float(a.get('muscle_mass', 0) or 0),
            hdl=float(a.get('hdl', 0) or 0),
            ldl=float(a.get('ldl', 0) or 0),
            total_cholesterol=float(a.get('total_cholesterol', 0) or 0),
            triglycerides=float(a.get('triglycerides', 0) or 0),
            games=int(a.get('games', 0) or 0),
            yellow_cards=int(a.get('yellow_cards', 0) or 0),
            red_cards=int(a.get('red_cards', 0) or 0),
        ).to_feature_vector()
        for a in valid
    ])

    y = _generate_synthetic_labels(X)

    pipeline = Pipeline([
        ('scaler', StandardScaler()),
        ('clf', LogisticRegression(max_iter=1000, multi_class='multinomial', random_state=42)),
    ])
    pipeline.fit(X, y)

    with open(MODEL_PATH, 'wb') as f:
        import pickle
        pickle.dump(pipeline, f)

    return True


# ─── Predição ─────────────────────────────────────────────────────────────────

def predict_injury_risk(athlete: AthleteMLInput) -> InjuryRiskResult:
    """
    Prediz o risco de lesão de um atleta.
    Usa modelo ML se disponível, senão usa heurística.
    """
    try:
        import pickle
        from sklearn.pipeline import Pipeline
        if not MODEL_PATH.exists():
            return _heuristic_risk(athlete)

        with open(MODEL_PATH, 'rb') as f:
            pipeline: Pipeline = pickle.load(f)

        X = np.array([athlete.to_feature_vector()])
        level = int(pipeline.predict(X)[0])
        probs = pipeline.predict_proba(X)[0].tolist()

        # Identificar fatores de risco mais relevantes via coeficientes
        clf = pipeline.named_steps['clf']
        scaler = pipeline.named_steps['scaler']
        X_scaled = scaler.transform(X)[0]
        coef = clf.coef_[level]
        contributions = [(FEATURES[i], abs(coef[i] * X_scaled[i])) for i in range(len(FEATURES))]
        contributions.sort(key=lambda x: x[1], reverse=True)
        top_factors = [name.replace('_', ' ').title() for name, _ in contributions[:3] if contributions[0][1] > 0]

        return InjuryRiskResult(
            risk_level=level,
            risk_label=RISK_LABELS[level],
            risk_color=RISK_COLORS[level],
            probability=round(probs[level], 3),
            probabilities=[round(p, 3) for p in probs],
            top_risk_factors=top_factors,
            model_type='ml',
        )
    except Exception:
        return _heuristic_risk(athlete)
