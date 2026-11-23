#!/bin/sh
# Backup of everything users made (database, uploads, exports) into deploy/backups/, keeping the last 14.
# Run it from this folder, e.g. every night with cron:  0 3 * * *  cd /opt/planco/deploy && ./backup.sh
set -e
cd "$(dirname "$0")"
mkdir -p backups
# a consistent copy of the database first (safe while the app is running), then the whole data volume
docker compose exec -T app python -c "import sqlite3; s = sqlite3.connect('/data/app.db'); d = sqlite3.connect('/data/app-backup.db'); s.backup(d); d.close(); s.close()"
docker run --rm -v planco-data:/data:ro -v "$PWD/backups":/backups alpine tar czf "/backups/planco-$(date +%Y-%m-%d).tgz" -C /data .
ls -1t backups/planco-*.tgz | tail -n +15 | xargs -r rm --
echo "backup written: backups/planco-$(date +%Y-%m-%d).tgz"
