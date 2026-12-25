# Notifications

Residents get an in-app update for every public status change on their
report. Email copies are optional and off until a provider is
configured; in-app updates always work.

## How email delivery works

Email uses a durable database outbox, not fire-and-forget sending:

1. When a report is submitted or its status changes, an in-app
   notification and (if enabled) an email notification row are created
   in the same transaction as the status event. A mail outage can
   never fail a submission or a staff action, and a crash cannot lose
   the notification.
2. `python manage.py send_notifications` delivers due email rows.
   Run it on a schedule (cron, or an external scheduler hitting a
   management command on the host). It is safe to run twice at once:
   rows are claimed with a five-minute lock and `SKIP LOCKED`.
3. Failures retry with exponential backoff (1, 2, 4, … minutes, capped
   at one hour). After `CIVIC_NOTIFICATION_MAX_ATTEMPTS` attempts
   (default 5) the row is marked `failed` instead of retrying
   forever. Only the exception class name is stored, never provider
   responses or message content.
4. Delivery is at-least-once. Each message carries an idempotency key
   (the notification ID), so a provider that honours idempotency keys
   can drop a duplicate after a worker crash.

Email content is minimal: ticket number, new status and the public
note. Report text, address and photos are never emailed; they stay
behind the signed-in site.

## Configuring a provider

The free Render tier blocks outbound SMTP, so mail goes through an
HTTPS email API (Resend-style JSON: `from`, `to`, `subject`, `text`).
Set these in the host environment, never in Git:

| Variable | Meaning |
| --- | --- |
| `CIVIC_EMAIL_NOTIFICATIONS=1` | Queue email copies of status updates |
| `CIVIC_EMAIL_API_URL` | Provider send endpoint, must be HTTPS |
| `CIVIC_EMAIL_API_KEY` | Provider API key |
| `CIVIC_FROM_EMAIL` | Verified sender address |
| `CIVIC_SITE_URL` | Public site URL used for the tracking link |

Setting `CIVIC_EMAIL_API_URL` also routes account verification and
password-reset mail through the same API, which production needs for
the same SMTP reason. Without these variables, mail stays in memory
(local development) and only in-app notifications are queued.

## Overdue reminders and escalation

`python manage.py remind_overdue` flags open tickets past their
deadline in the responsible staff queues. It is idempotent — running
it again creates no duplicates for the same deadline and level — so
any schedule works; hourly is a sensible default.

| Level | When | Flagged for |
| --- | --- | --- |
| 1 | Deadline passed | Assigned worker + department officers, or administrators if unassigned |
| 2 | 24 hours overdue | Level 1 plus administrators |
| 3 | 72 hours overdue | Level 2 plus department officers even if unassigned |

Each new reminder writes an audit entry (`overdue_reminder`, or
`overdue_escalation` above level 1). Escalation only widens who sees
the flag. It never changes priority, status or assignment by itself;
staff decide what to do, as with the duplicate and urgency
suggestions.
