#!/bin/sh

# Run migrations only if RUN_MIGRATIONS is set to "true"
if [ "$RUN_MIGRATIONS" = "true" ]; then
    echo "Running database migrations..."
    python manage.py migrate --no-input || { echo "Migrations failed, aborting startup"; exit 1; }
    echo "Syncing dbaccess table allow-list..."
    python manage.py dbaccess_sync_tables || { echo "dbaccess table sync failed, aborting startup"; exit 1; }
fi

exec "$@"
