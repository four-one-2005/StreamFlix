"""
Script de verificación y demostración de Alta Disponibilidad y Tolerancia a Fallos
para StreamFlix API (usa únicamente la librería estándar de Python).
"""

import json
import subprocess
import sys
import time
import urllib.error
import urllib.request

BASE_URL = "http://localhost:8080"


def http_get(path: str, timeout: float = 10.0):
    req = urllib.request.Request(f"{BASE_URL}{path}", method="GET")
    try:
        with urllib.request.urlopen(req, timeout=timeout) as resp:
            raw = resp.read().decode("utf-8", errors="replace")
            headers = {k.lower(): v for k, v in resp.headers.items()}
            try:
                body = json.loads(raw)
            except Exception:
                body = raw
            return resp.status, headers, body
    except urllib.error.HTTPError as err:
        raw = err.read().decode("utf-8", errors="replace")
        headers = {k.lower(): v for k, v in err.headers.items()}
        return err.code, headers, raw


def docker_cmd(action: str, *containers: str) -> None:
    cmd = ["docker", action, *containers]
    print(f"  $ {' '.join(cmd)}")
    subprocess.run(cmd, check=True, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)


def wait_for_health(node_path: str, expected_status: int = 200, retries: int = 20) -> bool:
    for _ in range(retries):
        try:
            code, _, _ = http_get(node_path, timeout=2.0)
            if code == expected_status:
                return True
        except Exception:
            pass
        time.sleep(1)
    return False


def assert_ok(condition: bool, message: str) -> None:
    if not condition:
        print(f"  [FAIL] {message}")
        sys.exit(1)
    print(f"  [PASS] {message}")


def main():
    print("\n=== 1. VERIFICACION DE BALANCEO DE CARGA (ROUND-ROBIN) ===")
    nodes_seen = set()
    db_sources = set()
    for _ in range(6):
        code, headers, data = http_get("/api/catalogo/peliculas/")
        assert_ok(code == 200 and isinstance(data, list) and len(data) >= 3, f"GET /api/catalogo/peliculas/ -> {code}")
        nodes_seen.add(headers.get("x-served-by"))
        db_sources.add(headers.get("x-db-source"))
    assert_ok(nodes_seen == {"catalogo-1", "catalogo-2"}, f"Balanceo activo entre réplicas: {sorted(nodes_seen)}")
    assert_ok("postgres-replica" in db_sources, f"Lecturas servidas desde Read Replica: {db_sources}")

    print("\n=== 2. VERIFICACION DE TODOS LOS MICROSERVICIOS Y SWAGGER ===")
    for ep in [
        "/api/catalogo/series/",
        "/api/catalogo/series/1/",
        "/api/catalogo/generos/",
        "/api/catalogo/home/1/",
        "/api/usuarios/planes/",
        "/api/usuarios/usuarios/",
        "/api/usuarios/perfiles/",
        "/api/interacciones/favoritos/?perfil_id=1",
        "/api/interacciones/visualizaciones/?perfil_id=1",
        "/api/catalogo/docs/",
        "/api/usuarios/docs/",
        "/api/interacciones/docs/",
        "/",
    ]:
        code, headers, _ = http_get(ep)
        assert_ok(code == 200, f"GET {ep} -> HTTP {code} (served_by={headers.get('x-served-by', 'nginx')})")

    print("\n=== 3. ESCENARIO A: CAIDA DE REPLICA (FAILOVER AUTOMATICO NGINX) ===")
    try:
        docker_cmd("stop", "streamflix-catalogo-1")
        time.sleep(1)
        failover_nodes = set()
        for _ in range(4):
            code, headers, _ = http_get("/api/catalogo/peliculas/")
            assert_ok(code == 200, f"Sin errores tras caer catalogo-1 -> HTTP {code} ({headers.get('x-served-by')})")
            failover_nodes.add(headers.get("x-served-by"))
        assert_ok(failover_nodes == {"catalogo-2"}, f"Tráfico redirigido 100% a catalogo-2: {failover_nodes}")
    finally:
        docker_cmd("start", "streamflix-catalogo-1")
        wait_for_health("/_health/catalogo-1")

    print("\n=== 4. ESCENARIO B: CAIDA TOTAL DE INTERACCIONES (CIRCUIT BREAKER + FALLBACK) ===")
    try:
        docker_cmd("stop", "streamflix-interacciones-1", "streamflix-interacciones-2")
        time.sleep(1)
        cb_states = []
        for i in range(6):
            code, headers, body = http_get("/api/catalogo/home/1/")
            assert_ok(code == 200 and body.get("degraded") is True, f"Home req #{i+1} -> HTTP {code}, degraded={body.get('degraded')}, CB={headers.get('x-circuit-breaker')}")
            assert_ok(len(body.get("peliculas", [])) >= 3, "Catálogo sigue completo en modo degradado")
            cb_states.append(headers.get("x-circuit-breaker"))
        assert_ok("OPEN" in cb_states, f"Circuit Breaker se abrió correctamente: {cb_states}")
    finally:
        docker_cmd("start", "streamflix-interacciones-1", "streamflix-interacciones-2")
        wait_for_health("/_health/interacciones-1")
        wait_for_health("/_health/interacciones-2")

    print("\n=== 5. ESCENARIO C: CAIDA DE POSTGRES REPLICA (FAILOVER A PRIMARY) ===")
    try:
        docker_cmd("stop", "streamflix-postgres-replica")
        time.sleep(1)
        code, headers, data = http_get("/api/catalogo/peliculas/")
        assert_ok(code == 200 and len(data) >= 3, f"Lectura tras caer replica -> HTTP {code}")
        assert_ok(
            headers.get("x-db-source") == "postgres-primary-failover",
            f"DB Source conmutó a Primary: {headers.get('x-db-source')}",
        )
    finally:
        docker_cmd("start", "streamflix-postgres-replica")
        time.sleep(3)

    print("\n=== 6. ESCENARIO D: CAIDA TOTAL DE POSTGRES (MODO DEGRADADO CON REDIS) ===")
    try:
        # Calentar caché antes de tumbar ambos nodos de PostgreSQL
        http_get("/api/catalogo/peliculas/")
        docker_cmd("stop", "streamflix-postgres-primary", "streamflix-postgres-replica")
        time.sleep(1)
        code, headers, data = http_get("/api/catalogo/peliculas/")
        assert_ok(code == 200 and len(data) >= 3, f"Lectura sin PostgreSQL -> HTTP {code} ({len(data)} películas)")
        assert_ok(
            headers.get("x-db-source") == "redis-cache" and headers.get("x-degraded-mode") == "true",
            f"Servido desde Redis en modo degradado: source={headers.get('x-db-source')}, degraded={headers.get('x-degraded-mode')}",
        )
    finally:
        docker_cmd("start", "streamflix-postgres-primary", "streamflix-postgres-replica")
        time.sleep(4)

    print("\n======================================================================")
    print("TODOS LOS ESCENARIOS DE ALTA DISPONIBILIDAD Y TOLERANCIA A FALLOS PASARON.")
    print("======================================================================\n")


if __name__ == "__main__":
    main()
