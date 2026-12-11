# Explicación Técnica Completa — StreamFlix API (Alta Disponibilidad y Tolerancia a Fallos)

Este documento explica en detalle **qué se construyó**, **cómo funciona internamente**, **por qué existen 11 contenedores con solo 5 imágenes**, **qué fallos tolera el sistema** y **qué pruebas reales se ejecutaron**. Está pensado para que puedas dominar y defender cada decisión técnica en tu exposición de *Sistemas Distribuidos y Computación en la Nube*.

---

## 1. ¿Cuántas imágenes y cuántos contenedores hay? (Y por qué tantos)

Una duda muy común en defensas de proyectos con Docker es la diferencia entre **imagen** (la plantilla/molde) y **contenedor** (la instancia en ejecución).

En este proyecto existen exactamente **5 imágenes Docker** y **11 contenedores en ejecución**:

### Las 5 Imágenes Docker
| # | Imagen | Origen | Uso en el proyecto |
|---|---|---|---|
| 1 | `streamflix-django:latest` | Construida localmente (`services/Dockerfile`) | **Única imagen compartida** por los 6 contenedores de microservicios Django. Cambia de comportamiento según la variable de entorno `SERVICE_NAME` (`catalogo`, `usuarios`, `interacciones`) y `NODE_ID`. |
| 2 | `postgres:16-alpine` | Oficial Docker Hub | Usada tanto para `postgres-primary` como para `postgres-replica`. |
| 3 | `redis:7-alpine` | Oficial Docker Hub | Caché en memoria y respaldo de modo degradado. |
| 4 | `nginx:1.27-alpine` | Oficial Docker Hub | API Gateway, Balanceador de Carga y servidor del Dashboard web. |
| 5 | `python:3.12-alpine` | Oficial Docker Hub | Imagen ligera para `ops-controller` (`services/ops_controller/app.py`), que usa solo librería estándar de Python para controlar los contenedores desde el Dashboard. |

> **¿Por qué 1 sola imagen para los 6 microservicios Django?**
> Porque optimiza memoria en disco, acelera el `docker compose build` (instala Django/DRF/psycopg una sola vez) y mantiene todo el código compartido (`services/common/`) sincronizado entre servicios.

### Los 11 Contenedores (¿Por qué 11?)
En sistemas distribuidos, la **Alta Disponibilidad (HA)** exige eliminar **puntos únicos de fallo (SPOF — Single Point of Failure)**. Si un servicio tiene solo 1 contenedor y se cae, el sistema se detiene. Por eso cada pieza clave está replicada:

| Contenedor | Imagen | Rol | ¿Por qué existe? |
|---|---|---|---|
| `streamflix-nginx` | `nginx:1.27-alpine` | API Gateway / Load Balancer | Punto único de entrada (`:8080`). Reparte tráfico y oculta caídas de réplicas al cliente. |
| `streamflix-catalogo-1` | `streamflix-django` | Réplica 1 de Catálogo | Atiende películas, series, temporadas, episodios y Home. |
| `streamflix-catalogo-2` | `streamflix-django` | Réplica 2 de Catálogo | **Redundancia:** si cae `catalogo-1`, asume el 100% del tráfico de Catálogo. |
| `streamflix-usuarios-1` | `streamflix-django` | Réplica 1 de Usuarios | Atiende planes, usuarios y perfiles. |
| `streamflix-usuarios-2` | `streamflix-django` | Réplica 2 de Usuarios | **Redundancia:** si cae `usuarios-1`, asume el 100% del tráfico de Usuarios. |
| `streamflix-interacciones-1` | `streamflix-django` | Réplica 1 de Interacciones | Atiende favoritos y visualizaciones. |
| `streamflix-interacciones-2` | `streamflix-django` | Réplica 2 de Interacciones | **Redundancia:** si cae `interacciones-1`, asume el 100% del tráfico de Interacciones. |
| `streamflix-postgres-primary` | `postgres:16-alpine` | BD Principal (Lectura/Escritura) | Recibe todas las escrituras (`POST`/`PUT`/`DELETE`) y respalda lecturas si cae la réplica. |
| `streamflix-postgres-replica` | `postgres:16-alpine` | BD Réplica (Solo Lectura) | Recibe cambios en tiempo real por *WAL Streaming* y absorbe las lecturas (`GET`). |
| `streamflix-redis` | `redis:7-alpine` | Caché y Fallback | Guarda copias recientes de las lecturas para sobrevivir incluso si cae toda la base de datos PostgreSQL. |
| `streamflix-ops` | `python:3.12-alpine` | Controlador de Operaciones (Chaos UI) | Monta `/var/run/docker.sock` y expone `/_ops/` vía Nginx para encender, apagar y simular caídas reales de los contenedores desde el Dashboard web. |

**Total:** 1 Gateway + 6 Microservicios (3 servicios × 2 réplicas) + 2 PostgreSQL (Primary + Replica) + 1 Redis + 1 Ops Controller = **11 contenedores**.

---

## 2. Arquitectura y Flujo de una Petición

```
Cliente / Navegador / Swagger
            │
            ▼
  ┌───────────────────┐
  │ Nginx (:8080)     │  1. Recibe la petición HTTP.
  │ Load Balancer     │  2. Elige una réplica sana por Round-Robin.
  └─────────┬─────────┘  3. Si esa réplica falla, reintenta en la otra (proxy_next_upstream).
            │
            ▼
  ┌───────────────────┐
  │ Django + Gunicorn │  4. NodeHeaderMiddleware agrega X-Served-By: <NODE_ID>.
  │ (Microservicio)   │  5. Ejecuta la vista DRF correspondiente.
  └─────────┬─────────┘
            │
     ┌──────┴──────────────────────────────────────┐
     ▼ (Si es lectura GET)                         ▼ (Si es escritura POST/PUT/DELETE)
  resilient_read()                            PostgreSQL Primary ('default')
  ├─ 1° Intenta postgres-replica                   │ (Invalida caché en Redis
  │     └─ Éxito → guarda en Redis y responde      │  y replica por WAL a Replica)
  ├─ 2° Si falla → Failover a postgres-primary     │
  │     └─ Éxito → guarda en Redis y responde      ▼
  └─ 3° Si ambos fallan → Lee de Redis         HTTP 201 / 200 / 204
        └─ Responde con X-Degraded-Mode: true
```

---

## 3. Los 3 Microservicios y sus Responsabilidades

Todos respetan estrictamente las **12 tablas** de `bd_clonNetflix.txt` mediante modelos Django con `managed = False` (`services/common/models.py`), sin crear tablas internas de Django (`auth_user`, `django_session`, `django_migrations`, etc.).

### 1. Microservicio de Catálogo (`services/catalogo/`)
- **Tablas:** `generos`, `peliculas`, `pelicula_genero`, `series`, `serie_genero`, `temporadas`, `episodios`.
- **Rutas:** `/api/catalogo/peliculas/`, `/api/catalogo/series/`, `/api/catalogo/generos/`, `/api/catalogo/series/<id>/temporadas/`, `/api/catalogo/temporadas/<id>/episodios/`.
- **Endpoint estrella (`GET /api/catalogo/home/<perfil_id>/`):**
  - Simula la pantalla principal de Netflix: carga el catálogo local y hace una llamada HTTP interna al microservicio de **Interacciones** (`/api/interacciones/perfiles/<perfil_id>/resumen/`) para traer los favoritos y "continuar viendo" del perfil.
  - Esa llamada está protegida por un **Circuit Breaker** (`services/common/resilience.py`).

### 2. Microservicio de Usuarios (`services/usuarios/`)
- **Tablas:** `planes`, `usuarios`, `perfiles`.
- **Rutas:** `/api/usuarios/planes/`, `/api/usuarios/usuarios/`, `/api/usuarios/perfiles/`.
- **Acceso:** Directo por `usuario_id` y `perfil_id` (sin contraseñas ni tablas extra, fiel al SQL entregado).

### 3. Microservicio de Interacciones (`services/interacciones/`)
- **Tablas:** `favoritos`, `visualizaciones`.
- **Rutas:** `/api/interacciones/favoritos/`, `/api/interacciones/visualizaciones/`, `/api/interacciones/perfiles/<perfil_id>/resumen/`.
- **Validaciones:** Valida las mismas reglas `CHECK` del SQL (un favorito debe tener `pelicula` o `serie`; `porcentaje_visto` debe estar entre 0 y 100).

---

## 4. Lógica Interna de Alta Disponibilidad y Tolerancia a Fallos

### A. Balanceo y Failover en Nginx (`nginx/nginx.conf`)
Cada microservicio tiene un bloque `upstream` con 2 servidores:
```nginx
upstream catalogo_cluster {
    server catalogo-1:8000 max_fails=2 fail_timeout=8s;
    server catalogo-2:8000 max_fails=2 fail_timeout=8s;
}
```
Y en cada `location`:
```nginx
proxy_next_upstream error timeout invalid_header http_502 http_503 http_504;
proxy_next_upstream_tries 2;
```
- **Qué logra:** Si el cliente hace una petición y justo le tocaba a `catalogo-1` (que acaba de morir), Nginx **no devuelve error 502**; en la misma petición reintenta automáticamente contra `catalogo-2` y el cliente recibe HTTP 200.

### B. Enrutamiento y Failover de Base de Datos (`services/common/db_router.py` y `resilience.py`)
- `PrimaryReplicaRouter` envía escrituras a `default` (`postgres-primary`) y lecturas a `replica` (`postgres-replica`).
- Usa un `ContextVar` (`db_read_override`) para que, cuando `resilient_read()` cambia de `replica` a `default` ante una caída, **todas las consultas y subconsultas** (`prefetch_related`, `select_related`) de esa petición se ejecuten en `default` sin volver a tocar la réplica caída.
- El `connect_timeout` de PostgreSQL está fijado en **1 segundo** (`services/common/base_settings.py`) para que el failover sea rápido y no bloquee al usuario.

### C. Degradación Elegante con Redis (`services/common/resilience.py`)
- Cada vez que una lectura tiene éxito desde PostgreSQL (réplica o primario), el resultado serializado se guarda automáticamente en Redis (*write-through cache*).
- Si **ambos** contenedores de PostgreSQL (`primary` y `replica`) se detienen, `resilient_read()` captura el `OperationalError`, recupera el JSON desde Redis y responde **HTTP 200** con los encabezados:
  - `X-DB-Source: redis-cache`
  - `X-Degraded-Mode: true`
- Si Redis mismo se cae, sus timeouts son de `0.5s` (*fail-fast*) y la API sigue funcionando normalmente contra PostgreSQL sin colgarse.

### D. Patrón Circuit Breaker (`services/common/resilience.py`)
Protege la comunicación entre `catalogo-service` e `interacciones-service` con una máquina de estados de 3 estados:
1. **`CLOSED` (Cerrado — normal):** Permite las llamadas HTTP a `interacciones-service` con timeout de `1.5s`.
2. **`OPEN` (Abierto — fallo detectado):** Tras `3` fallos consecutivos (`CIRCUIT_BREAKER_FAILURE_THRESHOLD=3`), el circuito se abre durante `15 segundos` (`CIRCUIT_BREAKER_RECOVERY_TIMEOUT=15`). Durante ese tiempo **no intenta siquiera conectar** (*fail-fast*), devolviendo inmediatamente el Home con el catálogo completo y `favoritos: []`, `continuar_viendo: []`, `degraded: true`.
3. **`HALF_OPEN` (Semi-abierto — recuperación):** Pasados los 15 segundos, deja pasar una petición de prueba. Si `interacciones-service` ya volvió, el circuito se cierra (`CLOSED`) y el Home vuelve a mostrar favoritos e historial automáticamente.

### E. Headers de Trazabilidad en cada Respuesta HTTP
Cada respuesta expone encabezados para auditar el comportamiento en vivo:
- `X-Served-By`: Réplica exacta que respondió (ej. `catalogo-1` o `catalogo-2`).
- `X-Service-Name`: Microservicio (`catalogo`, `usuarios`, `interacciones`).
- `X-DB-Source`: De dónde salieron los datos (`postgres-replica`, `postgres-primary-failover`, `postgres-primary` o `redis-cache`).
- `X-Degraded-Mode`: `false` en operación normal, `true` si hubo fallback.
- `X-Circuit-Breaker`: Estado del Circuit Breaker en `/home/` (`CLOSED`, `OPEN`, `HALF_OPEN`).

---

## 5. ¿A qué es tolerable el sistema? (Matriz de Tolerancia a Fallos)

| Fallo simulado | ¿El sistema sigue respondiendo? | Comportamiento exacto |
|---|---|---|
| Cae 1 réplica de Catálogo (`catalogo-1`) | **SÍ (100% normal)** | Nginx redirige automáticamente a `catalogo-2`. Cero errores. |
| Cae 1 réplica de Usuarios (`usuarios-1`) | **SÍ (100% normal)** | Nginx redirige automáticamente a `usuarios-2`. Cero errores. |
| Cae 1 réplica de Interacciones (`interacciones-1`) | **SÍ (100% normal)** | Nginx redirige automáticamente a `interacciones-2`. Cero errores. |
| Caen **ambas** réplicas de Interacciones | **SÍ (Modo Degradado)** | Catálogo y Usuarios siguen al 100%. El Home responde HTTP 200 sin favoritos/historial y el Circuit Breaker pasa a `OPEN`. |
| Cae `postgres-replica` | **SÍ (100% normal)** | Django conmuta lecturas automáticamente a `postgres-primary-failover`. |
| Cae `postgres-primary` (con `replica` viva) | **SÍ en lecturas / NO en escrituras** | Las lecturas siguen funcionando desde `postgres-replica`; las escrituras devuelven HTTP 503 controlado (sin tumbar el servidor). |
| Caen **ambos** PostgreSQL (`primary` y `replica`) | **SÍ en lecturas cacheadas (Degradado)** | Las lecturas ya visitadas responden HTTP 200 desde `redis-cache` con `X-Degraded-Mode: true`. |
| Cae `redis` | **SÍ (100% normal)** | Timeout rápido de `0.5s`; todas las consultas siguen sirviéndose desde PostgreSQL. |

### Límites honestos (por si te preguntan en la defensa)
1. **Nginx es el punto de entrada único en este laboratorio local:** En producción en la nube, Nginx se replicaría detrás de un Load Balancer gestionado (AWS ALB / Cloudflare / Keepalived con IP virtual).
2. **Failover de escrituras en PostgreSQL:** Si cae `postgres-primary`, las lecturas sobreviven (por `postgres-replica` y Redis), pero las escrituras (`POST`/`PUT`/`DELETE`) devuelven HTTP 503 hasta que vuelva el primario. Para failover automático de escrituras en producción se añadiría **Patroni + etcd** o **Pgpool-II** para promover la réplica a primario.
3. **Datos nunca cacheados sin PostgreSQL:** Si ambos PostgreSQL caen y el cliente pide una consulta que nunca se ejecutó antes (no existe en Redis), la API devuelve HTTP 503 controlado en lugar de un error 500.

---

## 6. Pruebas Reales Ejecutadas (`scripts/demo_resilience.py`)

Se ejecutó una batería automatizada real deteniendo e iniciando contenedores en vivo contra `http://localhost:8080`:

1. **Verificación de BD y Replicación:**
   - Se comprobó con `\dt` en `streamflix` que existen **exactamente las 12 tablas** de `bd_clonNetflix.txt`.
   - Se comprobó con `SELECT client_addr, state, sync_state FROM pg_stat_replication;` que `postgres-replica` está replicando en modo `streaming`.
2. **Prueba 1 — Balanceo Round-Robin:**
   - 6 peticiones consecutivas a `GET /api/catalogo/peliculas/` se alternaron entre `catalogo-1` y `catalogo-2`, todas servidas desde `postgres-replica`.
3. **Prueba 2 — Todos los Microservicios, Swagger y Dashboard:**
   - HTTP 200 verificado en todos los endpoints principales de Catálogo, Usuarios, Interacciones, sus 3 interfaces Swagger UI (`/docs/`) y el Dashboard (`/`).
4. **Prueba 3 (Escenario A) — Caída de Réplica:**
   - `docker stop streamflix-catalogo-1` → 4/4 peticiones respondieron HTTP 200 servidas por `catalogo-2` (0% de error).
5. **Prueba 4 (Escenario B) — Caída Total de Interacciones (Circuit Breaker):**
   - `docker stop streamflix-interacciones-1 streamflix-interacciones-2` → 6/6 peticiones a `/api/catalogo/home/1/` respondieron HTTP 200 con `degraded: true`, catálogo completo y transición del Circuit Breaker a `OPEN`.
6. **Prueba 5 (Escenario C) — Caída de PostgreSQL Replica:**
   - `docker stop streamflix-postgres-replica` → `GET /api/catalogo/peliculas/` respondió HTTP 200 con `X-DB-Source: postgres-primary-failover`.
7. **Prueba 6 (Escenario D) — Caída Total de PostgreSQL (Fallback Redis):**
   - `docker stop streamflix-postgres-primary streamflix-postgres-replica` → `GET /api/catalogo/peliculas/` respondió HTTP 200 con las 3 películas desde `X-DB-Source: redis-cache` y `X-Degraded-Mode: true`.

---

## 7. Estructura del Proyecto

```
API TIPO NETFLIX/
├── bd_clonNetflix.txt              # SQL original proporcionado (sin modificar)
├── docker-compose.yml              # Orquestación de los 11 contenedores
├── .env / .env.example             # Variables de entorno (.env excluido en .gitignore)
├── .gitignore                      # Archivos excluidos del repositorio Git
├── .gitattributes                  # Fuerza saltos de línea LF en scripts .sh y Dockerfile
├── README.md                       # Guía rápida de inicio y comandos de demo
├── EXPLICACION_ARQUITECTURA.md     # Este documento técnico detallado
├── db/
│   ├── primary/
│   │   ├── 01-replication.sh       # Configura WAL streaming y usuario replicator
│   │   └── 02-streamflix.sql       # Tablas y datos exactos de bd_clonNetflix.txt
│   └── replica/
│       └── entrypoint-replica.sh   # Ejecuta pg_basebackup e inicia Hot Standby
├── services/
│   ├── Dockerfile                  # Imagen única compartida para los 6 nodos Django
│   ├── requirements.txt            # Dependencias Python (Django, DRF, Spectacular, etc.)
│   ├── common/
│   │   ├── base_settings.py        # Configuración Django compartida (sin tablas extra)
│   │   ├── db_router.py            # PrimaryReplicaRouter con ContextVar para failover
│   │   ├── models.py               # Modelos unmanaged (managed = False) de las 12 tablas
│   │   └── resilience.py           # resilient_read, CircuitBreaker, Redis, Health, Middleware
│   ├── catalogo/                   # Microservicio de Catálogo + Home con Circuit Breaker
│   ├── usuarios/                   # Microservicio de Planes, Usuarios y Perfiles
│   ├── interacciones/              # Microservicio de Favoritos y Visualizaciones
│   └── ops_controller/             # Controlador HTTP sobre Docker socket para el Dashboard
├── nginx/
│   ├── nginx.conf                  # Load Balancer, Failover, /_ops/* y rutas /_health/*
│   └── html/                       # Dashboard web en tiempo real (HTML/CSS/JS)
└── scripts/
    ├── test_endpoints.py           # Pruebas funcionales CRUD de todos los microservicios
    └── demo_resilience.py          # Script automatizado de pruebas reales de resiliencia
```
