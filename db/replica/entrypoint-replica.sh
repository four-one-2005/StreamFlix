#!/bin/bash
set -e

PGDATA="${PGDATA:-/var/lib/postgresql/data}"
PRIMARY_HOST="${POSTGRES_PRIMARY_HOST:-postgres-primary}"
PRIMARY_PORT="${POSTGRES_PRIMARY_PORT:-5432}"
REP_USER="${POSTGRES_REPLICATOR_USER:-replicator}"
REP_PASS="${POSTGRES_REPLICATOR_PASSWORD:-replicator_secret_pass}"

if [ ! -s "$PGDATA/PG_VERSION" ]; then
    echo "[Replica] Esperando a que $PRIMARY_HOST:$PRIMARY_PORT esté listo..."
    until pg_isready -h "$PRIMARY_HOST" -p "$PRIMARY_PORT" -U "$REP_USER"; do
        sleep 2
    done

    echo "[Replica] Ejecutando pg_basebackup desde $PRIMARY_HOST..."
    rm -rf "${PGDATA:?}"/*
    export PGPASSWORD="$REP_PASS"
    pg_basebackup -h "$PRIMARY_HOST" -p "$PRIMARY_PORT" -U "$REP_USER" -D "$PGDATA" -Fp -Xs -P -R
    unset PGPASSWORD

    chown -R postgres:postgres "$PGDATA"
    chmod 700 "$PGDATA"
    echo "[Replica] Basebackup completado. Iniciando en modo Hot Standby..."
else
    echo "[Replica] Datos existentes detectados. Iniciando en modo Hot Standby..."
    chown -R postgres:postgres "$PGDATA"
    chmod 700 "$PGDATA"
fi

exec docker-entrypoint.sh postgres -c hot_standby=on
