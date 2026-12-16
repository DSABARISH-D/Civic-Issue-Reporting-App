from django.core import signing

from .models import AIAnalysis


def salt(user_id, photo):
    # A hint applies only to this resident and the original first photo.
    return f"civic.category.{user_id}.{photo.original_checksum}"


def sign_hint(user, photo, suggestion):
    return signing.dumps(suggestion, salt=salt(user.pk, photo))


def record_choice(issue, photo, hint):
    try:
        result = signing.loads(
            hint, salt=salt(issue.reported_by_id, photo), max_age=3600
        )
    except signing.BadSignature:
        return

    category = result["category"]
    decision = AIAnalysis.Decision.ACCEPTED
    if category != issue.category.slug:
        decision = AIAnalysis.Decision.REJECTED
    AIAnalysis.objects.create(
        issue=issue,
        task=AIAnalysis.Task.CATEGORY,
        model_version=result["model_version"],
        suggestion={"category": category},
        confidence=result["confidence"],
        decision=decision,
    )
