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

If you already have a checkout, start in its root and skip the clone. In a new terminal, activate the environment again with `source .venv/bin/activate`.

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

Expect HTTP 200 and `{"status":"ok"}`. The root URL has no page yet. Django creates the custom user table through `accounts/migrations/0001_initial.py` and uses PostGIS for the health query.

**Existing local PostgreSQL** · You can skip Compose if you have a dedicated development database with the PostGIS extension installed. Match the five `POSTGRES_*` settings to that database. Django's test runner creates a separate database and enables PostGIS there. Use a disposable local instance with permission to do both. Never grant these test privileges to a deployed app.

**Upgrading from Day 2** · Run `python manage.py migrate` as usual. Existing officers and workers had no department field, so the migration places them in an inactive team called “Awaiting department”. Their IDs and roles stay the same. Before assigning work, set each account's `department` to its intended active team in the Django shell and save the account. Keep the holding team inactive.

## 4. Load demo data (optional)

In a second terminal, activate the virtual environment and use your local development database. The production settings disable this command.

```bash
python manage.py seed_demo
python manage.py seed_demo
```

On a fresh database either run leaves six departments, twelve categories with English and Tamil labels, one example ward, four accounts and three private tickets. All sample accounts have unusable passwords. The second run keeps edits and existing ticket numbers. The streetlight repair has one assignment and five timeline entries. The pothole and water leak each have one entry. No messages are sent.

Try a search from the pothole. The point takes longitude first, then latitude. The distance is in metres.

```bash
python manage.py shell <<'PY'
from django.contrib.gis.geos import Point
from issues.models import Issue

centre = Point(77.2383, 11.5052, srid=4326)
matches = Issue.objects.nearby(centre, 50).order_by("category__slug")
print(list(matches.values_list("category__slug", flat=True)))
PY
```

Expect `['road_damage', 'streetlight']` on the sample database. The water leak is farther away. This shell example queries all reports. For a public search, filter for approved records first and return only redacted fields.

## 5. Run the checks

Run these with the database up and the virtual environment active.

```bash
python -m pip check
python manage.py makemigrations --check --dry-run
python manage.py migrate --check
python -m pytest -q
ruff check .
ruff format --check .
```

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

Run `python manage.py check --deploy --settings=config.settings.production` with those values before deployment. HTTPS redirects and secure cookies are enabled. The HSTS policy covers the current host only, so Django reports W005 and W021. Review subdomain coverage and preload with the domain owner before release. Email stays in memory until a delivery service is configured.
