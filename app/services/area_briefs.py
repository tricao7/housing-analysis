"""On-demand, source-constrained area briefs with reproducible prompt inputs."""

import json

import requests
from flask import current_app

from app.extensions import db
from app.models import AreaBrief, AreaSnapshot, User


class BriefConfigurationError(RuntimeError):
    pass


def create_brief(user: User, snapshot: AreaSnapshot) -> AreaBrief:
    api_key = current_app.config["OPENAI_API_KEY"]
    if not api_key:
        raise BriefConfigurationError("AI briefs are not configured yet. Add OPENAI_API_KEY to enable them.")
    prompt_inputs = {"region": snapshot.region.name, "as_of_date": snapshot.as_of_date.isoformat(), "recommendation": snapshot.recommendation.value, "opportunity_score": snapshot.opportunity_score, "confidence_score": snapshot.confidence_score, "pillars": {"growth": snapshot.growth_score, "rental_demand": snapshot.rental_demand_score, "affordability": snapshot.affordability_score, "risk": snapshot.risk_score}, "missing_inputs": snapshot.missing_inputs, "evidence": snapshot.evidence}
    prompt = "Write a concise housing-market research brief using only this JSON evidence. Include: investment thesis, counter-thesis, next research steps, and a Sources section citing each source and as-of date. Do not make financial promises or invent facts.\n\n" + json.dumps(prompt_inputs)
    response = requests.post("https://api.openai.com/v1/chat/completions", headers={"Authorization": f"Bearer {api_key}"}, json={"model": current_app.config["OPENAI_MODEL"], "messages": [{"role": "system", "content": "You are a cautious real-estate research analyst."}, {"role": "user", "content": prompt}], "temperature": 0.2}, timeout=45)
    response.raise_for_status()
    content = response.json()["choices"][0]["message"]["content"]
    brief = AreaBrief(user_id=user.id, snapshot_id=snapshot.id, provider="openai", model=current_app.config["OPENAI_MODEL"], prompt_inputs=prompt_inputs, content=content)
    db.session.add(brief)
    db.session.commit()
    return brief
