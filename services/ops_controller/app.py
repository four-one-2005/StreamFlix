"""
StreamFlix Ops Controller (Control real de contenedores vía Docker Engine Socket).
Permite al Dashboard web apagar, encender, reiniciar y consultar el estado real
de los contenedores del clúster (solo los contenedores permitidos de StreamFlix).
Usa únicamente la librería estándar de Python.
"""

import http.client
import json
import os
import socket
import time
from concurrent.futures import ThreadPoolExecutor
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from typing import Any, Dict, List, Tuple
from urllib.parse import urlparse

DOCKER_SOCKET = os.environ.get("DOCKER_SOCKET", "/var/run/docker.sock")
PORT = int(os.environ.get("OPS_PORT", "9000"))

ALLOWED_CONTAINERS = [
    "streamflix-catalogo-1",
    "streamflix-catalogo-2",
    "streamflix-usuarios-1",
    "streamflix-usuarios-2",
    "streamflix-interacciones-1",
    "streamflix-interacciones-2",
    "streamflix-postgres-primary",
    "streamflix-postgres-replica",
    "streamflix-redis",
]
ALLOWED_SET = set(ALLOWED_CONTAINERS)


class UnixHTTPConnection(http.client.HTTPConnection):
    def __init__(self, socket_path: str, timeout: float = 15.0):
        super().__init__("localhost", timeout=timeout)
        self.socket_path = socket_path

    def connect(self):
        sock = socket.socket(socket.AF_UNIX, socket.SOCK_STREAM)
        sock.settimeout(self.timeout)
        sock.connect(self.socket_path)
        self.sock = sock


def docker_request(method: str, path: str, timeout: float = 15.0) -> Tuple[int, Any]:
    conn = UnixHTTPConnection(DOCKER_SOCKET, timeout=timeout)
    try:
        conn.request(method, path)
        resp = conn.getresponse()
        raw = resp.read().decode("utf-8", errors="replace")
        if not raw:
            return resp.status, None
        try:
            return resp.status, json.loads(raw)
        except Exception:
            return resp.status, raw
    finally:
        conn.close()


def list_cluster_containers() -> List[Dict[str, Any]]:
    status_code, data = docker_request("GET", "/containers/json?all=1")
    if status_code != 200 or not isinstance(data, list):
        raise RuntimeError(f"Docker API error ({status_code}): {data}")

    by_name: Dict[str, Dict[str, Any]] = {}
    for item in data:
        names = [n.lstrip("/") for n in item.get("Names", [])]
        for name in names:
            if name in ALLOWED_SET:
                by_name[name] = {
                    "name": name,
                    "short_name": name.replace("streamflix-", ""),
                    "state": item.get("State", "unknown"),
                    "status": item.get("Status", ""),
                    "image": item.get("Image", ""),
                }

    ordered = []
    for name in ALLOWED_CONTAINERS:
        if name in by_name:
            ordered.append(by_name[name])
        else:
            ordered.append(
                {
                    "name": name,
                    "short_name": name.replace("streamflix-", ""),
                    "state": "missing",
                    "status": "No encontrado",
                    "image": "",
                }
            )
    return ordered


def control_container(name: str, action: str) -> Dict[str, Any]:
    if name not in ALLOWED_SET:
        raise PermissionError(f"Contenedor no permitido: {name}")
    if action == "stop":
        code, body = docker_request("POST", f"/containers/{name}/stop?t=2", timeout=15.0)
        ok = code in (204, 304)
    elif action == "start":
        code, body = docker_request("POST", f"/containers/{name}/start", timeout=15.0)
        ok = code in (204, 304)
    elif action == "restart":
        code, body = docker_request("POST", f"/containers/{name}/restart?t=2", timeout=20.0)
        ok = code in (204, 304)
    else:
        raise ValueError(f"Acción inválida: {action}")
    return {"container": name, "action": action, "ok": ok, "http_code": code, "detail": body}


def run_parallel(containers: List[str], action: str) -> List[Dict[str, Any]]:
    with ThreadPoolExecutor(max_workers=len(containers) or 1) as pool:
        return list(pool.map(lambda c: control_container(c, action), containers))


def run_scenario(scenario: str) -> Dict[str, Any]:
    if scenario == "kill-replica":
        res = [control_container("streamflix-catalogo-1", "stop")]
    elif scenario == "kill-half-cluster":
        res = run_parallel(
            ["streamflix-catalogo-1", "streamflix-usuarios-1", "streamflix-interacciones-1"], "stop"
        )
    elif scenario == "kill-catalogo":
        res = run_parallel(["streamflix-catalogo-1", "streamflix-catalogo-2"], "stop")
    elif scenario == "kill-usuarios":
        res = run_parallel(["streamflix-usuarios-1", "streamflix-usuarios-2"], "stop")
    elif scenario == "kill-interacciones":
        res = run_parallel(["streamflix-interacciones-1", "streamflix-interacciones-2"], "stop")
    elif scenario == "kill-pg-primary":
        res = [control_container("streamflix-postgres-primary", "stop")]
    elif scenario == "kill-pg-replica":
        res = [control_container("streamflix-postgres-replica", "stop")]
    elif scenario == "kill-pg-all":
        res = run_parallel(["streamflix-postgres-primary", "streamflix-postgres-replica"], "stop")
    elif scenario == "kill-redis":
        res = [control_container("streamflix-redis", "stop")]
    elif scenario == "kill-all":
        res = run_parallel(ALLOWED_CONTAINERS, "stop")
    elif scenario == "restore-all":
        res = []
        res.append(control_container("streamflix-postgres-primary", "start"))
        res.append(control_container("streamflix-redis", "start"))
        time.sleep(2.0)
        res.append(control_container("streamflix-postgres-replica", "start"))
        res.extend(
            run_parallel(
                [
                    "streamflix-catalogo-1",
                    "streamflix-catalogo-2",
                    "streamflix-usuarios-1",
                    "streamflix-usuarios-2",
                    "streamflix-interacciones-1",
                    "streamflix-interacciones-2",
                ],
                "start",
            )
        )
    else:
        raise ValueError(f"Escenario desconocido: {scenario}")
    return {"scenario": scenario, "results": res}


class OpsHandler(BaseHTTPRequestHandler):
    def _send_json(self, code: int, payload: Any):
        body = json.dumps(payload).encode("utf-8")
        self.send_response(code)
        self.send_header("Content-Type", "application/json; charset=utf-8")
        self.send_header("Content-Length", str(len(body)))
        self.send_header("Cache-Control", "no-store")
        self.end_headers()
        self.wfile.write(body)

    def log_message(self, format, *args):
        return

    def do_GET(self):
        parsed = urlparse(self.path)
        if parsed.path == "/containers":
            try:
                self._send_json(200, {"containers": list_cluster_containers()})
            except Exception as exc:
                self._send_json(500, {"error": str(exc)})
            return
        if parsed.path == "/health":
            self._send_json(200, {"status": "ok"})
            return
        self._send_json(404, {"error": "Not found"})

    def do_POST(self):
        parsed = urlparse(self.path)
        parts = [p for p in parsed.path.strip("/").split("/") if p]
        try:
            # POST /containers/<name>/<action>
            if len(parts) == 3 and parts[0] == "containers":
                _, name, action = parts
                result = control_container(name, action)
                self._send_json(200, result)
                return
            # POST /scenarios/<scenario>
            if len(parts) == 2 and parts[0] == "scenarios":
                _, scenario = parts
                result = run_scenario(scenario)
                self._send_json(200, result)
                return
            self._send_json(404, {"error": "Endpoint no encontrado"})
        except PermissionError as exc:
            self._send_json(403, {"error": str(exc)})
        except ValueError as exc:
            self._send_json(400, {"error": str(exc)})
        except Exception as exc:
            self._send_json(500, {"error": str(exc)})


if __name__ == "__main__":
    server = ThreadingHTTPServer(("0.0.0.0", PORT), OpsHandler)
    print(f"[ops-controller] Escuchando en :{PORT} (Docker socket: {DOCKER_SOCKET})", flush=True)
    server.serve_forever()
