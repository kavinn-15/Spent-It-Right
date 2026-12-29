"""Gemini API client with strict JSON validation and deterministic fallbacks."""

from __future__ import annotations

import json
import re
from typing import Any

from backend.config import settings
from backend.planner.number_validator import safe_explanation
from backend.planner.rupee_parser import format_inr, parse_rupee_amount

_CODE_RE = re.compile(r"\b(C\d{4})\b", re.IGNORECASE)


def _get_client():
    if not settings.gemini_api_key:
        return None
    try:
        from google import genai
        return genai.Client(api_key=settings.gemini_api_key)
    except Exception:
        return None


def extract_brief(request_text: str) -> dict[str, Any]:
    """Extract {budget, objective, audience, limits} from natural language, with deterministic fallback."""
    rule_budget = parse_rupee_amount(request_text)
    fallback = {
        "budget": rule_budget,
        "objective": request_text.strip()[:240],
        "audience": "general (not verified in historical data)",
        "limits": [],
        "strategy": "Balanced",
        "needs_budget_question": rule_budget is None,
        "source": "rule_fallback",
    }

    client = _get_client()
    if client is None:
        return fallback

    prompt = (
        "Extract a creator campaign brief as strict JSON with keys: "
        "budget (integer INR or null), objective (string), audience (string), "
        "limits (array of strings), strategy ('Safer'|'Balanced'|'Higher Upside'). "
        "Never invent a budget if none is stated. Request: " + request_text
    )
    try:
        resp = client.models.generate_content(
            model=settings.gemini_model,
            contents=prompt,
            config={"response_mime_type": "application/json"},
        )
        data = json.loads(resp.text or "{}")
        budget = rule_budget if rule_budget is not None else data.get("budget")
        if budget is not None:
            budget = int(budget)
        strategy = data.get("strategy", "Balanced")
        if strategy not in ("Safer", "Balanced", "Higher Upside"):
            strategy = "Balanced"
        return {
            "budget": budget,
            "objective": str(data.get("objective") or fallback["objective"]),
            "audience": str(data.get("audience") or fallback["audience"]),
            "limits": list(data.get("limits") or []),
            "strategy": strategy,
            "needs_budget_question": budget is None,
            "source": "gemini",
        }
    except Exception:
        return fallback


def map_revision_action(message_text: str) -> dict[str, Any]:
    """Map a user chat revision message to a fixed set of allowed actions."""
    low = message_text.lower()
    code_match = _CODE_RE.search(message_text)
    code = code_match.group(1).upper() if code_match else None
    amount = parse_rupee_amount(message_text)

    # Deterministic rules first for reliability & offline mode
    if ("why not" in low or "why wasn't" in low or "why is" in low) and code:
        return {"action": "ask_why_not", "creator_code": code, "amount": None, "strategy": None}
    if ("cut" in low or "budget" in low or "reduce" in low or "increase" in low) and amount:
        return {"action": "set_budget", "creator_code": None, "amount": amount, "strategy": None}
    if "exclude" in low or "remove" in low or "drop" in low:
        if code:
            return {"action": "exclude_creator", "creator_code": code, "amount": None, "strategy": None}
    if "include" in low or "add" in low or "override" in low:
        if code:
            return {"action": "include_creator", "creator_code": code, "amount": None, "strategy": None}
    for strat in ("Safer", "Balanced", "Higher Upside"):
        if strat.lower() in low:
            return {"action": "set_strategy", "creator_code": None, "amount": None, "strategy": strat}

    client = _get_client()
    if client is None:
        return {"action": "explain_plan", "creator_code": code, "amount": amount, "strategy": None}

    prompt = (
        "Map this campaign revision message to strict JSON with keys: "
        "action ('set_budget'|'set_strategy'|'include_creator'|'exclude_creator'|'ask_why_not'|'explain_plan'), "
        "creator_code (string like C0042 or null), amount (integer INR or null), "
        "strategy ('Safer'|'Balanced'|'Higher Upside'|null). Message: " + message_text
    )
    try:
        resp = client.models.generate_content(
            model=settings.gemini_model,
            contents=prompt,
            config={"response_mime_type": "application/json"},
        )
        data = json.loads(resp.text or "{}")
        allowed = {"set_budget", "set_strategy", "include_creator", "exclude_creator", "ask_why_not", "explain_plan"}
        act = data.get("action", "explain_plan")
        if act not in allowed:
            act = "explain_plan"
        return {
            "action": act,
            "creator_code": data.get("creator_code") or code,
            "amount": data.get("amount") or amount,
            "strategy": data.get("strategy"),
        }
    except Exception:
        return {"action": "explain_plan", "creator_code": code, "amount": amount, "strategy": None}


def word_plan_explanation(facts: dict[str, Any]) -> str:
    """Generate a factual plan explanation checked by the number validator."""
    budget = int(facts.get("budget", 0))
    spend_now = int(facts.get("spend_now", 0))
    check_first = int(facts.get("check_first", 0))
    hold_back = int(facts.get("hold_back", 0))
    total_views = int(facts.get("total_expected_views", 0))
    n_creators = int(facts.get("creator_count", 0))
    sim_date = str(facts.get("sim_date", "2019-08-01"))
    strategy = str(facts.get("strategy", "Balanced"))

    template = (
        f"As of {sim_date} ({strategy} strategy), allocated {format_inr(budget)} across {n_creators} creators: "
        f"Spend Now {format_inr(spend_now)}, Check First {format_inr(check_first)}, "
        f"Hold Back {format_inr(hold_back)}. Expected views (excluding Hold Back): {total_views:,}. "
        f"Trade-off: reserving {format_inr(hold_back)} limits downside if a pilot underperforms. "
        f"What could prove this wrong: sponsorship prices are SIMULATED, and predictions reflect typical historical videos rather than sponsored posts."
    )

    client = _get_client()
    if client is None:
        return template

    allowed_nums = {
        float(budget),
        float(spend_now),
        float(check_first),
        float(hold_back),
        float(total_views),
        float(n_creators),
        2019.0, 8.0, 1.0,
    }
    prompt = (
        "Write a concise 3-sentence campaign plan summary using ONLY these exact numbers "
        f"(do not introduce any other numbers): budget={budget}, spend_now={spend_now}, "
        f"check_first={check_first}, hold_back={hold_back}, expected_views={total_views}, "
        f"creators={n_creators}, strategy={strategy}, as_of={sim_date}. "
        "Include reasons, the reserve trade-off, and what could prove it wrong."
    )
    try:
        resp = client.models.generate_content(model=settings.gemini_model, contents=prompt)
        return safe_explanation(resp.text, allowed_nums, template)
    except Exception:
        return template
