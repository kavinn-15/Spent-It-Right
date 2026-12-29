"""FastAPI routes implementing all 15 endpoints in Blueprint v1.2 Section 17."""

from __future__ import annotations

import uuid
from dataclasses import asdict
from typing import Any

from fastapi import APIRouter, Depends, HTTPException, Query
from fastapi.responses import JSONResponse
from sqlalchemy import select, text
from sqlalchemy.orm import Session

from backend.api.schemas import CampaignCreateRequest, MessageRequest, OverrideRequest
from backend.config import settings
from backend.database.models import (
    AgentFinding,
    Approval,
    Campaign,
    Creator,
    Message,
    ModelRun,
    Plan,
    PlanItem,
    Prediction,
)
from backend.database.session import get_db
from backend.optimizer.cp_sat import OptimizerCandidate, compute_flip_point, optimize_budget
from backend.planner.artifact_store import artifact_store
from backend.planner.gemini_client import extract_brief, map_revision_action
from backend.planner.orchestrator import build_plan, check_ambiguity_materiality
from backend.planner.rupee_parser import format_inr

router = APIRouter()

LIMITATIONS = [
    "Historical 2019 YouNiverse data (SIM_DATE = 2019-08-01); not real-time.",
    "Mostly English-language channels with >10k subscribers; smaller creators are absent.",
    "No verified audience age or location; 'young adults' and India cannot be verified.",
    "All sponsorship prices are SIMULATED from past subscribers and a seeded factor.",
    "Views and likes are snapshots at crawl time (late 2019).",
    "Video titles and tags may have been edited after upload.",
    "Predictions estimate a creator's next typical video, not sponsored post performance.",
    "No guarantee of campaign return.",
]


def _get_plan_or_404(db: Session, plan_id: uuid.UUID) -> Plan:
    plan = db.get(Plan, plan_id)
    if plan is None:
        raise HTTPException(status_code=404, detail={"code": "PLAN_NOT_FOUND", "message": "Plan not found."})
    return plan


def _persist_plan_version(
    db: Session,
    *,
    campaign: Campaign,
    version: int,
    strategy: str,
    budget: int,
    brief_text: str,
    overrides: dict[str, str],
) -> tuple[Plan, dict[str, Any]]:
    scored = artifact_store.score_creators_for_brief(brief_text)
    built = build_plan(
        creator_records=scored,
        rising_topics=artifact_store.rising_topics,
        budget=budget,
        strategy=strategy,
        tau=artifact_store.tau,
        overrides=overrides,
        calibration_residuals=artifact_store.calibration_residuals,
        as_of_date=settings.sim_date.isoformat(),
    )
    opt = built["optimization"]
    plan = Plan(
        id=uuid.uuid4(),
        campaign_id=campaign.id,
        version=version,
        scenario=strategy,
        budget=budget,
        reserve=opt.hold_back,
        status="draft",
        totals_json={
            "spend_now": opt.spend_now,
            "check_first": opt.check_first,
            "hold_back": opt.hold_back,
            "total_expected_views": opt.total_expected_views,
            "approx_interval": list(opt.approx_interval),
            "explanation": built["explanation"],
            "decisions": built["decisions"],
            "overrides": overrides,
            "sim_date": settings.sim_date.isoformat(),
            "price_label": "SIMULATED",
        },
    )
    db.add(plan)
    db.flush()

    for it in opt.items:
        pred_id = uuid.uuid5(uuid.NAMESPACE_DNS, f"{settings.model_version}:{it.code}")
        db.add(
            PlanItem(
                plan_id=plan.id,
                creator_code=it.code,
                prediction_id=pred_id,
                posts=it.posts,
                amount=it.amount,
                bucket=it.bucket,
                check_done=False,
            )
        )

    run_uuid = uuid.UUID(built["run_id"])
    for m in built["agent_messages"]:
        db.add(
            AgentFinding(
                id=uuid.uuid4(),
                plan_id=plan.id,
                run_id=run_uuid,
                agent=m["agent"],
                creator_code=m["creator_code"],
                verdict=m["verdict"],
                severity=m["severity"],
                evidence_json=m["evidence"],
                as_of_date=settings.sim_date,
                message=m["message"],
            )
        )

    db.flush()
    return plan, built


def _serialize_plan(db: Session, plan: Plan) -> dict[str, Any]:
    campaign = db.get(Campaign, plan.campaign_id)
    items = db.scalars(select(PlanItem).where(PlanItem.plan_id == plan.id)).all()
    preds = {
        p.creator_code: p
        for p in db.scalars(
            select(Prediction).where(Prediction.model_version == settings.model_version)
        ).all()
    }
    msgs = db.scalars(
        select(Message).where(Message.campaign_id == plan.campaign_id).order_by(Message.created_at)
    ).all()

    item_rows = []
    for it in items:
        pr = preds.get(it.creator_code)
        item_rows.append(
            {
                "creator_code": it.creator_code,
                "posts": it.posts,
                "amount": it.amount,
                "price_label": "SIMULATED",
                "bucket": it.bucket,
                "check_done": it.check_done,
                "p10": pr.p10 if pr else 0,
                "p50": pr.p50 if pr else 0,
                "p90": pr.p90 if pr else 0,
                "likes": pr.likes if pr else 0,
            }
        )

    return {
        "id": str(plan.id),
        "campaign_id": str(plan.campaign_id),
        "version": plan.version,
        "scenario": plan.scenario,
        "budget": plan.budget,
        "reserve": plan.reserve,
        "status": plan.status,
        "sim_date": settings.sim_date.isoformat(),
        "brief": campaign.brief_json if campaign else {},
        "totals": plan.totals_json,
        "items": item_rows,
        "messages": [
            {"id": str(m.id), "role": m.role, "text": m.text, "created_at": m.created_at.isoformat()}
            for m in msgs
        ],
        "limitations": LIMITATIONS,
    }


@router.get("/health")
def health(db: Session = Depends(get_db)):
    try:
        db.execute(text("SELECT 1"))
    except Exception:
        return JSONResponse(
            status_code=503,
            content={"code": "DB_UNAVAILABLE", "message": "Database health check failed."},
        )
    if not artifact_store.loaded:
        return JSONResponse(
            status_code=503,
            content={"code": "MODELS_NOT_LOADED", "message": "Model artifacts are not loaded."},
        )
    return {"status": "ok", "model_version": artifact_store.version, "sim_date": settings.sim_date.isoformat()}


@router.post("/campaigns")
def create_campaign(req: CampaignCreateRequest, db: Session = Depends(get_db)):
    brief = extract_brief(req.request_text)
    if req.strategy in ("Safer", "Balanced", "Higher Upside"):
        brief["strategy"] = req.strategy

    campaign = Campaign(
        id=uuid.uuid4(),
        request_text=req.request_text,
        brief_json=brief,
        sim_date=settings.sim_date,
    )
    db.add(campaign)
    db.add(Message(id=uuid.uuid4(), campaign_id=campaign.id, role="user", text=req.request_text))
    db.flush()

    if brief.get("needs_budget_question") or not brief.get("budget"):
        q = "What is your total campaign budget in INR (for example, ₹10 lakh)?"
        db.add(Message(id=uuid.uuid4(), campaign_id=campaign.id, role="assistant", text=q))
        return {
            "campaign_id": str(campaign.id),
            "needs_clarification": True,
            "question": q,
            "brief": brief,
            "plan": None,
        }

    budget = int(brief["budget"])
    scored = artifact_store.score_creators_for_brief(brief["objective"])
    amb = check_ambiguity_materiality(scored, artifact_store.rising_topics, budget=budget, tau=artifact_store.tau)
    if amb["ask_question"] and req.strategy is None:
        db.add(Message(id=uuid.uuid4(), campaign_id=campaign.id, role="assistant", text=amb["question"]))
        return {
            "campaign_id": str(campaign.id),
            "needs_clarification": True,
            "question": amb["question"],
            "brief": brief,
            "plan": None,
        }

    plan, built = _persist_plan_version(
        db,
        campaign=campaign,
        version=1,
        strategy=brief.get("strategy", "Balanced"),
        budget=budget,
        brief_text=brief["objective"],
        overrides={},
    )
    db.add(Message(id=uuid.uuid4(), campaign_id=campaign.id, role="assistant", text=built["explanation"]))
    return {
        "campaign_id": str(campaign.id),
        "needs_clarification": False,
        "question": None,
        "brief": brief,
        "plan": _serialize_plan(db, plan),
    }


@router.get("/plans/{plan_id}")
def get_plan(plan_id: uuid.UUID, db: Session = Depends(get_db)):
    plan = _get_plan_or_404(db, plan_id)
    return _serialize_plan(db, plan)


@router.get("/plans/{plan_id}/versions")
def get_plan_versions(plan_id: uuid.UUID, db: Session = Depends(get_db)):
    plan = _get_plan_or_404(db, plan_id)
    versions = db.scalars(
        select(Plan).where(Plan.campaign_id == plan.campaign_id).order_by(Plan.version.desc())
    ).all()
    return [
        {
            "id": str(v.id),
            "version": v.version,
            "scenario": v.scenario,
            "budget": v.budget,
            "reserve": v.reserve,
            "status": v.status,
            "total_expected_views": v.totals_json.get("total_expected_views", 0),
        }
        for v in versions
    ]


@router.post("/plans/{plan_id}/messages")
def post_plan_message(plan_id: uuid.UUID, req: MessageRequest, db: Session = Depends(get_db)):
    plan = _get_plan_or_404(db, plan_id)
    campaign = db.get(Campaign, plan.campaign_id)
    assert campaign is not None

    db.add(Message(id=uuid.uuid4(), campaign_id=campaign.id, role="user", text=req.text))
    mapped = map_revision_action(req.text)
    act = mapped["action"]

    if act == "ask_why_not" and mapped.get("creator_code"):
        code = mapped["creator_code"]
        dec = (plan.totals_json.get("decisions") or {}).get(code)
        if dec:
            reply = f"{code}: {dec['reason']} (rule: {dec['rule_name']})."
        else:
            reply = f"{code} was not in the candidate pool or was outranked by higher-value creators under the {format_inr(plan.budget)} budget."
        db.add(Message(id=uuid.uuid4(), campaign_id=campaign.id, role="assistant", text=reply))
        return {"action": act, "reply": reply, "plan": _serialize_plan(db, plan)}

    if plan.status == "approved" and act in ("set_budget", "set_strategy", "include_creator", "exclude_creator"):
        raise HTTPException(
            status_code=409,
            detail={"code": "PLAN_APPROVED", "message": "Approved plan is locked. Start a new campaign to modify."},
        )

    new_budget = int(mapped["amount"]) if act == "set_budget" and mapped.get("amount") else plan.budget
    new_strategy = mapped["strategy"] if act == "set_strategy" and mapped.get("strategy") else plan.scenario
    overrides = dict(plan.totals_json.get("overrides") or {})
    if act == "include_creator" and mapped.get("creator_code"):
        overrides[mapped["creator_code"]] = "include"
    elif act == "exclude_creator" and mapped.get("creator_code"):
        overrides[mapped["creator_code"]] = "exclude"

    if act == "explain_plan":
        reply = plan.totals_json.get("explanation", "Plan details are shown in the dashboard.")
        db.add(Message(id=uuid.uuid4(), campaign_id=campaign.id, role="assistant", text=reply))
        return {"action": act, "reply": reply, "plan": _serialize_plan(db, plan)}

    max_ver = db.scalar(select(Plan.version).where(Plan.campaign_id == campaign.id).order_by(Plan.version.desc())) or plan.version
    new_plan, built = _persist_plan_version(
        db,
        campaign=campaign,
        version=max_ver + 1,
        strategy=new_strategy,
        budget=new_budget,
        brief_text=str(campaign.brief_json.get("objective") or campaign.request_text),
        overrides=overrides,
    )
    reply = built["explanation"]
    db.add(Message(id=uuid.uuid4(), campaign_id=campaign.id, role="assistant", text=reply))
    return {"action": act, "reply": reply, "plan": _serialize_plan(db, new_plan)}


@router.get("/plans/{plan_id}/scenarios")
def get_scenarios(plan_id: uuid.UUID, db: Session = Depends(get_db)):
    plan = _get_plan_or_404(db, plan_id)
    campaign = db.get(Campaign, plan.campaign_id)
    brief_text = str(campaign.brief_json.get("objective") if campaign else "")
    scored = artifact_store.score_creators_for_brief(brief_text)

    out = []
    for strat in ("Safer", "Balanced", "Higher Upside"):
        built = build_plan(
            creator_records=scored,
            rising_topics=artifact_store.rising_topics,
            budget=plan.budget,
            strategy=strat,
            tau=artifact_store.tau,
            overrides=dict(plan.totals_json.get("overrides") or {}),
            calibration_residuals=artifact_store.calibration_residuals,
            as_of_date=settings.sim_date.isoformat(),
        )
        opt = built["optimization"]
        out.append(
            {
                "strategy": strat,
                "spend_now": opt.spend_now,
                "check_first": opt.check_first,
                "hold_back": opt.hold_back,
                "total_expected_views": opt.total_expected_views,
                "approx_interval": list(opt.approx_interval),
                "creator_count": len(opt.items),
            }
        )
    return {"scenarios": out}


@router.get("/plans/{plan_id}/flip-point")
def get_flip_point(
    plan_id: uuid.UUID,
    creator_code: str = Query(..., pattern=r"^C\d{4}$"),
    db: Session = Depends(get_db),
):
    plan = _get_plan_or_404(db, plan_id)
    campaign = db.get(Campaign, plan.campaign_id)
    brief_text = str(campaign.brief_json.get("objective") if campaign else "")
    scored = artifact_store.score_creators_for_brief(brief_text)
    candidates = [
        OptimizerCandidate(
            code=r["code"],
            price=int(r["sim_price"]),
            p10=int(r["p10"]),
            p50=int(r["p50"]),
            p90=int(r["p90"]),
            relevance=float(r.get("relevance", 0.0)),
            trend=float(r.get("trend", 0.0)),
            bucket="Spend Now",
        )
        for r in scored
    ]
    return compute_flip_point(candidates, budget=plan.budget, target_code=creator_code, strategy=plan.scenario, tau=artifact_store.tau)


@router.get("/plans/{plan_id}/agents")
def get_plan_agents(plan_id: uuid.UUID, db: Session = Depends(get_db)):
    plan = _get_plan_or_404(db, plan_id)
    findings = db.scalars(select(AgentFinding).where(AgentFinding.plan_id == plan.id)).all()
    return {
        "plan_id": str(plan.id),
        "sim_date": settings.sim_date.isoformat(),
        "findings": [
            {
                "id": str(f.id),
                "agent": f.agent,
                "creator_code": f.creator_code,
                "verdict": f.verdict,
                "severity": f.severity,
                "evidence": f.evidence_json,
                "as_of_date": f.as_of_date.isoformat(),
                "message": f.message,
            }
            for f in findings
        ],
        "decisions": plan.totals_json.get("decisions", {}),
    }


@router.get("/plans/{plan_id}/export")
def export_plan(plan_id: uuid.UUID, db: Session = Depends(get_db)):
    plan = _get_plan_or_404(db, plan_id)
    payload = _serialize_plan(db, plan)
    payload["export_note"] = "All prices are SIMULATED; historical data as of 2019-08-01."
    return payload


@router.post("/plans/{plan_id}/override")
def override_plan(plan_id: uuid.UUID, req: OverrideRequest, db: Session = Depends(get_db)):
    plan = _get_plan_or_404(db, plan_id)
    if plan.status == "approved":
        raise HTTPException(status_code=409, detail={"code": "PLAN_APPROVED", "message": "Approved plan cannot be changed."})

    campaign = db.get(Campaign, plan.campaign_id)
    assert campaign is not None
    overrides = dict(plan.totals_json.get("overrides") or {})
    overrides[req.creator_code] = req.action

    max_ver = db.scalar(select(Plan.version).where(Plan.campaign_id == campaign.id).order_by(Plan.version.desc())) or plan.version
    new_plan, built = _persist_plan_version(
        db,
        campaign=campaign,
        version=max_ver + 1,
        strategy=plan.scenario,
        budget=plan.budget,
        brief_text=str(campaign.brief_json.get("objective") or campaign.request_text),
        overrides=overrides,
    )

    old_views = int(plan.totals_json.get("total_expected_views", 0))
    new_views = built["optimization"].total_expected_views
    return {
        "price_of_your_opinion": {
            "views_delta": new_views - old_views,
            "old_views": old_views,
            "new_views": new_views,
            "decision": built["decisions"].get(req.creator_code),
        },
        "plan": _serialize_plan(db, new_plan),
    }


@router.post("/plans/{plan_id}/items/{code}/check")
def mark_item_checked(plan_id: uuid.UUID, code: str, db: Session = Depends(get_db)):
    plan = _get_plan_or_404(db, plan_id)
    if plan.status == "approved":
        raise HTTPException(status_code=409, detail={"code": "PLAN_APPROVED", "message": "Approved plan cannot be modified."})

    campaign = db.get(Campaign, plan.campaign_id)
    assert campaign is not None
    old_items = db.scalars(select(PlanItem).where(PlanItem.plan_id == plan.id)).all()
    if not any(it.creator_code == code for it in old_items):
        raise HTTPException(status_code=404, detail={"code": "ITEM_NOT_FOUND", "message": f"Creator {code} not in plan."})

    # Create a new plan version so history is never rewritten
    max_ver = db.scalar(select(Plan.version).where(Plan.campaign_id == campaign.id).order_by(Plan.version.desc())) or plan.version
    new_plan = Plan(
        id=uuid.uuid4(),
        campaign_id=campaign.id,
        version=max_ver + 1,
        scenario=plan.scenario,
        budget=plan.budget,
        reserve=plan.reserve,
        status="draft",
        totals_json=dict(plan.totals_json),
    )
    db.add(new_plan)
    db.flush()

    for it in old_items:
        db.add(
            PlanItem(
                plan_id=new_plan.id,
                creator_code=it.creator_code,
                prediction_id=it.prediction_id,
                posts=it.posts,
                amount=it.amount,
                bucket="Spend Now" if it.creator_code == code else it.bucket,
                check_done=True if it.creator_code == code else it.check_done,
            )
        )
    db.flush()
    return _serialize_plan(db, new_plan)


@router.post("/plans/{plan_id}/approve")
def approve_plan(plan_id: uuid.UUID, db: Session = Depends(get_db)):
    plan = _get_plan_or_404(db, plan_id)
    if plan.status == "approved":
        raise HTTPException(status_code=409, detail={"code": "ALREADY_APPROVED", "message": "Plan is already approved."})

    plan.status = "approved"
    db.add(Approval(plan_id=plan.id))
    db.flush()
    return _serialize_plan(db, plan)


@router.get("/creators")
def list_creators(
    category: str | None = None,
    search: str | None = None,
    limit: int = Query(default=50, ge=1, le=200),
):
    rows = []
    for rec in artifact_store.creators:
        if category and rec.get("category") != category:
            continue
        if search and search.lower() not in rec["code"].lower() and search.lower() not in str(rec.get("category", "")).lower():
            continue
        rows.append({k: v for k, v in rec.items() if k != "embedding"})
        if len(rows) >= limit:
            break
    return {"sim_date": settings.sim_date.isoformat(), "creators": rows}


@router.get("/creators/{code}")
def get_creator(code: str):
    for rec in artifact_store.creators:
        if rec["code"] == code:
            return {
                "sim_date": settings.sim_date.isoformat(),
                "price_label": "SIMULATED",
                **{k: v for k, v in rec.items() if k != "embedding"},
            }
    raise HTTPException(status_code=404, detail={"code": "CREATOR_NOT_FOUND", "message": f"Creator {code} not found."})


@router.get("/evaluation")
def get_evaluation():
    if not artifact_store.metrics:
        return {"status": "not yet run", "limitations": LIMITATIONS}
    return {
        "status": "ready",
        "metrics": artifact_store.metrics,
        "limitations": LIMITATIONS,
    }
