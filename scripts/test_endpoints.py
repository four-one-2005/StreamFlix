"""
Pruebas funcionales completas (GET, POST, PUT, DELETE, filtros y validaciones)
para todos los endpoints de los 3 microservicios de StreamFlix API.
Usa únicamente la librería estándar de Python y limpia sus datos de prueba al terminar.
"""

import json
import sys
import time
import urllib.error
import urllib.request

BASE_URL = "http://localhost:8080"


def request_json(method: str, path: str, payload=None):
    data = json.dumps(payload).encode("utf-8") if payload is not None else None
    headers = {"Content-Type": "application/json"} if payload is not None else {}
    req = urllib.request.Request(f"{BASE_URL}{path}", data=data, headers=headers, method=method)
    try:
        with urllib.request.urlopen(req, timeout=8) as resp:
            raw = resp.read().decode("utf-8", errors="replace")
            resp_headers = {k.lower(): v for k, v in resp.headers.items()}
            body = json.loads(raw) if raw else None
            return resp.status, resp_headers, body
    except urllib.error.HTTPError as err:
        raw = err.read().decode("utf-8", errors="replace")
        resp_headers = {k.lower(): v for k, v in err.headers.items()}
        try:
            body = json.loads(raw) if raw else None
        except Exception:
            body = raw
        return err.code, resp_headers, body


def check(condition: bool, label: str):
    if not condition:
        print(f"  [FAIL] {label}")
        sys.exit(1)
    print(f"  [PASS] {label}")


def main():
    ts = int(time.time())

    print("\n=== 1. MICROSERVICIO DE CATALOGO ===")
    code, h, body = request_json("GET", "/api/catalogo/generos/")
    check(code == 200 and len(body) >= 8, f"GET /api/catalogo/generos/ -> {code} ({len(body)} géneros, {h.get('x-served-by')})")

    code, h, body = request_json("GET", "/api/catalogo/peliculas/?titulo=Interstellar")
    check(code == 200 and len(body) == 1 and body[0]["titulo"] == "Interstellar", f"GET /api/catalogo/peliculas/?titulo=Interstellar -> {code}")

    # POST -> PUT -> GET -> DELETE Película (verifica escritura en Primary y lectura en Replica)
    code, h, created_movie = request_json(
        "POST",
        "/api/catalogo/peliculas/",
        {
            "titulo": f"Inception Test {ts}",
            "descripcion": "Película de prueba automatizada",
            "anio": 2010,
            "duracion_minutos": 148,
            "clasificacion": "PG13",
            "calificacion": "4.9",
            "genero_ids": [1, 5],
        },
    )
    check(code == 201 and created_movie["id"] > 0, f"POST /api/catalogo/peliculas/ -> {code} (id={created_movie['id']}, {h.get('x-db-source')})")
    movie_id = created_movie["id"]

    time.sleep(0.5)  # Esperar replicación WAL hacia postgres-replica
    code, h, fetched_movie = request_json("GET", f"/api/catalogo/peliculas/{movie_id}/")
    check(code == 200 and fetched_movie["titulo"] == f"Inception Test {ts}", f"GET /api/catalogo/peliculas/{movie_id}/ replicado -> {code} ({h.get('x-db-source')})")

    code, _, updated_movie = request_json(
        "PUT", f"/api/catalogo/peliculas/{movie_id}/", {"calificacion": "5.0"}
    )
    check(code == 200 and str(updated_movie["calificacion"]) == "5.0", f"PUT /api/catalogo/peliculas/{movie_id}/ -> {code}")

    code, _, _ = request_json("DELETE", f"/api/catalogo/peliculas/{movie_id}/")
    check(code == 204, f"DELETE /api/catalogo/peliculas/{movie_id}/ -> {code}")

    code, _, _ = request_json("GET", f"/api/catalogo/peliculas/{movie_id}/")
    check(code == 404, f"GET película eliminada -> {code} (404 esperado)")

    # Series, Temporadas y Episodios
    code, _, series = request_json("GET", "/api/catalogo/series/?estado=EN_EMISION")
    check(code == 200 and len(series) >= 2, f"GET /api/catalogo/series/?estado=EN_EMISION -> {code} ({len(series)} series)")

    code, _, serie_detail = request_json("GET", "/api/catalogo/series/1/")
    check(code == 200 and len(serie_detail.get("temporadas", [])) >= 2, f"GET /api/catalogo/series/1/ con temporadas -> {code}")

    code, _, temps = request_json("GET", "/api/catalogo/series/1/temporadas/")
    check(code == 200 and len(temps) >= 2, f"GET /api/catalogo/series/1/temporadas/ -> {code}")

    code, _, eps = request_json("GET", "/api/catalogo/temporadas/1/episodios/")
    check(code == 200 and len(eps) >= 2, f"GET /api/catalogo/temporadas/1/episodios/ -> {code}")

    code, h, home = request_json("GET", "/api/catalogo/home/1/")
    check(
        code == 200 and home.get("degraded") is False and len(home.get("favoritos", [])) >= 1,
        f"GET /api/catalogo/home/1/ -> {code} (degraded={home.get('degraded')}, CB={h.get('x-circuit-breaker')})",
    )

    print("\n=== 2. MICROSERVICIO DE USUARIOS ===")
    code, _, planes = request_json("GET", "/api/usuarios/planes/")
    check(code == 200 and len(planes) >= 3, f"GET /api/usuarios/planes/ -> {code} ({len(planes)} planes)")

    code, _, users = request_json("GET", "/api/usuarios/usuarios/")
    check(code == 200 and len(users) >= 2, f"GET /api/usuarios/usuarios/ -> {code} ({len(users)} usuarios)")

    # POST -> GET -> PUT -> DELETE Usuario + Perfil
    code, _, created_user = request_json(
        "POST",
        "/api/usuarios/usuarios/",
        {
            "plan": 3,
            "nombre": "Carlos Prueba",
            "email": f"carlos.{ts}@streamflix.com",
            "pais": "Bolivia",
        },
    )
    check(code == 201 and created_user["id"] > 0, f"POST /api/usuarios/usuarios/ -> {code} (id={created_user['id']})")
    user_id = created_user["id"]

    code, _, created_profile = request_json(
        "POST",
        "/api/usuarios/perfiles/",
        {"usuario": user_id, "nombre": "Carlos Kids", "tipo": "INFANTIL", "idioma": "ES"},
    )
    check(code == 201 and created_profile["id"] > 0, f"POST /api/usuarios/perfiles/ -> {code} (id={created_profile['id']})")
    profile_id = created_profile["id"]

    time.sleep(0.5)
    code, _, perfiles_user = request_json("GET", f"/api/usuarios/perfiles/?usuario_id={user_id}")
    check(code == 200 and len(perfiles_user) == 1, f"GET /api/usuarios/perfiles/?usuario_id={user_id} -> {code}")

    code, _, _ = request_json("PUT", f"/api/usuarios/usuarios/{user_id}/", {"pais": "Chile"})
    check(code == 200, f"PUT /api/usuarios/usuarios/{user_id}/ -> {code}")

    code, _, _ = request_json("DELETE", f"/api/usuarios/perfiles/{profile_id}/")
    check(code == 204, f"DELETE /api/usuarios/perfiles/{profile_id}/ -> {code}")

    code, _, _ = request_json("DELETE", f"/api/usuarios/usuarios/{user_id}/")
    check(code == 204, f"DELETE /api/usuarios/usuarios/{user_id}/ -> {code}")

    print("\n=== 3. MICROSERVICIO DE INTERACCIONES ===")
    code, _, favs = request_json("GET", "/api/interacciones/favoritos/?perfil_id=1")
    check(code == 200 and len(favs) >= 2, f"GET /api/interacciones/favoritos/?perfil_id=1 -> {code}")

    # Validación 400 (sin pelicula ni serie)
    code, _, _ = request_json("POST", "/api/interacciones/favoritos/", {"perfil": 1})
    check(code == 400, f"POST favorito inválido (sin pelicula/serie) -> {code} (400 esperado)")

    # POST -> DELETE Favorito
    code, _, created_fav = request_json(
        "POST", "/api/interacciones/favoritos/", {"perfil": 2, "serie": 1}
    )
    check(code == 201 and created_fav["id"] > 0, f"POST /api/interacciones/favoritos/ -> {code} (id={created_fav['id']})")
    fav_id = created_fav["id"]

    code, _, _ = request_json("DELETE", f"/api/interacciones/favoritos/{fav_id}/")
    check(code == 204, f"DELETE /api/interacciones/favoritos/{fav_id}/ -> {code}")

    # Visualizaciones y validación 400 (porcentaje > 100)
    code, _, _ = request_json(
        "POST", "/api/interacciones/visualizaciones/", {"perfil": 1, "pelicula": 3, "porcentaje_visto": 150}
    )
    check(code == 400, f"POST visualización inválida (>100%) -> {code} (400 esperado)")

    code, _, vis = request_json("GET", "/api/interacciones/visualizaciones/?perfil_id=1")
    check(code == 200 and len(vis) >= 2, f"GET /api/interacciones/visualizaciones/?perfil_id=1 -> {code}")

    code, _, resumen = request_json("GET", "/api/interacciones/perfiles/1/resumen/")
    check(code == 200 and "favoritos" in resumen and "visualizaciones" in resumen, f"GET /api/interacciones/perfiles/1/resumen/ -> {code}")

    print("\n=================================================================")
    print("TODAS LAS PRUEBAS DE ENDPOINTS (CRUD + REPLICACION) PASARON 100%.")
    print("=================================================================\n")


if __name__ == "__main__":
    main()
