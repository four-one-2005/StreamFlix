"""
Utilidades de resiliencia para StreamFlix:
- Middleware X-Served-By / X-Service-Name
- Cliente Redis con timeouts cortos (fail-fast)
- Lectura resiliente con failover: postgres-replica -> postgres-primary -> redis-cache (modo degradado)
- Circuit Breaker (CLOSED / OPEN / HALF_OPEN) para comunicación entre microservicios
- Health Check detallado del nodo y dependencias
"""

import json
import logging
import os
import socket
import threading
import time
from typing import Any, Callable, Optional, Tuple

import redis
from django.db import DatabaseError, InterfaceError, OperationalError, connections
from rest_framework import status
from rest_framework.response import Response

from common.db_router import db_read_override

logger = logging.getLogger("streamflix.resilience")

NODE_ID = os.environ.get("NODE_ID", "unknown-node")
SERVICE_NAME = os.environ.get("SERVICE_NAME", "unknown-service")
REDIS_HOST = os.environ.get("REDIS_HOST", "redis")
REDIS_PORT = int(os.environ.get("REDIS_PORT", "6379"))
DB_PROBE_TIMEOUT = float(os.environ.get("DB_PROBE_TIMEOUT", "0.25"))
DB_FAIL_FAST_TTL = float(os.environ.get("DB_FAIL_FAST_TTL", "2.0"))
REDIS_FAIL_FAST_TTL = float(os.environ.get("REDIS_FAIL_FAST_TTL", "2.0"))

_redis_client: Optional[redis.Redis] = None
_state_lock = threading.Lock()
_db_down_until: dict[str, float] = {}
_redis_down_until: float = 0.0


def _is_db_in_cooldown(alias: str) -> bool:
    with _state_lock:
        return time.monotonic() < _db_down_until.get(alias, 0.0)


def _mark_db_down(alias: str) -> None:
    with _state_lock:
        _db_down_until[alias] = time.monotonic() + DB_FAIL_FAST_TTL


def _mark_db_up(alias: str) -> None:
    with _state_lock:
        _db_down_until.pop(alias, None)


def _is_redis_in_cooldown() -> bool:
    with _state_lock:
        return time.monotonic() < _redis_down_until


def _mark_redis_down() -> None:
    global _redis_down_until
    with _state_lock:
        _redis_down_until = time.monotonic() + REDIS_FAIL_FAST_TTL


def _mark_redis_up() -> None:
    global _redis_down_until
    with _state_lock:
        _redis_down_until = 0.0


def _probe_db_tcp(alias: str, timeout: float = DB_PROBE_TIMEOUT) -> None:
    conn = connections[alias]
    host = conn.settings_dict.get("HOST", "localhost")
    port = int(conn.settings_dict.get("PORT", 5432))
    with socket.create_connection((host, port), timeout=timeout):
        pass


def get_redis_client() -> redis.Redis:
    global _redis_client
    if _redis_client is None:
        _redis_client = redis.Redis(
            host=REDIS_HOST,
            port=REDIS_PORT,
            decode_responses=True,
            socket_connect_timeout=0.25,
            socket_timeout=0.35,
        )
    return _redis_client


def cache_get(key: str, ignore_cooldown: bool = False) -> Optional[Any]:
    if not ignore_cooldown and _is_redis_in_cooldown():
        return None
    try:
        raw = get_redis_client().get(key)
        _mark_redis_up()
        if raw is not None:
            return json.loads(raw)
    except Exception as exc:
        _mark_redis_down()
        logger.warning("Redis GET fallo para %s: %s", key, exc)
    return None


def cache_set(key: str, value: Any, ttl: int = 3600) -> None:
    if _is_redis_in_cooldown():
        return
    try:
        get_redis_client().setex(key, ttl, json.dumps(value, default=str))
        _mark_redis_up()
    except Exception as exc:
        _mark_redis_down()
        logger.warning("Redis SET fallo para %s: %s", key, exc)


def cache_delete_prefix(prefix: str) -> None:
    if _is_redis_in_cooldown():
        return
    try:
        client = get_redis_client()
        keys = list(client.scan_iter(match=f"{prefix}*"))
        if keys:
            client.delete(*keys)
        _mark_redis_up()
    except Exception as exc:
        _mark_redis_down()
        logger.warning("Redis DELETE prefix fallo para %s: %s", prefix, exc)


def _close_broken_connection(alias: str) -> None:
    try:
        connections[alias].close()
    except Exception:
        pass


def resilient_read(
    cache_key: str,
    query_fn: Callable[[str], Any],
    ttl: int = 3600,
) -> Tuple[Any, str, bool]:
    """
    Ejecuta una lectura con failover en cascada:
    1. Intenta PostgreSQL Read Replica ('replica')
    2. Si falla, hace failover automático a PostgreSQL Primary ('default')
    3. Si ambos nodos de PostgreSQL fallan, responde desde Redis en modo degradado

    Retorna: (data, source, degraded)
    """
    # 1. Intentar Read Replica
    if not _is_db_in_cooldown("replica"):
        token = db_read_override.set("replica")
        try:
            _probe_db_tcp("replica")
            data = query_fn("replica")
            _mark_db_up("replica")
            cache_set(cache_key, data, ttl=ttl)
            return data, "postgres-replica", False
        except (OSError, OperationalError, InterfaceError, DatabaseError) as exc:
            logger.warning("[%s] Fallo lectura en postgres-replica, failover a primary: %s", NODE_ID, exc)
            _close_broken_connection("replica")
            _mark_db_down("replica")
        finally:
            db_read_override.reset(token)

    # 2. Failover automático a Primary
    if not _is_db_in_cooldown("default"):
        token = db_read_override.set("default")
        try:
            _probe_db_tcp("default")
            data = query_fn("default")
            _mark_db_up("default")
            cache_set(cache_key, data, ttl=ttl)
            return data, "postgres-primary-failover", False
        except (OSError, OperationalError, InterfaceError, DatabaseError) as exc:
            logger.error("[%s] Fallo lectura en postgres-primary, intentando fallback a Redis: %s", NODE_ID, exc)
            _close_broken_connection("default")
            _mark_db_down("default")
        finally:
            db_read_override.reset(token)

    # 3. Fallback a Redis (Modo Degradado)
    cached = cache_get(cache_key, ignore_cooldown=True)
    if cached is not None:
        return cached, "redis-cache", True

    raise RuntimeError("Base de datos no disponible y sin datos en caché Redis para este recurso.")


def build_resilient_response(
    data: Any,
    source: str,
    degraded: bool = False,
    http_status: int = status.HTTP_200_OK,
    extra_headers: Optional[dict] = None,
) -> Response:
    response = Response(data, status=http_status)
    response["X-DB-Source"] = source
    response["X-Degraded-Mode"] = "true" if degraded else "false"
    if extra_headers:
        for k, v in extra_headers.items():
            response[k] = str(v)
    return response


class NodeHeaderMiddleware:
    """Agrega headers de trazabilidad de nodo y servicio a cada respuesta HTTP."""

    def __init__(self, get_response):
        self.get_response = get_response

    def __call__(self, request):
        response = self.get_response(request)
        response["X-Served-By"] = NODE_ID
        response["X-Service-Name"] = SERVICE_NAME
        return response


class CircuitBreaker:
    """
    Implementación thread-safe del patrón Circuit Breaker:
    - CLOSED: permite llamadas normales.
    - OPEN: rechaza llamadas inmediatamente (fail-fast) durante recovery_timeout.
    - HALF_OPEN: permite una llamada de prueba para verificar si el servicio se recuperó.
    """

    CLOSED = "CLOSED"
    OPEN = "OPEN"
    HALF_OPEN = "HALF_OPEN"

    def __init__(
        self,
        name: str,
        failure_threshold: int = 3,
        recovery_timeout: int = 15,
    ):
        self.name = name
        self.failure_threshold = failure_threshold
        self.recovery_timeout = recovery_timeout
        self._state = self.CLOSED
        self._failure_count = 0
        self._last_failure_time: Optional[float] = None
        self._lock = threading.Lock()

    @property
    def state(self) -> str:
        with self._lock:
            if self._state == self.OPEN and self._last_failure_time is not None:
                if time.monotonic() - self._last_failure_time >= self.recovery_timeout:
                    self._state = self.HALF_OPEN
            return self._state

    def status_dict(self) -> dict:
        current = self.state
        with self._lock:
            remaining = 0.0
            if current == self.OPEN and self._last_failure_time is not None:
                remaining = max(0.0, self.recovery_timeout - (time.monotonic() - self._last_failure_time))
            return {
                "name": self.name,
                "state": current,
                "failure_count": self._failure_count,
                "failure_threshold": self.failure_threshold,
                "recovery_timeout_seconds": self.recovery_timeout,
                "retry_after_seconds": round(remaining, 1),
            }

    def allow_request(self) -> bool:
        current = self.state
        return current in (self.CLOSED, self.HALF_OPEN)

    def record_success(self) -> None:
        with self._lock:
            self._failure_count = 0
            self._last_failure_time = None
            self._state = self.CLOSED

    def record_failure(self) -> None:
        with self._lock:
            self._failure_count += 1
            self._last_failure_time = time.monotonic()
            if self._failure_count >= self.failure_threshold or self._state == self.HALF_OPEN:
                self._state = self.OPEN


def _check_db(alias: str) -> dict:
    start = time.monotonic()
    try:
        _probe_db_tcp(alias)
        conn = connections[alias]
        with conn.cursor() as cursor:
            cursor.execute("SELECT 1")
            cursor.fetchone()
        _mark_db_up(alias)
        return {"status": "up", "latency_ms": round((time.monotonic() - start) * 1000, 2)}
    except Exception as exc:
        _close_broken_connection(alias)
        _mark_db_down(alias)
        return {"status": "down", "error": str(exc)[:140]}


def _check_redis() -> dict:
    start = time.monotonic()
    try:
        get_redis_client().ping()
        _mark_redis_up()
        return {"status": "up", "latency_ms": round((time.monotonic() - start) * 1000, 2)}
    except Exception as exc:
        _mark_redis_down()
        return {"status": "down", "error": str(exc)[:140]}


def build_health_payload(circuit_breaker: Optional[CircuitBreaker] = None) -> dict:
    primary = _check_db("default")
    replica = _check_db("replica")
    redis_status = _check_redis()

    all_up = primary["status"] == "up" and replica["status"] == "up" and redis_status["status"] == "up"
    any_data_source = primary["status"] == "up" or replica["status"] == "up" or redis_status["status"] == "up"

    overall = "healthy" if all_up else ("degraded" if any_data_source else "unhealthy")

    payload = {
        "service": SERVICE_NAME,
        "node_id": NODE_ID,
        "status": overall,
        "dependencies": {
            "postgres_primary": primary,
            "postgres_replica": replica,
            "redis": redis_status,
        },
    }
    if circuit_breaker is not None:
        payload["circuit_breaker"] = circuit_breaker.status_dict()
    return payload
