from django.core.management.base import BaseCommand, CommandError

from notifications.delivery import deliver_pending


class Command(BaseCommand):
    help = (
        "Deliver queued notification email from the outbox. "
        "Run on a schedule (cron or an external scheduler); safe to run "
        "more than once at the same time."
    )

    def add_arguments(self, parser):
        parser.add_argument("--limit", type=int, default=50)

    def handle(self, *args, **options):
        limit = options["limit"]
        if not 1 <= limit <= 500:
            raise CommandError("--limit must be between 1 and 500.")
        counts = deliver_pending(limit=limit)
        self.stdout.write(
            "Notification email: "
            f"claimed={counts['claimed']} sent={counts['sent']} "
            f"retried={counts['retried']} failed={counts['failed']}"
        )
