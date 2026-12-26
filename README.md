# CivicConnect

A resident spots a pothole near a bus stop. They pin the location, describe the damage and get a ticket. The roads team can use that same ticket to assign a repair, share a photo and ask the resident to confirm the fix.

CivicConnect is a student project for a simulated municipality. No reports go to a real council or emergency service.

![Design preview of the same streetlight repair in the municipal queue and on a phone](docs/screens.svg)

## Run the backend

Follow the [local setup guide](docs/local-setup.md) for Linux or Windows with WSL. It covers Python 3.12, Django REST Framework, PostgreSQL with PostGIS, and the test suite.

The first endpoint is `GET /api/v1/health/`. It returns 200 when a PostGIS query succeeds and 503 if the database or extension is unavailable. The server creates a request ID for each call.

Try [registration and login](docs/local-setup.md#5-try-an-account) with a synthetic email address. The [account API](docs/api-design.md#accounts-and-reference-data) uses browser sessions. Verification and recovery messages stay on your machine.

A signed-in citizen can [file a report](docs/api-design.md#submit-a-report) with coordinates and up to three private photos. Reuse the same draft key to recover a lost receipt. The owner can [track the ticket](docs/api-design.md#reports-and-tracking) and view its photos and history.

## Try the citizen website

Run the server and open [CivicConnect locally](http://127.0.0.1:8000/). The responsive English and Tamil pages connect account access, map location selection, reporting, private tracking, in-app updates, repair confirmation, help and privacy guidance. Follow the [resident demo](docs/local-setup.md#9-try-the-citizen-website) with synthetic data.

After migrating a local development database, run `python manage.py seed_demo` to add three private sample reports. Try the [50-metre search](docs/local-setup.md#4-load-demo-data-optional) to find the pothole and the nearby streetlight. You can repeat the command without duplicating tickets or resetting edits.

To [try the map](docs/local-setup.md#7-try-the-map), run `python manage.py seed_demo --map` and open [the local map](http://127.0.0.1:8000/map/). Search a fictional street, drag the pin or type coordinates. GPS is optional. The map groups approved reports at approximate locations. New reports stay private and the server checks which ward covers the pin.

## Try the staff queue

Follow the [local demo steps](docs/local-setup.md#8-try-the-staff-queue) to load a fictional Roads team, set local passwords and open [the repair queue](http://127.0.0.1:8000/queue/). Route an overdue report as a municipal administrator, verify and assign it as a department officer, then sign in as the worker to start work and submit a repair photo.

The reporter can use the [repair API](docs/api-design.md#repairs-and-feedback) to check the photo, confirm the fix, rate it or ask for another visit. Each repair keeps its own note and photos in the ticket history.

## Try the design

Open [docs/wireframe.html](docs/wireframe.html) from a local copy in any modern browser. From GitHub, download the file first. Edit the sample report, review it and follow the ticket. Change the window width to try the phone layout. Reload to reset the demo.

## Try a category suggestion

The [optional CPU demo](docs/local-setup.md#optional-category-suggestions) trains a small PyTorch model on original drawings of four issue types. A resident can request a suggestion, change it or skip it. The [evaluation](docs/category-model.md) covers synthetic illustrations only. No model or training data is included in the checkout.

**Progress** · Roadmap Days 1–13 are complete: duplicate and urgency suggestions for staff, plus an installable app with offline report drafts. Notifications and analytics are done (in-app updates, an email outbox with retries, overdue escalation, and scoped ward/department summaries with CSV export — see [docs/notifications.md](docs/notifications.md) and [docs/analytics.md](docs/analytics.md)); security hardening is done (strict CSP/headers, rate limits, upload caps, dependency audit — see [docs/security.md](docs/security.md)); performance/backup and Docker/CI are done (production image, Render blueprint, GitHub Actions with PostGIS — see [docs/deployment.md](docs/deployment.md)); deployment to free Render + Neon is next.

## Design notes

| Question | Guide |
| --- | --- |
| Who can see or change a report? | [Requirements and roles](docs/requirements.md) |
| What happens after someone submits it? | [Workflows and screens](docs/user-workflows.md) |
| Where does the Python code belong? | [Architecture](docs/architecture.md) |
| What do we store and how do the records connect? | [Database design](docs/database-design.md) |
| How will the website and mobile app talk to the server? | [REST API](docs/api-design.md) |
| How do teams receive work? | [Staff queue and routing](docs/api-design.md#staff-queue-and-routing) |

The responsive website and installable web app will share one Django backend. PostgreSQL with PostGIS handles location queries. A resident can submit a report without a model, camera or GPS permission.
