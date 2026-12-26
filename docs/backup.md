# Backup and restore (Render free + Neon free)

Neon free keeps point-in-time history for a short window, but that is not
a backup you control. Take your own `pg_dump` regularly (weekly is fine
for a demo; daily if real reports arrive).

## Backup

1. In Neon, copy the connection string for the production database.
2. Run locally (never commit the URL):

   ```bash
   DATABASE_URL='postgres://...' scripts/backup.sh
   ```

3. Store the `.dump` file outside this machine (cloud drive or object
   storage). Uploaded photos are NOT in the database and are not backed
   up by this — on Render free they already vanish on restart, which is
   a known free-tier limit until external object storage is added.

## Restore rehearsal (do this before you need it)

1. Create a throwaway Neon branch/database.
2. Restore into it:

   ```bash
   DATABASE_URL='postgres://...branch...' scripts/restore.sh backups/civicconnect-YYYYMMDD-HHMMSS.dump
   ```

3. Point a local checkout at that database, run
   `python manage.py migrate --check`, start the server and confirm
   `/api/v1/health/` returns ok and a known ticket is present.
4. Delete the throwaway branch.

## Real restore

Restore into a fresh database as above, verify, then update
`DATABASE_URL` on Render and redeploy. Never restore over production
without a fresh backup of the current state first.
