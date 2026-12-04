#!/bin/sh
# Apply migrations, then hand over to the server. Safe to run on every start:
# `alembic upgrade head` does nothing when the database is already current.
set -e
echo "Applying database migrations..."
alembic upgrade head
exec "$@"
