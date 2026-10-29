"""Authenticated research controls; no endpoint grants trading or live authority."""

from typing import Literal

from fastapi import APIRouter, Depends, HTTPException, Query
from pydantic import BaseModel, ConfigDict, Field
from sqlalchemy import select

from ..valuation import aware
from .schema import ModelEntry, ShadowObservation
from .shadow import evaluate_ready


class ResearchControl(BaseModel):
    model_config = ConfigDict(extra="forbid")
    enabled: bool


class ModelDecision(BaseModel):
    model_config = ConfigDict(extra="forbid")
    action: Literal["approve", "reject", "rollback"]
    expected_champion: str = Field(min_length=1, max_length=200)
    expected_generation: int = Field(ge=1)
    reason: str = Field(min_length=3, max_length=500)


def router(service, authorize, forecasts, scanner, respond):
    api = APIRouter(prefix="/api/learning", tags=["AI learning"])

    @api.get("")
    def status():
        return respond(service.status())

    @api.post("/control")
    def control(body: ResearchControl, actor=Depends(authorize)):
        return respond(service.control(body.enabled, actor))

    @api.post("/collect")
    async def collect(actor=Depends(authorize)):
        return respond(await service.collect())

    @api.post("/training-control")
    def training_control(body: ResearchControl, actor=Depends(authorize)):
        return respond(service.control_training(body.enabled, actor))

    @api.post("/train/{league}")
    def train(league: Literal["NFL", "NBA"], actor=Depends(authorize)):
        return respond(service.schedule(league, actor=actor, manual=True))

    @api.post("/evaluate")
    def evaluate(actor=Depends(authorize)):
        evaluate_ready(service)
        return respond(service.status())

    @api.get("/models/{version}")
    def model(version: str):
        with service.sessions() as s:
            row = s.get(ModelEntry, version)
        if row is None:
            raise HTTPException(404, "Registered model not found")
        import json

        return respond(
            {
                "version": version,
                "metadata": json.loads(row.metadata_json),
                "evidence": json.loads(row.evidence),
            }
        )

    @api.post("/models/{version}/decision")
    def decision(version: str, body: ModelDecision, actor=Depends(authorize)):
        result = service.registry.decide(
            version, body.action, body.expected_champion, body.expected_generation, actor, body.reason
        )
        forecasts.reload()
        scanner.forecasts.clear()
        service.shadow_cache.clear()
        return respond(result)

    @api.get("/shadows")
    def shadows(limit: int = Query(default=50, ge=1, le=200)):
        import json

        with service.sessions() as s:
            rows = list(
                s.scalars(
                    select(ShadowObservation).order_by(ShadowObservation.observed_at.desc()).limit(limit)
                )
            )
        return respond(
            {
                "items": [
                    {
                        "key": r.key,
                        "game_id": r.game_id,
                        "ticker": r.ticker,
                        "observed_at": aware(r.observed_at),
                        "champion_version": r.champion_version,
                        "challenger_version": r.challenger_version,
                        **json.loads(r.payload),
                    }
                    for r in rows
                ],
                "execution_authority": False,
            }
        )

    return api
