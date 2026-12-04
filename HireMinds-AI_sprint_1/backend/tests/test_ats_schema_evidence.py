"""V8 follow-up: the ATS response must carry requirement-level evidence, not drop it."""
from datetime import datetime, timezone

from app.schemas.ats import AtsBreakdown


def _base():
    return dict(components=[], component_scores={}, effective_weights={}, weight_coverage=1.0,
                renormalized=False, formula="f", disclaimer="d", limitations=[], scoring_version="v",
                computed_at=datetime.now(timezone.utc), data_verification="x", status="scored", confidence="high")


def test_requirement_evidence_survives_serialisation():
    body = AtsBreakdown(**_base(), requirement_matches={"items": [{"requirement": "Python"}]},
                        section_comparison=[{"section": "skills"}]).model_dump()
    assert body["requirement_matches"]["items"][0]["requirement"] == "Python"
    assert body["section_comparison"] == [{"section": "skills"}]


def test_scores_stored_before_v5_still_validate():
    body = AtsBreakdown(**_base()).model_dump()
    assert body["requirement_matches"] is None and body["section_comparison"] is None
