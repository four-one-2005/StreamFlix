"""
Django Database Router:
- Escrituras siempre al nodo 'default' (postgres-primary).
- Lecturas dirigidas al nodo 'replica' (postgres-replica), salvo cuando
  resilient_read fija un override por ContextVar (ej. failover a 'default').
- No ejecuta migraciones porque el esquema es gestionado 100% por bd_clonNetflix.txt.
"""

from contextvars import ContextVar
from typing import Optional

db_read_override: ContextVar[Optional[str]] = ContextVar("db_read_override", default=None)


class PrimaryReplicaRouter:
    def db_for_read(self, model, **hints):
        override = db_read_override.get()
        return override if override else "replica"

    def db_for_write(self, model, **hints):
        return "default"

    def allow_relation(self, obj1, obj2, **hints):
        return True

    def allow_migrate(self, db, app_label, model_name=None, **hints):
        return False
