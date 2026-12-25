# Run CivicConnect locally

The backend uses Python 3.12, Django REST Framework and a real PostGIS database. The [screen demo](wireframe.html) runs separately. It never writes to the database.

## 1. Install the tools

Use a Linux terminal, or Ubuntu in WSL 2 on Windows. The commands below assume Ubuntu 24.04 and Docker Compose v2. On Windows, enable Docker Desktop integration for your WSL distribution.

Install the native GIS libraries on the machine that runs Python, even if PostgreSQL runs in Docker.

```bash
sudo apt update
sudo apt install git python3.12-venv gdal-bin libgeos-dev
git clone https://github.com/DSABARISH-D/Civic-Issue-Reporting-App.git
cd Civic-Issue-Reporting-App
python3.12 -m venv .venv
source .venv/bin/activate
python -m pip install -r requirements-dev.txt
```

If you already have a checkout, start in its root and skip the clone. In a new terminal, activate the environment again with `source .venv/bin/activate`. After pulling changes, rerun `python -m pip install -r requirements-dev.txt` and `python manage.py migrate` with the database running. Day 8 adds the overdue reminder table. Apply the migration before opening the queue.

## 2. Create local settings

Run this once. It generates a Django key and a separate database password. It refuses to overwrite an existing `.env`.

```bash
python - <<'PY'
from pathlib import Path
from secrets import token_urlsafe

with Path(".env").open("x") as output:
    for line in Path(".env.example").read_text().splitlines():
        if line in ("POSTGRES_PASSWORD=", "DJANGO_SECRET_KEY="):
            line += token_urlsafe(64)
        print(line, file=output)
PY
```

Keep `.env` private. Shell variables take precedence over the file. If port 5432 is busy, change `POSTGRES_PORT` in `.env` before starting Compose. The container still listens on 5432 internally.

## 3. Start the database and server

```bash
docker compose up -d --wait db
python manage.py migrate
python manage.py check --database default
python manage.py runserver 127.0.0.1:8000
```

Open [the health endpoint](http://127.0.0.1:8000/api/v1/health/) or run the following from a second terminal.

```bash
curl -i http://127.0.0.1:8000/api/v1/health/
```

Expect HTTP 200 and `{"status":"ok"}`. Open [the citizen website](http://127.0.0.1:8000/) in a browser. Django creates the custom user table through `accounts/migrations/0001_initial.py` and uses PostGIS for the health query.

**Existing local PostgreSQL** · You can skip Compose if you have a dedicated development database with the PostGIS extension installed. Match the five `POSTGRES_*` settings to that database. Django's test runner creates a separate database and enables PostGIS there. Use a disposable local instance with permission to do both. Never grant these test privileges to a deployed app.

**Upgrading from Day 2** · Run `python manage.py migrate` as usual. Existing officers and workers had no department field, so the migration places them in an inactive team called “Awaiting department”. Their IDs and roles stay the same. Before assigning work, set each account's `department` to its intended active team in the Django shell and save the account. Keep the holding team inactive.

## 4. Load demo data (optional)

In a second terminal, activate the virtual environment and use your local development database. The production settings disable this command.

```bash
python manage.py seed_demo
python manage.py seed_demo
```

On a fresh database either run leaves six departments, twelve categories with English and Tamil labels, one example ward, six landmarks, four accounts and three private tickets. All sample accounts have unusable passwords. The second run keeps edits and existing ticket numbers. The streetlight repair has one assignment and five timeline entries. The pothole and water leak each have one entry. No messages are sent.

Try a search from the pothole. The point takes longitude first, then latitude. The distance is in metres.

```bash
python manage.py shell <<'PY'
from django.contrib.gis.geos import Point
from issues.models import Issue

centre = Point(77.2383, 11.5052, srid=4326)
matches = Issue.objects.filter(is_public=False).nearby(centre, 50).order_by("category__slug")
print(list(matches.values_list("category__slug", flat=True)))
PY
```

Expect `['road_damage', 'streetlight']` on the sample database. The water leak is farther away. This local shell example searches the private samples. Use the [nearby API](api-design.md#locations-and-nearby-reports) for public searches.

## 5. Try an account

Run `python manage.py migrate` after updating an existing checkout. Leave mail in memory for this example. The script uses a synthetic address and an in-process Django client with CSRF checks enabled. It reads the code from the local outbox and rolls back the sample account at the end.

```bash
python manage.py shell <<'PY'
from secrets import token_urlsafe

from django.core import mail
from django.db import transaction
from django.test import Client

client = Client(enforce_csrf_checks=True, HTTP_HOST="localhost")
base = "/api/v1/"

def post(path, data):
    csrf = client.get(base + "auth/csrf/").json()["csrfToken"]
    return client.post(base + path, data, content_type="application/json", HTTP_X_CSRFTOKEN=csrf)

with transaction.atomic():
    email = "signup-demo@example.test"
    password = token_urlsafe(24)
    assert post("auth/register/", {"email": email}).status_code == 202
    code = mail.outbox[-1].body.splitlines()[-1]
    assert post("auth/verify-email/", {"token": code, "password": password}).status_code == 201
    assert post("auth/login/", {"email": email, "password": password}).status_code == 200
    print(client.get(base + "profile/").json()["role"])
    assert post("auth/logout/", {}).status_code == 204
    transaction.set_rollback(True)
PY
```

Expect `citizen`. To test with an API client instead, stop the development server and run `CIVIC_LOCAL_MAIL=1 python manage.py runserver 127.0.0.1:8000`. This development option saves messages under `.local-mail/`, which Git ignores. Keep the files private and remove them after testing. Use synthetic addresses only. Restart without the flag to return to in-memory mail.

To try staff invitations, run `python manage.py createsuperuser` with a new test address and enter a local password at the prompt. Sign in, load `GET /api/v1/departments/` and use the selected ID in `POST /api/v1/staff/`. Follow the [account API](api-design.md#accounts-and-reference-data) for CSRF headers, required fields and request limits.

## 6. File and track a report

Run `python manage.py seed_demo` to load example categories. With the server running, try `curl http://127.0.0.1:8000/api/v1/categories/`. Choose a slug from the results. Use a signed-in citizen account and the [submission example](api-design.md#submit-a-report) to send a synthetic draft. Keep the same UUID when retrying. Open the path in the response's `Location` header with that citizen's session to see the current details.

Photos are optional. The local server writes re-encoded copies under `media/reports/`, which Git ignores. Set `CIVIC_PRIVATE_MEDIA` to an absolute directory to change the storage root. Keep this directory outside public web roots and never map it to a static URL. Use the authenticated image paths in the report details. Each request checks ownership.

To try the full flow without keeping any new records or uploads, run the focused tests. They use a separate database, temporary storage and synthetic images.

```bash
python -m pytest -q tests/test_reports.py tests/test_photos.py
```

## 7. Try the map

With the local server running, add the optional map examples from a second terminal.

```bash
python manage.py seed_demo --map
curl 'http://127.0.0.1:8000/api/v1/issues/nearby/?latitude=11.506&longitude=77.238&radius_m=500'
```

This adds eight synthetic public reports. It keeps the three original tickets private. Repeating the command preserves edits. On a fresh demo the query finds two road reports and one traffic report in two groups.

1. Open [the map](http://127.0.0.1:8000/map/). The fictional street plan and address directory work locally without a provider key. The map works without signing in.
2. Search for `Station Road` and select the bus stand. Choose a radius of 500 m and select **Road damage**. The marker should show two reports. Open the list below the map for a text view.
3. Drag the pin or type `11.5052` and `77.2383` and choose **Move pin**. Check for **Demo Central**. Use **Copy coordinates** for the latitude and longitude in the [report example](api-design.md#submit-a-report). Moving the pin alone creates no ticket.
4. Try `0` for both values. The point is outside the demo ward and can still be submitted for municipal review.

Keep GPS off for manual testing or use a simulated location in browser developer tools. **Use my location** requests one reading and requires localhost or HTTPS. The browser checks the precise pin with CivicConnect and rounds the centre for nearby searches. The automated checks below simulate GPS and denied permission.

## 8. Try the staff queue

Use a local development database. The optional queue data adds a Roads officer, two field workers and a private overdue report to the usual samples. The accounts start without passwords. Choose different local passwords at the prompts. Repeating the seed keeps passwords, deadlines and assignments intact.

```bash
python manage.py seed_demo --queue
python manage.py changepassword municipal_admin@example.test
python manage.py changepassword roads-officer@example.test
python manage.py changepassword roads-worker@example.test
python manage.py remind_overdue
python manage.py remind_overdue
```

On a fresh demo, the first run adds one reminder for the administrator and the second adds zero. Run the command again after assigning work to flag overdue jobs for the assigned worker and department officers. It is idempotent and escalates at 24 and 72 hours overdue; see [notifications](notifications.md). Resident status email is queued in a database outbox and delivered by `python manage.py send_notifications`; it stays off until an HTTPS email provider is configured there.

Open [the staff queue](http://127.0.0.1:8000/queue/) with Django running. Sign out between roles.

1. As `municipal_admin@example.test`, open **Overdue**. Select **Faded crossing by the market**. It is already under review. Confirm the suggested Roads team with **Save route**. For a newly submitted report, also use **Start review**.
2. As `roads-officer@example.test`, select the crossing and choose **Verify report**. Select Anu and **Save assignment**.
3. As `roads-worker@example.test`, open the crossing in **My assignments** and choose **Start work**. Enter “Repainted the crossing” and attach a synthetic PNG, JPEG or WebP image. Choose **Submit repair**. Open **After photo 1** in **Ticket history**.
4. To test a second visit, sign in as the administrator. Find the crossing under **All tickets**, select **Reopen repair**, give a reason and choose **Return to review**. The first photo stays in the history. Anu loses access until assigned again.

To try confirmation instead of step 4, set a local password with `python manage.py changepassword citizen@example.test`. Sign in on the [citizen account page](http://127.0.0.1:8000/account/) as the demo reporter. Open **My reports**, select the crossing, then confirm and rate the repair.

Repair photos use the same private storage root as report photos, under `media/repairs/` by default. To exercise two repair attempts, access checks and concurrent edits with temporary images, run `python -m pytest -q tests/test_repairs.py`.

For a repeatable run without setting demo passwords, use the optional browser tests below. They generate temporary credentials in a test database. No staff invitation or external message is sent.

## 9. Try the citizen website

Load all synthetic examples and set a local password for the resident. The password stays in your local database.

```bash
python manage.py seed_demo --map --queue
python manage.py changepassword citizen@example.test
```

1. Open [the home page](http://127.0.0.1:8000/) and choose **Sign in**. Use `citizen@example.test` and the password you just set.
2. Open **Report an issue**, then **Choose on map**. Search for `Station Road`, select the bus stand and choose **Report an issue here**. The private form receives the coordinates and landmark.
3. Choose a category, add synthetic text and optionally attach up to three synthetic images. Choose **Review report**. Try **Edit report**, review again, then choose **Submit report**. Check the ticket, photo and first timeline entry. If the response is lost, retry in the same tab without editing or reloading. The form reuses its draft key.
4. Open **My reports** and **Updates**. Mark an update read. Another citizen cannot open this ticket, photo or update.
5. Choose **தமிழ்** and repeat at a phone-sized browser window. The preferred language can be saved under **Account**.
6. Read **Help** and **Privacy**. The public map shows only approximate grouped samples. Precise locations, descriptions and photos remain behind session access checks.

Registration and password recovery use the local mail setup from [step 5](#5-try-an-account). No external message is sent. The Day 12 milestone will add installability and offline drafts.

### Optional category suggestions

The normal installation works without PyTorch. To try the [synthetic model](category-model.md) on Linux or WSL with Python 3.12 on x86-64, stop the local server and run these commands from the project root in the active environment.

```bash
python -m pip install -r requirements-ml.txt
python -m pip check
python -m ai_engine.train
python -m pytest -q tests/ml_category.py
CIVIC_CATEGORY_MODEL="$PWD/ai_engine/model_weights/demo-cnn-v1.pt" OMP_NUM_THREADS=1 python manage.py runserver
```

The command generates labelled drawings under `dataset/illustrations-v1/` and writes a checkpoint and metrics under `ai_engine/model_weights/`. Use only a locally generated checkpoint. Keep both directories out of Git and outside any public file server.

1. Sign in as the demo resident and open **Report an issue**. Attach `dataset/illustrations-v1/validation/streetlight/000.png`.
2. Choose **Suggest category**. The first image goes to the local server only when requested. Choose **Use suggestion** and check that **Streetlight failure** is selected. Change the category and confirm that **Review report** shows your final choice.
3. To return to manual entry, stop the server and run `python manage.py runserver` with `CIVIC_CATEGORY_MODEL` unset or blank. Try submitting with manual coordinates and no photo.

## 10. Run the checks

Run these with the database up and the virtual environment active.

```bash
python -m pip check
python manage.py makemigrations --check --dry-run
python manage.py migrate --check
python -m pytest -q
ruff check .
ruff format --check .
```

The optional browser tests start a local server with a separate test database. They cover the citizen report flow, keyboard access, a 320 px Tamil layout, category correction and fallback, map and GPS failures, staff routing, repairs and stale edits. The browser checks use a fixed suggestion. The separate PyTorch tests above train, reload and call the real model through the API.

```bash
python -m pip install playwright
python -m playwright install chromium --only-shell
python -m pytest -q tests/browser_citizen.py tests/browser_map.py tests/browser_queue.py
```

If you already have Chromium, skip the browser download and set `CHROMIUM_PATH` to its executable path.

To check recovery, leave the web server running. Only stop the local demo database.

```bash
docker compose stop db
curl -i http://127.0.0.1:8000/api/v1/health/
docker compose up -d --wait db
curl -i http://127.0.0.1:8000/api/v1/health/
```

The first request should return 503 with code `not_ready`. The second should return 200 without a server restart. Match the `X-Request-ID` response header to a log line to find the request duration and status.

Press Ctrl+C to stop Django. `docker compose down` stops the local database and keeps its named volume. The database uses the password from the first time the volume was created. Editing the password in `.env` alone will not change it in an existing database.

## Production settings

The WSGI entry point defaults to `config.settings.production`. Management commands default to `config.settings.development`. Production reads environment variables directly. Supply a fresh random `DJANGO_SECRET_KEY` of at least 50 characters, explicit comma-separated `DJANGO_ALLOWED_HOSTS`, and independent database credentials. Use the database hostname on its TLS certificate and configure a trusted CA through `PGSSLROOTCERT` if needed.

Run `python manage.py check --deploy --settings=config.settings.production` with those values before deployment. HTTPS redirects and secure cookies are enabled. The HSTS policy covers the current host only, so Django reports W005 and W021. Review subdomain coverage and preload with the domain owner before release.

Run `python manage.py collectstatic --noinput --settings=config.settings.production` to prepare the citizen, map and queue assets. Serve only the collected `staticfiles/` directory at `/static/` on the same origin. Grant the static server read access to those assets. Keep private media separate. Exclude request bodies and query strings from proxy logs. The bundled map and directory are for the fictional town only.

Rate limits use the server's `REMOTE_ADDR`. Configure the trusted HTTP server to supply the correct client address behind a proxy. The app ignores forwarded IP headers. Production mail stays in memory. External delivery needs approval and configuration before real users can receive codes.

Before deployment, configure persistent private storage shared by the application workers and limit request bodies to 16 MiB at the proxy. Include photo files in backup and restore checks. The local directory on a disposable server cannot provide durable storage.

## Offline drafts and installable app

CivicConnect is installable (manifest, icons, service worker). The service
worker caches only static assets and a generic offline page — never API,
account or report data.

While writing a report, the form autosaves a draft on this device under
your account. Reopening the report page restores it (photos must be
re-attached; file inputs cannot be restored). If you submit while offline,
the report is queued and sent automatically when the connection returns,
reusing the same idempotency key so it can never be submitted twice.
Drafts expire after 7 days, can be discarded from the report page, and are
cleared on logout so a shared device never shows another resident's draft.
