#!/bin/bash
set -e

echo "[Primary] Configurando replicación streaming..."

cat >> "$PGDATA/postgresql.conf" <<EOF
listen_addresses = '*'
wal_level = replica
max_wal_senders = 10
max_replication_slots = 10
wal_keep_size = 64MB
hot_standby = on
EOF

echo "host replication ${POSTGRES_REPLICATOR_USER:-replicator} 0.0.0.0/0 scram-sha-256" >> "$PGDATA/pg_hba.conf"

psql -v ON_ERROR_STOP=1 --username "$POSTGRES_USER" --dbname "$POSTGRES_DB" <<-EOSQL
    DO \$\$
    BEGIN
        IF NOT EXISTS (SELECT FROM pg_catalog.pg_roles WHERE rolname = '${POSTGRES_REPLICATOR_USER:-replicator}') THEN
            CREATE ROLE ${POSTGRES_REPLICATOR_USER:-replicator} WITH REPLICATION LOGIN PASSWORD '${POSTGRES_REPLICATOR_PASSWORD:-replicator_secret_pass}';
        END IF;
    END
    \$\$;
EOSQL

echo "[Primary] Replicación configurada correctamente."
