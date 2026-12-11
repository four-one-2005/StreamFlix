# StreamFlix API — Demostración de Alta Disponibilidad y Tolerancia a Fallos

API distribuida tipo Netflix construida con **Django + Django REST Framework**, **Nginx (Load Balancer / API Gateway)**, **PostgreSQL (Primary + Read Replica con replicación streaming)** y **Redis (caché y modo degradado)**, orquestada completamente con **Docker Compose**.

El esquema de base de datos respeta al 100% las 12 tablas y datos iniciales de `bd_clonNetflix.txt` (sin tablas adicionales de Django).

---

## Arquitectura del Sistema

```
                         ┌─────────────────────────────────────┐
                         │    Nginx Gateway & Load Balancer    │
                         │        http://localhost:8080        │
                         │  (Round-Robin + Failover + UI Web)  │
                         └──────┬───────────┬───────────┬──────┘
                                │           │           │
                ┌───────────────┘           │           └───────────────┐
                ▼                           ▼                           ▼
   ┌────────────────────────┐  ┌────────────────────────┐  ┌────────────────────────┐
   │   catalogo-service     │  │   usuarios-service     │  │ interacciones-service  │
   │ catalogo-1 | catalogo-2│  │ usuarios-1 | usuarios-2│  │ interacc-1 | interacc-2│
   │   (Circuit Breaker) ───┼──┼────────────────────────┼─►│  (Favoritos/Historial) │
   └───────────┬────────────┘  └───────────┬────────────┘  └───────────┬────────────┘
               └───────────────────────────┼───────────────────────────┘
                                           │
                     ┌─────────────────────┼─────────────────────┐
                     ▼                     ▼                     ▼
          ┌──────────────────┐  ┌──────────────────┐  ┌──────────────────┐
          │ PostgreSQL       │  │ PostgreSQL       │  │ Redis 7          │
          │ Primary (R/W)    ├─►│ Read Replica (R) │  │ Caché y Fallback │
          │ :5432            │  │ Streaming :5433  │  │ Modo Degradado   │
          └──────────────────┘  └──────────────────┘  └──────────────────┘
```

### Pilares de Alta Disponibilidad y Tolerancia a Fallos

1. **Balanceo de carga y Failover automático (Nginx):**
   - Cada microservicio corre en **2 réplicas** detrás de Nginx.
   - Si una réplica cae (`docker stop`), `proxy_next_upstream` redirige la petición en vuelo a la réplica sana sin que el cliente reciba errores.
   - Cada respuesta incluye el header `X-Served-By` con el nombre exacto de la réplica que respondió.
2. **Aislamiento de fallos y Circuit Breaker (`catalogo-service` → `interacciones-service`):**
   - El endpoint `GET /api/catalogo/home/<perfil_id>/` agrega el catálogo con favoritos y "continuar viendo".
   - Si caen ambas réplicas de `interacciones-service`, el **Circuit Breaker** se abre (`OPEN`) y el Home sigue respondiendo HTTP 200 con el catálogo completo en **modo degradado** (`X-Degraded-Mode: true`, `X-Circuit-Breaker: OPEN`).
3. **Alta Disponibilidad de Base de Datos (PostgreSQL Primary + Read Replica):**
   - Las escrituras (`POST`/`PUT`/`DELETE`) van a `postgres-primary`, que replica en tiempo real vía *WAL Streaming* hacia `postgres-replica`.
   - Las lecturas (`GET`) van primero a `postgres-replica` (`X-DB-Source: postgres-replica`). Si la réplica cae, Django conmuta automáticamente a `postgres-primary` (`X-DB-Source: postgres-primary-failover`).
4. **Modo Degradado con Redis:**
   - Si ambos nodos de PostgreSQL caen simultáneamente, las lecturas previamente cacheadas siguen respondiendo HTTP 200 desde Redis (`X-DB-Source: redis-cache`, `X-Degraded-Mode: true`).

---

## Inicio Rápido

> **Requisitos previos:** Tener **Docker** (Docker Desktop o Docker Engine) en ejecución y libres los puertos locales `8080`, `5432`, `5433` y `6379`.

1. Crea tu archivo `.env` a partir de la plantilla `.env.example` (puedes personalizar las contraseñas si lo deseas):
   - **Windows (PowerShell):**
     ```powershell
     Copy-Item .env.example .env
     ```
   - **Linux / macOS (Bash):**
     ```bash
     cp .env.example .env
     ```
2. Verifica que Docker esté encendido y levanta todo el clúster:
   ```powershell
   docker compose up -d --build
   ```
3. Verifica que los **11 contenedores** (1 Nginx, 6 microservicios Django, 2 PostgreSQL, 1 Redis y 1 Ops Controller) estén activos/saludables:
   ```powershell
   docker compose ps
   ```
4. Abre en tu navegador:
   - **Dashboard en tiempo real:** http://localhost:8080/
   - **Swagger Catálogo:** http://localhost:8080/api/catalogo/docs/
   - **Swagger Usuarios:** http://localhost:8080/api/usuarios/docs/
   - **Swagger Interacciones:** http://localhost:8080/api/interacciones/docs/

---

## Endpoints Principales

### Catálogo (`/api/catalogo/`)
- `GET /api/catalogo/health/` — Salud del nodo, BD, Redis y estado del Circuit Breaker
- `GET, POST /api/catalogo/generos/`
- `GET, POST /api/catalogo/peliculas/` (filtros: `?titulo=`, `?genero_id=`)
- `GET, PUT, DELETE /api/catalogo/peliculas/<id>/`
- `GET, POST /api/catalogo/series/` (filtros: `?titulo=`, `?estado=`)
- `GET, PUT, DELETE /api/catalogo/series/<id>/` (incluye temporadas y episodios)
- `GET, POST /api/catalogo/series/<serie_id>/temporadas/`
- `GET, POST /api/catalogo/temporadas/<temporada_id>/episodios/`
- `GET /api/catalogo/home/<perfil_id>/` — **Home agregador con Circuit Breaker y Fallback**

### Usuarios (`/api/usuarios/`)
- `GET /api/usuarios/health/`
- `GET, POST /api/usuarios/planes/`
- `GET, POST /api/usuarios/usuarios/`
- `GET, PUT, DELETE /api/usuarios/usuarios/<id>/`
- `GET, POST /api/usuarios/perfiles/` (filtro: `?usuario_id=`)
- `GET, DELETE /api/usuarios/perfiles/<id>/`

### Interacciones (`/api/interacciones/`)
- `GET /api/interacciones/health/`
- `GET, POST /api/interacciones/favoritos/` (filtro: `?perfil_id=`)
- `DELETE /api/interacciones/favoritos/<id>/`
- `GET, POST /api/interacciones/visualizaciones/` (filtro: `?perfil_id=`)
- `GET /api/interacciones/perfiles/<perfil_id>/resumen/`

---

## Guion de Demostración en Vivo (para tu exposición)

Abre el Dashboard en `http://localhost:8080/` y haz clic en **"Iniciar Tráfico Continuo"**. Verás alternar `catalogo-1` y `catalogo-2` con `X-DB-Source: postgres-replica`.

### Escenario A — Caída de una réplica (Alta Disponibilidad)
```powershell
docker stop streamflix-catalogo-1
```
- **Qué mostrar:** `catalogo-1` aparece en rojo (`CAÍDO`), la disponibilidad sigue en **100%** y todas las peticiones pasan a `catalogo-2`.
```powershell
docker start streamflix-catalogo-1
```

### Escenario B — Caída total de Interacciones (Circuit Breaker + Degradación Elegante)
```powershell
docker stop streamflix-interacciones-1 streamflix-interacciones-2
```
- **Qué mostrar:** Haz clic en **"Cargar Home"** en la sección 3 del Dashboard (o consulta `/api/catalogo/home/1/`). La plataforma **no se cae**: muestra las películas y series con banner de **Modo Degradado** y el Circuit Breaker cambia a `OPEN`.
```powershell
docker start streamflix-interacciones-1 streamflix-interacciones-2
```

### Escenario C — Caída de PostgreSQL Read Replica (Failover de BD)
```powershell
docker stop streamflix-postgres-replica
```
- **Qué mostrar:** En la tabla de tráfico, `X-DB-Source` cambia automáticamente de `postgres-replica` a `postgres-primary-failover` sin errores HTTP.
```powershell
docker start streamflix-postgres-replica
```

### Escenario D — Caída total de PostgreSQL (Fallback a Redis)
```powershell
docker stop streamflix-postgres-primary streamflix-postgres-replica
```
- **Qué mostrar:** Aunque ambos nodos de PostgreSQL están apagados, las lecturas siguen respondiendo **HTTP 200** con `X-DB-Source: redis-cache` y `X-Degraded-Mode: true`.
```powershell
docker start streamflix-postgres-primary streamflix-postgres-replica
```

### Pruebas Automatizadas (solo librería estándar de Python 3)
También puedes ejecutar las pruebas funcionales y todos los escenarios de resiliencia automáticamente desde la terminal:
```powershell
python scripts/test_endpoints.py
python scripts/demo_resilience.py
```
