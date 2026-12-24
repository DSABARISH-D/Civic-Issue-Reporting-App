"""Explainable urgency suggestions for staff review.

The scoring function is pure Python so it can be unit-tested without a
database. ``suggest_for_issue`` is the only database-aware part and only
reads counts. A suggestion never changes a report: an administrator still
sets the priority through the existing audited priority action, and that
action records whether the suggestion was accepted or overridden.
"""

import math
from dataclasses import dataclass

# Relative danger of each seeded category, from 0.0 to 1.0. Unknown
# categories get a neutral-low risk so a new category never jumps the queue
# on its name alone; staff can still raise its priority manually.
CATEGORY_RISK = {
    "electrical_hazard": 1.0,
    "sewage": 0.85,
    "fallen_tree": 0.85,
    "traffic": 0.80,
    "drainage": 0.75,
    "water_leakage": 0.70,
    "road_damage": 0.65,
    "pollution": 0.60,
    "streetlight": 0.55,
    "garbage": 0.45,
    "public_property": 0.35,
    "other": 0.30,
}
DEFAULT_CATEGORY_RISK = 0.30

# Points available to each factor; they sum to 100. Category risk carries
# the most weight so a serious hazard scores high even with no votes, while
# votes, age and duplicate reports can only corroborate, never dominate.
MAX_POINTS = {
    "category_risk": 45,
    "overdue": 20,
    "votes": 15,
    "age": 10,
    "duplicates": 10,
}

# Minimum score for each suggested priority.
THRESHOLDS = (("critical", 65), ("high", 40), ("medium", 20))


@dataclass(frozen=True)
class UrgencyScore:
    score: int  # 0..100
    suggested_priority: str  # low, medium, high or critical
    factors: tuple  # dicts: factor, points, max_points, detail
    reasons: tuple  # plain-language lines for the queue UI


def _factor(name, points, detail):
    return {
        "factor": name,
        "points": round(points, 1),
        "max_points": MAX_POINTS[name],
        "detail": detail,
    }


def score_urgency(
    *,
    category_slug,
    vote_count=0,
    duplicate_count=0,
    age_days=0.0,
    overdue_days=None,
    due_in_hours=None,
):
    """Score one open report and explain the result in plain words.

    ``overdue_days`` is how long ago the deadline passed, or ``None`` when
    the report is not overdue. ``due_in_hours`` is the time left until the
    deadline when it has not passed yet.
    """
    vote_count = max(0, int(vote_count))
    duplicate_count = max(0, int(duplicate_count))
    age_days = max(0.0, float(age_days))

    risk = CATEGORY_RISK.get(category_slug, DEFAULT_CATEGORY_RISK)
    category_points = MAX_POINTS["category_risk"] * risk

    if overdue_days is not None and overdue_days >= 0:
        # Half the points as soon as the deadline passes, the rest over a
        # week, so a long-overdue report keeps rising.
        overdue_points = 10 + 10 * min(float(overdue_days), 7) / 7
        overdue_detail = (
            "Deadline passed today"
            if overdue_days < 1
            else f"Overdue by {overdue_days:.0f} day(s)"
        )
    elif due_in_hours is not None and 0 <= due_in_hours <= 24:
        overdue_points = 5.0
        overdue_detail = "Deadline within 24 hours"
    else:
        overdue_points = 0.0
        overdue_detail = "Not overdue"

    # Logarithmic: the first few votes matter most, capped at 7+ votes.
    vote_points = min(
        MAX_POINTS["votes"], 5 * math.log2(1 + vote_count)
    )
    # Age rises steadily for two weeks, then stops so old low-risk reports
    # do not eventually outrank fresh hazards on age alone.
    age_points = MAX_POINTS["age"] * min(age_days, 14) / 14
    # Linked duplicate reports are independent corroboration of the same
    # problem; two or more earn the full points.
    duplicate_points = min(MAX_POINTS["duplicates"], 5 * duplicate_count)

    factors = (
        _factor(
            "category_risk",
            category_points,
            f"Category risk {risk:.0%} for {category_slug or 'unknown'}",
        ),
        _factor("overdue", overdue_points, overdue_detail),
        _factor("votes", vote_points, f"{vote_count} resident vote(s)"),
        _factor("age", age_points, f"Open for {age_days:.0f} day(s)"),
        _factor(
            "duplicates",
            duplicate_points,
            f"{duplicate_count} linked duplicate report(s)",
        ),
    )
    score = round(min(100.0, sum(f["points"] for f in factors)))

    suggested = "low"
    for priority, minimum in THRESHOLDS:
        if score >= minimum:
            suggested = priority
            break

    reasons = []
    if risk >= 0.8:
        reasons.append("High-risk category")
    elif risk >= 0.6:
        reasons.append("Moderate-risk category")
    if overdue_points >= 10:
        reasons.append(overdue_detail)
    elif overdue_points:
        reasons.append("Deadline within 24 hours")
    if vote_count >= 7:
        reasons.append(f"Strong resident support ({vote_count} votes)")
    elif vote_count >= 3:
        reasons.append(f"Several residents voted ({vote_count} votes)")
    if age_days >= 7:
        reasons.append(f"Waiting {age_days:.0f} days")
    if duplicate_count:
        reasons.append(
            f"{duplicate_count} duplicate report(s) linked to this one"
        )
    if not reasons:
        reasons.append("No urgency signals beyond the category")

    return UrgencyScore(
        score=score,
        suggested_priority=suggested,
        factors=factors,
        reasons=tuple(reasons),
    )


def suggest_for_issue(issue, *, now=None):
    """Return the urgency suggestion payload for one report (read-only)."""
    from django.utils import timezone

    from .models import OPEN_STATUSES

    now = now or timezone.now()
    vote_count = issue.votes.count()
    duplicate_count = issue.duplicates.count()
    age_days = max(0.0, (now - issue.created_at).total_seconds() / 86400)
    overdue_days = None
    due_in_hours = None
    if issue.due_at is not None:
        delta_hours = (issue.due_at - now).total_seconds() / 3600
        if delta_hours < 0:
            overdue_days = -delta_hours / 24
        else:
            due_in_hours = delta_hours

    result = score_urgency(
        category_slug=issue.category.slug,
        vote_count=vote_count,
        duplicate_count=duplicate_count,
        age_days=age_days,
        overdue_days=overdue_days,
        due_in_hours=due_in_hours,
    )
    applicable = issue.status in OPEN_STATUSES
    return {
        "issue_id": str(issue.pk),
        "ticket_number": issue.ticket_number,
        "applicable": applicable,
        "current_priority": issue.priority,
        "suggested_priority": result.suggested_priority if applicable else None,
        "score": result.score,
        "differs_from_current": bool(
            applicable and result.suggested_priority != issue.priority
        ),
        "reasons": list(result.reasons),
        "factors": list(result.factors),
        "inputs": {
            "category": issue.category.slug,
            "votes": vote_count,
            "duplicate_reports": duplicate_count,
            "age_days": round(age_days, 1),
            "overdue": overdue_days is not None,
        },
    }
