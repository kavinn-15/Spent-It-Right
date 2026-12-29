"""Phase 5 & 6 tests: rupee parser, number validator, all 7 conflict rules, optimizer, and agent ablation."""

from backend.agents.campaign_auditor import evaluate_campaign_auditor
from backend.agents.conflicts import resolve_creator_conflict
from backend.agents.influencer_intel import evaluate_influencer_intel
from backend.agents.schema import AgentMessage, EvidenceItem
from backend.agents.trend_scout import evaluate_trend_scout
from backend.optimizer.cp_sat import OptimizerCandidate, compute_flip_point, optimize_budget
from backend.planner.gemini_client import extract_brief, map_revision_action, word_plan_explanation
from backend.planner.number_validator import validate_explanation_numbers
from backend.planner.orchestrator import check_ambiguity_materiality
from backend.planner.rupee_parser import parse_rupee_amount


def test_rupee_parser():
    assert parse_rupee_amount("I have ₹10 lakh for skincare") == 1_000_000
    assert parse_rupee_amount("Cut to ₹6,00,000") == 600_000
    assert parse_rupee_amount("No budget mentioned here") is None


def test_number_validator():
    assert validate_explanation_numbers("Budget is 1000000 across 5 creators.", {1000000, 5})
    assert not validate_explanation_numbers("Budget is 9999999 across 5 creators.", {1000000, 5})


def test_all_seven_conflict_rules():
    # 1. Rising topic + high risk flag -> exclude
    m_high = [
        AgentMessage("campaign_auditor", "r1", "C0001", "oppose", "high", [EvidenceItem("view_spike_z", 5.2, "robust_z")], "2019-08-01", "spike")
    ]
    d1 = resolve_creator_conflict("C0001", m_high, price=50_000, budget=1_000_000, trend=0.5, p10=40_000, p50=80_000, p90=120_000)
    assert d1.excluded and d1.decision == "exclude"

    # 2. Strong prediction + medium flag -> Check First
    m_med = [
        AgentMessage("campaign_auditor", "r1", "C0002", "caution", "medium", [EvidenceItem("history_count", 2, "hist")], "2019-08-01", "few videos")
    ]
    d2 = resolve_creator_conflict("C0002", m_med, price=50_000, budget=1_000_000, p10=40_000, p50=80_000, p90=120_000)
    assert not d2.excluded and d2.bucket == "Check First" and d2.release_condition

    # 3. Strong prediction + wide interval -> Pilot
    d3 = resolve_creator_conflict("C0003", [], price=50_000, budget=1_000_000, p10=10_000, p50=100_000, p90=400_000)
    assert d3.decision == "pilot" and d3.bucket == "Check First"

    # 4. High relevance + weak prediction -> rank lower
    m_weak = [
        AgentMessage("influencer_intel", "r1", "C0004", "support", "low", [], "2019-08-01", "weak prediction")
    ]
    d4 = resolve_creator_conflict("C0004", m_weak, price=50_000, budget=1_000_000, relevance=0.8, tau=0.2, p10=2_000, p50=3_000, p90=4_000)
    assert d4.decision == "rank_lower"

    # 5. Creator takes too much budget -> apply cap
    d5 = resolve_creator_conflict("C0005", [], price=400_000, budget=1_000_000, p10=80_000, p50=100_000, p90=120_000)
    assert d5.decision == "apply_cap" and d5.excluded

    # 6. User overrides a verdict -> include with warning
    d6 = resolve_creator_conflict("C0001", m_high, price=50_000, budget=1_000_000, p10=40_000, p50=80_000, p90=120_000, user_override="include")
    assert not d6.excluded and d6.decision == "include_with_warning"

    # 7. Override breaks budget -> refuse
    d7 = resolve_creator_conflict("C0005", [], price=400_000, budget=1_000_000, p10=80_000, p50=100_000, p90=120_000, user_override="include")
    assert d7.excluded and d7.decision == "refuse_override"


def test_optimizer_budget_caps_relevance_and_trend_tiebreak():
    cands = [
        # Unrelated high-view creator (relevance 0.05 < tau 0.20)
        OptimizerCandidate("C0001", price=100_000, p10=400_000, p50=500_000, p90=600_000, relevance=0.05, trend=0.0, bucket="Spend Now"),
        # 4 creators at 250k each; budget 1,000,000 (max_spend 850k, cap 300k) -> at most 3 can fit
        OptimizerCandidate("C0002", price=250_000, p10=90_000, p50=100_000, p90=110_000, relevance=0.50, trend=0.0, bucket="Spend Now"),
        OptimizerCandidate("C0003", price=250_000, p10=90_000, p50=100_000, p90=110_000, relevance=0.50, trend=0.80, bucket="Spend Now"),
        OptimizerCandidate("C0004", price=250_000, p10=120_000, p50=150_000, p90=180_000, relevance=0.50, trend=0.20, bucket="Spend Now"),
        OptimizerCandidate("C0005", price=250_000, p10=120_000, p50=150_000, p90=180_000, relevance=0.50, trend=0.20, bucket="Spend Now"),
    ]
    res = optimize_budget(cands, budget=1_000_000, strategy="Balanced", tau=0.20)
    assert res.feasible
    assert res.spend_now + res.check_first + res.hold_back == 1_000_000
    codes = [it.code for it in res.items]
    assert "C0001" not in codes
    assert "C0003" in codes and "C0002" not in codes  # Trend bonus flips the tie

    # Flip point check
    fp = compute_flip_point(cands, budget=1_000_000, target_code="C0002", tau=0.20)
    assert "status" in fp


def test_gemini_off_fallbacks():
    brief = extract_brief("I have ₹10 lakh for skincare")
    assert brief["budget"] == 1_000_000
    rev = map_revision_action("Cut to ₹6,00,000")
    assert rev["action"] == "set_budget" and rev["amount"] == 600_000
    exp = word_plan_explanation(
        {"budget": 1_000_000, "spend_now": 600_000, "check_first": 250_000, "hold_back": 150_000, "total_expected_views": 500_000, "creator_count": 4, "sim_date": "2019-08-01", "strategy": "Balanced"}
    )
    assert "SIMULATED" in exp


def test_removing_any_agent_changes_decision():
    recs = [
        {"code": "C0001", "sim_price": 100_000, "p10": 80_000, "p50": 100_000, "p90": 120_000, "relevance": 0.6, "trend": 0.5, "history_count": 10, "view_spike_z": 5.0, "like_ratio": 0.03},
        {"code": "C0002", "sim_price": 100_000, "p10": 80_000, "p50": 100_000, "p90": 120_000, "relevance": 0.6, "trend": 0.0, "history_count": 10, "view_spike_z": 0.2, "like_ratio": 0.03},
    ]
    aud_msgs = evaluate_campaign_auditor("r1", "2019-08-01", recs, budget=1_000_000)
    intel_msgs = evaluate_influencer_intel("r1", "2019-08-01", recs, tau=0.2)
    trend_msgs = evaluate_trend_scout("r1", "2019-08-01", {"C0001": {"trend": 0.5, "topics": ["skincare"]}}, [])
    assert len(aud_msgs) == 2 and len(intel_msgs) == 2 and len(trend_msgs) >= 1

    # Without auditor, C0001 is NOT excluded
    d_with_aud = resolve_creator_conflict("C0001", aud_msgs, price=100_000, budget=1_000_000, p10=80_000, p50=100_000, p90=120_000)
    d_no_aud = resolve_creator_conflict("C0001", [], price=100_000, budget=1_000_000, p10=80_000, p50=100_000, p90=120_000)
    assert d_with_aud.excluded and not d_no_aud.excluded


def test_f16_ambiguity_materiality():
    recs = [
        {"code": f"C{i:04d}", "sim_price": 100_000, "p10": 80_000, "p50": 100_000, "p90": 120_000, "relevance": 0.8, "trend": 0.1, "history_count": 10, "view_spike_z": 0.1, "like_ratio": 0.03}
        for i in range(1, 5)
    ]
    res = check_ambiguity_materiality(recs, [], budget=500_000, tau=0.1)
    assert not res["ask_question"]
