const API_NODES = [
  { id: "catalogo-1", container: "streamflix-catalogo-1", service: "Catálogo", url: "/_health/catalogo-1" },
  { id: "catalogo-2", container: "streamflix-catalogo-2", service: "Catálogo", url: "/_health/catalogo-2" },
  { id: "usuarios-1", container: "streamflix-usuarios-1", service: "Usuarios", url: "/_health/usuarios-1" },
  { id: "usuarios-2", container: "streamflix-usuarios-2", service: "Usuarios", url: "/_health/usuarios-2" },
  { id: "interacciones-1", container: "streamflix-interacciones-1", service: "Interacciones", url: "/_health/interacciones-1" },
  { id: "interacciones-2", container: "streamflix-interacciones-2", service: "Interacciones", url: "/_health/interacciones-2" },
];

const DATA_NODES = [
  { key: "postgres_primary", container: "streamflix-postgres-primary", name: "PostgreSQL Primary", role: "Escrituras + Failover de lecturas" },
  { key: "postgres_replica", container: "streamflix-postgres-replica", name: "PostgreSQL Read Replica", role: "Lecturas (WAL Streaming)" },
  { key: "redis", container: "streamflix-redis", name: "Redis Cache", role: "Caché + Respaldo Modo Degradado" },
];

const stats = {
  total: 0,
  ok: 0,
  degraded: 0,
  err: 0,
  latencySum: 0,
  replicas: {},
  dbSources: {},
  history: [], // { latency, kind: 'ok'|'warn'|'err' }
};

let trafficTimer = null;
let busyContainers = new Set();
let lastStateMap = {};

function logEvent(message, level = "info") {
  const feed = document.getElementById("events-feed");
  const div = document.createElement("div");
  div.className = `event-item ${level}`;
  div.innerHTML = `<span class="ev-time">${new Date().toLocaleTimeString()}</span> ${message}`;
  feed.prepend(div);
  while (feed.children.length > 40) {
    feed.removeChild(feed.lastChild);
  }
}

function showToast(message, level = "info") {
  const wrap = document.getElementById("toast-container");
  const el = document.createElement("div");
  el.className = `toast ${level}`;
  el.textContent = message;
  wrap.appendChild(el);
  setTimeout(() => el.remove(), 3800);
}

async function fetchDockerStates() {
  try {
    const res = await fetch("/_ops/containers", { cache: "no-store" });
    if (!res.ok) return {};
    const data = await res.json();
    const map = {};
    for (const c of data.containers || []) {
      map[c.name] = c;
    }
    return map;
  } catch {
    return {};
  }
}

async function pollClusterHealth() {
  const [dockerMap, apiResults] = await Promise.all([
    fetchDockerStates(),
    Promise.all(
      API_NODES.map(async (node) => {
        const start = performance.now();
        try {
          const res = await fetch(node.url, { cache: "no-store" });
          const latency = Math.round(performance.now() - start);
          if (!res.ok) return { ...node, state: "down", latency, data: null };
          const data = await res.json();
          const state = data.status === "healthy" ? "up" : data.status === "degraded" ? "degraded" : "down";
          return { ...node, state, latency, data };
        } catch {
          return { ...node, state: "down", latency: 0, data: null };
        }
      })
    ),
  ]);

  // Detectar cambios reales de contenedores y registrarlos en la bitácora
  for (const [name, info] of Object.entries(dockerMap)) {
    const prev = lastStateMap[name];
    if (prev && prev !== info.state) {
      const short = name.replace("streamflix-", "");
      if (info.state === "running") {
        logEvent(`Contenedor <strong>${short}</strong> ENCENDIDO (${info.status}).`, "ok");
      } else {
        logEvent(`Contenedor <strong>${short}</strong> APAGADO (${info.state}).`, "err");
      }
    }
    lastStateMap[name] = info.state;
  }

  renderApiNodes(apiResults, dockerMap);
  renderDataNodes(apiResults, dockerMap);
  renderReplicaChaosButtons(dockerMap);
  renderQuickNodeToggles(dockerMap);
  updateGlobalBanner(apiResults, dockerMap);

  document.getElementById("last-poll").textContent = `En vivo · ${new Date().toLocaleTimeString()}`;
}

function updateGlobalBanner(apiResults, dockerMap) {
  const allDocker = Object.values(dockerMap);
  const runningCount = allDocker.filter((c) => c.state === "running").length;
  const totalCount = allDocker.length || 9;
  document.getElementById("global-nodes-count").textContent = `${runningCount}/${totalCount} Contenedores UP`;

  const anyApiUp = apiResults.some((n) => n.state !== "down");
  const allApiUp = apiResults.every((n) => n.state === "up");
  const pill = document.getElementById("global-status-pill");
  const txt = document.getElementById("global-status-text");

  if (runningCount === totalCount && allApiUp) {
    pill.className = "status-pill ok";
    txt.textContent = "OPERATIVO (100% HA)";
  } else if (anyApiUp) {
    pill.className = "status-pill warn";
    txt.textContent = "TOLERANDO FALLOS / DEGRADADO";
  } else {
    pill.className = "status-pill err";
    txt.textContent = "CAÍDA TOTAL (SIN SERVICIO)";
  }
}

function renderApiNodes(results, dockerMap) {
  const grid = document.getElementById("api-nodes-grid");
  grid.innerHTML = results
    .map((n) => {
      const dInfo = dockerMap[n.container];
      const isRunning = dInfo ? dInfo.state === "running" : n.state !== "down";
      const isBusy = busyContainers.has(n.container);
      const label = n.state === "up" ? "ONLINE" : n.state === "degraded" ? "DEGRADADO" : isRunning ? "INICIANDO" : "APAGADO";
      const cardCls = n.state === "up" ? "up" : n.state === "degraded" ? "degraded" : "down";
      const cb = n.data?.circuit_breaker;
      const cbHtml = cb
        ? `<div class="node-meta">Circuit Breaker: <span class="badge ${
            cb.state === "CLOSED" ? "up" : cb.state === "OPEN" ? "down" : "degraded"
          }">${cb.state}</span></div>`
        : "";

      return `
        <div class="node-card ${cardCls}">
          <div class="node-top">
            <span class="node-name">${n.id}</span>
            <span class="badge ${cardCls}">${label}</span>
          </div>
          <div class="node-meta">Servicio: <strong>${n.service}</strong></div>
          <div class="node-meta">${
            n.state !== "down" ? `Health OK · ${n.latency} ms` : isRunning ? "Esperando Gunicorn..." : "Nginx redirige tráfico"
          }</div>
          ${cbHtml}
          <div class="node-actions">
            <button class="power-btn ${isRunning ? "stop" : "start"}"
                    ${isBusy ? "disabled" : ""}
                    onclick="toggleContainer('${n.container}', '${isRunning ? "stop" : "start"}')">
              ${isBusy ? "..." : isRunning ? "⏻ Apagar" : "▶ Encender"}
            </button>
            <button class="power-btn restart" title="Reiniciar"
                    ${isBusy || !isRunning ? "disabled" : ""}
                    onclick="toggleContainer('${n.container}', 'restart')">↻</button>
          </div>
        </div>
      `;
    })
    .join("");
}

function renderDataNodes(apiResults, dockerMap) {
  const healthyNode = apiResults.find((r) => r.data && r.data.dependencies);
  const deps = healthyNode?.data?.dependencies || {};
  const grid = document.getElementById("deps-grid");

  grid.innerHTML = DATA_NODES.map((node) => {
    const dInfo = dockerMap[node.container];
    const isRunning = dInfo ? dInfo.state === "running" : deps[node.key]?.status === "up";
    const depInfo = deps[node.key];
    const isHealthy = depInfo ? depInfo.status === "up" : isRunning;
    const cls = isRunning && isHealthy ? "up" : "down";
    const isBusy = busyContainers.has(node.container);

    return `
      <div class="node-card ${cls}">
        <div class="node-top">
          <span class="node-name">${node.name}</span>
          <span class="badge ${cls}">${isRunning ? (isHealthy ? "UP" : "INICIANDO") : "APAGADO"}</span>
        </div>
        <div class="node-meta">${node.role}</div>
        <div class="node-meta">${
          isRunning
            ? depInfo?.latency_ms !== undefined
              ? `Conexión OK · ${depInfo.latency_ms} ms`
              : dInfo?.status || "Contenedor activo"
            : "Contenedor detenido (Docker exited)"
        }</div>
        <div class="node-actions">
          <button class="power-btn ${isRunning ? "stop" : "start"}"
                  ${isBusy ? "disabled" : ""}
                  onclick="toggleContainer('${node.container}', '${isRunning ? "stop" : "start"}')">
            ${isBusy ? "..." : isRunning ? "⏻ Apagar" : "▶ Encender"}
          </button>
          <button class="power-btn restart" title="Reiniciar"
                  ${isBusy || !isRunning ? "disabled" : ""}
                  onclick="toggleContainer('${node.container}', 'restart')">↻</button>
        </div>
      </div>
    `;
  }).join("");
}

function renderReplicaChaosButtons(dockerMap) {
  const grid = document.getElementById("replica-chaos-grid");
  if (!grid) return;
  const siblings = {
    "catalogo-1": "catalogo-2",
    "catalogo-2": "catalogo-1",
    "usuarios-1": "usuarios-2",
    "usuarios-2": "usuarios-1",
    "interacciones-1": "interacciones-2",
    "interacciones-2": "interacciones-1",
  };
  grid.innerHTML = API_NODES.map((n) => {
    const isRunning = dockerMap[n.container]?.state === "running";
    const isBusy = busyContainers.has(n.container);
    const nextAction = isRunning ? "stop" : "start";
    const badge = isRunning
      ? `<span class="badge up">● ON</span>`
      : `<span class="badge down">○ OFF</span>`;
    return `
      <button class="chaos-btn compact ${isRunning ? "live-on" : "live-off"}"
              ${isBusy ? "disabled" : ""}
              onclick="toggleContainer('${n.container}', '${nextAction}')">
        <div class="node-top">
          <span class="chaos-title">${n.id}</span>
          ${badge}
        </div>
        <span class="chaos-sub">${
          isBusy
            ? "Aplicando cambio..."
            : isRunning
            ? `Clic para apagar (queda <code>${siblings[n.id]}</code>)`
            : "Apagado · Clic para encender"
        }</span>
      </button>
    `;
  }).join("");
}

function renderQuickNodeToggles(dockerMap) {
  const wrap = document.getElementById("ep-quick-nodes");
  if (!wrap) return;
  const all = [
    ...API_NODES.map((n) => ({ container: n.container, label: n.id })),
    { container: "streamflix-postgres-primary", label: "pg-primary" },
    { container: "streamflix-postgres-replica", label: "pg-replica" },
    { container: "streamflix-redis", label: "redis" },
  ];
  wrap.innerHTML = all
    .map((item) => {
      const isRunning = dockerMap[item.container]?.state === "running";
      const isBusy = busyContainers.has(item.container);
      const nextAction = isRunning ? "stop" : "start";
      return `
        <button class="node-pill-btn ${isRunning ? "on" : "off"}"
                ${isBusy ? "disabled" : ""}
                title="Clic para ${isRunning ? "APAGAR" : "ENCENDER"} ${item.label}"
                onclick="toggleContainer('${item.container}', '${nextAction}')">
          <span>${isRunning ? "●" : "○"}</span>
          <span>${item.label}</span>
        </button>
      `;
    })
    .join("");
}

window.toggleContainer = async function (containerName, action) {
  busyContainers.add(containerName);
  pollClusterHealth();
  const short = containerName.replace("streamflix-", "");
  const verb = action === "stop" ? "Apagando" : action === "start" ? "Encendiendo" : "Reiniciando";
  showToast(`${verb} ${short}...`, action === "stop" ? "warn" : "info");

  try {
    const res = await fetch(`/_ops/containers/${containerName}/${action}`, { method: "POST" });
    const data = await res.json();
    if (res.ok && data.ok) {
      showToast(`${short}: acción '${action}' completada.`, action === "stop" ? "warn" : "ok");
    } else {
      showToast(`Error en ${short}: ${data.error || data.http_code}`, "err");
    }
  } catch (err) {
    showToast(`No se pudo contactar a ops-controller: ${err.message}`, "err");
  } finally {
    busyContainers.delete(containerName);
    await pollClusterHealth();
  }
};

async function runScenario(scenario) {
  const buttons = document.querySelectorAll(".chaos-btn, #btn-quick-restore");
  const indicator = document.getElementById("ops-busy-indicator");
  buttons.forEach((b) => (b.disabled = true));
  indicator.classList.remove("hidden");

  logEvent(`Ejecutando escenario: <strong>${scenario}</strong>...`, scenario === "restore-all" ? "ok" : "warn");
  showToast(`Aplicando escenario '${scenario}' en Docker...`, scenario === "restore-all" ? "ok" : "warn");

  try {
    const res = await fetch(`/_ops/scenarios/${scenario}`, { method: "POST" });
    if (!res.ok) {
      const err = await res.json().catch(() => ({}));
      showToast(`Error ejecutando escenario: ${err.error || res.status}`, "err");
    } else {
      showToast(`Escenario '${scenario}' aplicado.`, scenario === "restore-all" ? "ok" : "warn");
      if (scenario === "kill-interacciones" || scenario === "restore-all") {
        setTimeout(loadHomePreview, 1200);
      }
    }
  } catch (err) {
    showToast(`Fallo de red en ops-controller: ${err.message}`, "err");
  } finally {
    buttons.forEach((b) => (b.disabled = false));
    indicator.classList.add("hidden");
    await pollClusterHealth();
  }
}

async function sendTestRequest() {
  const endpoint = document.getElementById("endpoint-select").value;
  const start = performance.now();
  stats.total += 1;

  let statusCode = "ERR";
  let servedBy = "-";
  let dbSource = "-";
  let degraded = "false";
  let cbState = "-";
  let kind = "err";

  try {
    const res = await fetch(endpoint, { cache: "no-store" });
    statusCode = res.status;
    servedBy = res.headers.get("X-Served-By") || "nginx";
    dbSource = res.headers.get("X-DB-Source") || "-";
    degraded = res.headers.get("X-Degraded-Mode") || "false";
    cbState = res.headers.get("X-Circuit-Breaker") || "-";

    if (res.ok) {
      stats.ok += 1;
      if (degraded === "true") {
        stats.degraded += 1;
        kind = "warn";
      } else {
        kind = "ok";
      }
      stats.replicas[servedBy] = (stats.replicas[servedBy] || 0) + 1;
      if (dbSource !== "-") {
        stats.dbSources[dbSource] = (stats.dbSources[dbSource] || 0) + 1;
      }
    } else {
      stats.err += 1;
    }
  } catch {
    stats.err += 1;
  }

  const latency = Math.round(performance.now() - start);
  stats.latencySum += latency;
  stats.history.push({ latency, kind, statusCode });
  if (stats.history.length > 40) stats.history.shift();

  updateMetrics();
  drawLiveChart();
  appendLogRow({ time: new Date().toLocaleTimeString(), statusCode, servedBy, dbSource, degraded, cbState, latency });
}

function updateMetrics() {
  document.getElementById("m-total").textContent = stats.total;
  document.getElementById("m-ok").textContent = stats.ok;
  document.getElementById("m-degraded").textContent = stats.degraded;
  document.getElementById("m-err").textContent = stats.err;

  const avail = stats.total > 0 ? ((stats.ok / stats.total) * 100).toFixed(1) : "100.0";
  document.getElementById("m-avail").textContent = `${avail}%`;

  const avgLat = stats.total > 0 ? Math.round(stats.latencySum / stats.total) : 0;
  document.getElementById("m-latency").textContent = `${avgLat} ms`;

  renderBars("replica-bars", stats.replicas, false);
  renderBars("db-bars", stats.dbSources, true);
}

function renderBars(containerId, map, isDb) {
  const el = document.getElementById(containerId);
  const entries = Object.entries(map).sort((a, b) => b[1] - a[1]);
  if (!entries.length) {
    el.innerHTML = `<span class="muted">Sin datos aún</span>`;
    return;
  }
  const total = entries.reduce((acc, [, v]) => acc + v, 0) || 1;
  el.innerHTML = entries
    .map(([k, v]) => {
      const pct = Math.round((v / total) * 100);
      return `
        <div class="bar-row">
          <div class="bar-row-top"><strong>${k}</strong><span>${v} (${pct}%)</span></div>
          <div class="bar-track"><div class="bar-fill ${isDb ? "db" : ""}" style="width:${pct}%"></div></div>
        </div>
      `;
    })
    .join("");
}

function drawLiveChart() {
  const canvas = document.getElementById("live-chart");
  const ctx = canvas.getContext("2d");
  const W = canvas.width;
  const H = canvas.height;
  ctx.clearRect(0, 0, W, H);

  // Líneas guía horizontales
  ctx.strokeStyle = "rgba(255,255,255,0.06)";
  ctx.lineWidth = 1;
  for (let i = 1; i <= 3; i++) {
    const y = (H / 4) * i;
    ctx.beginPath();
    ctx.moveTo(0, y);
    ctx.lineTo(W, y);
    ctx.stroke();
  }

  if (!stats.history.length) {
    ctx.fillStyle = "#6b7280";
    ctx.font = "13px sans-serif";
    ctx.fillText("Pulsa 'Iniciar Tráfico en Vivo' o 'Ráfaga ×10' para graficar peticiones reales...", 20, H / 2);
    return;
  }

  const maxLat = Math.max(100, ...stats.history.map((h) => h.latency));
  const slotW = W / 40;

  stats.history.forEach((pt, idx) => {
    const x = idx * slotW + 4;
    const barW = Math.max(6, slotW - 5);
    const ratio = Math.min(1, pt.latency / maxLat);
    const barH = Math.max(10, ratio * (H - 30));
    const y = H - barH - 8;

    ctx.fillStyle = pt.kind === "ok" ? "#22c55e" : pt.kind === "warn" ? "#f59e0b" : "#e50914";
    ctx.fillRect(x, y, barW, barH);
  });

  ctx.fillStyle = "#9ca3af";
  ctx.font = "11px monospace";
  ctx.fillText(`Max: ${maxLat} ms`, W - 92, 16);
}

function appendLogRow(row) {
  const tbody = document.getElementById("log-tbody");
  const tr = document.createElement("tr");
  const statusBadge =
    row.statusCode === 200
      ? `<span class="badge up">200</span>`
      : `<span class="badge down">${row.statusCode}</span>`;
  const degBadge =
    row.degraded === "true" ? `<span class="badge degraded">SÍ</span>` : `<span class="badge up">NO</span>`;
  tr.innerHTML = `
    <td>${row.time}</td>
    <td>${statusBadge}</td>
    <td><strong>${row.servedBy}</strong></td>
    <td>${row.dbSource}</td>
    <td>${degBadge}</td>
    <td>${row.cbState}</td>
    <td>${row.latency} ms</td>
  `;
  tbody.prepend(tr);
  while (tbody.children.length > 30) {
    tbody.removeChild(tbody.lastChild);
  }
}

async function loadHomePreview() {
  const perfilId = document.getElementById("perfil-select").value;
  const banner = document.getElementById("home-banner");
  const meta = document.getElementById("home-meta");

  try {
    const res = await fetch(`/api/catalogo/home/${perfilId}/`, { cache: "no-store" });
    if (!res.ok) {
      banner.className = "banner err";
      banner.textContent = `SIN SERVICIO (HTTP ${res.status}): Catálogo no disponible en este momento.`;
      meta.innerHTML = "";
      ["home-peliculas", "home-series", "home-favoritos", "home-viendo"].forEach(
        (id) => (document.getElementById(id).innerHTML = `<span class="muted">Servicio no disponible</span>`)
      );
      return;
    }
    const data = await res.json();

    if (data.degraded) {
      banner.className = "banner warn";
      banner.textContent = `⚠ MODO DEGRADADO ACTIVO: ${data.degraded_reason}`;
    } else {
      banner.className = "banner ok";
      banner.textContent = `✓ Sistema operando al 100% — Catálogo e Interacciones sincronizados sin degradación.`;
    }

    meta.innerHTML = `
      <span class="chip">Catálogo: <strong>${data.served_by}</strong></span>
      <span class="chip">Interacciones: <strong>${data.interacciones_served_by || "FALLBACK"}</strong></span>
      <span class="chip">Origen BD: <strong>${data.db_source}</strong></span>
      <span class="chip">Circuit Breaker: <strong>${data.circuit_breaker?.state || "-"}</strong></span>
    `;

    document.getElementById("home-peliculas").innerHTML =
      data.peliculas
        .map(
          (p) => `
        <div class="item-card">
          <div class="item-title">${p.titulo} (${p.anio})</div>
          <div class="item-sub">${p.clasificacion || ""} · ${p.duracion_minutos} min · ★ ${p.calificacion}</div>
        </div>`
        )
        .join("") || `<span class="muted">Sin películas</span>`;

    document.getElementById("home-series").innerHTML =
      data.series
        .map(
          (s) => `
        <div class="item-card">
          <div class="item-title">${s.titulo} (${s.anio_lanzamiento})</div>
          <div class="item-sub">${s.estado} · ${s.clasificacion || ""} · ★ ${s.calificacion}</div>
        </div>`
        )
        .join("") || `<span class="muted">Sin series</span>`;

    document.getElementById("home-favoritos").innerHTML =
      data.favoritos.length
        ? data.favoritos
            .map(
              (f) => `
            <div class="item-card">
              <div class="item-title">${f.pelicula_titulo || f.serie_titulo || "Contenido"}</div>
              <div class="item-sub">Favorito #${f.id}</div>
            </div>`
            )
            .join("")
        : `<span class="muted">${data.degraded ? "Deshabilitado temporalmente (Circuit Breaker / Fallback)" : "Sin favoritos"}</span>`;

    document.getElementById("home-viendo").innerHTML =
      data.continuar_viendo.length
        ? data.continuar_viendo
            .map(
              (v) => `
            <div class="item-card">
              <div class="item-title">${v.pelicula_titulo || v.episodio_titulo || "Contenido"}</div>
              <div class="item-sub">Progreso: ${v.porcentaje_visto}%</div>
              <div class="progress-bar"><div class="progress-fill" style="width:${v.porcentaje_visto}%"></div></div>
            </div>`
            )
            .join("")
        : `<span class="muted">${data.degraded ? "Deshabilitado temporalmente (Circuit Breaker / Fallback)" : "Sin visualizaciones"}</span>`;
  } catch (err) {
    banner.className = "banner err";
    banner.textContent = `No se pudo conectar con el Gateway: ${err.message}`;
  }
}

function startTraffic() {
  const speed = Number(document.getElementById("speed-select").value);
  const btn = document.getElementById("btn-toggle-traffic");
  if (trafficTimer) clearInterval(trafficTimer);
  sendTestRequest();
  trafficTimer = setInterval(sendTestRequest, speed);
  btn.textContent = "⏸ Pausar Tráfico en Vivo";
  btn.classList.add("running");
}

function stopTraffic() {
  const btn = document.getElementById("btn-toggle-traffic");
  if (trafficTimer) {
    clearInterval(trafficTimer);
    trafficTimer = null;
  }
  btn.textContent = "▶ Iniciar Tráfico en Vivo";
  btn.classList.remove("running");
}

document.getElementById("btn-toggle-traffic").addEventListener("click", () => {
  if (trafficTimer) stopTraffic();
  else startTraffic();
});

document.getElementById("speed-select").addEventListener("change", () => {
  if (trafficTimer) startTraffic();
});

document.getElementById("btn-single").addEventListener("click", sendTestRequest);

document.getElementById("btn-burst").addEventListener("click", async () => {
  for (let i = 0; i < 10; i++) {
    await sendTestRequest();
  }
});

document.getElementById("btn-reset").addEventListener("click", () => {
  stats.total = 0;
  stats.ok = 0;
  stats.degraded = 0;
  stats.err = 0;
  stats.latencySum = 0;
  stats.replicas = {};
  stats.dbSources = {};
  stats.history = [];
  document.getElementById("log-tbody").innerHTML = "";
  updateMetrics();
  drawLiveChart();
});

document.querySelectorAll(".chaos-btn[data-scenario]").forEach((btn) => {
  btn.addEventListener("click", () => runScenario(btn.dataset.scenario));
});

document.getElementById("btn-quick-restore").addEventListener("click", () => runScenario("restore-all"));
document.getElementById("btn-load-home").addEventListener("click", loadHomePreview);
document.getElementById("perfil-select").addEventListener("change", loadHomePreview);

// Inicialización
drawLiveChart();
pollClusterHealth();
setInterval(pollClusterHealth, 1500);
loadHomePreview();

// ============================================================================
// PROBADOR EN VIVO DE TODOS LOS ENDPOINTS (¿QUÉ DA Y QUÉ NO DA?)
// ============================================================================
const TEST_ENDPOINTS = [
  { id: "ep-peliculas", service: "Catálogo", method: "GET", path: "/api/catalogo/peliculas/" },
  { id: "ep-series", service: "Catálogo", method: "GET", path: "/api/catalogo/series/" },
  { id: "ep-generos", service: "Catálogo", method: "GET", path: "/api/catalogo/generos/" },
  { id: "ep-home", service: "Catálogo + CB", method: "GET", path: "/api/catalogo/home/1/" },
  { id: "ep-planes", service: "Usuarios", method: "GET", path: "/api/usuarios/planes/" },
  { id: "ep-usuarios", service: "Usuarios", method: "GET", path: "/api/usuarios/usuarios/" },
  { id: "ep-perfiles", service: "Usuarios", method: "GET", path: "/api/usuarios/perfiles/" },
  { id: "ep-favoritos", service: "Interacciones", method: "GET", path: "/api/interacciones/favoritos/?perfil_id=1" },
  { id: "ep-visualizaciones", service: "Interacciones", method: "GET", path: "/api/interacciones/visualizaciones/?perfil_id=1" },
];

const epState = {};
let autoEpTimer = null;

function renderEndpointMatrix() {
  const grid = document.getElementById("ep-matrix");
  let okCount = 0;
  let warnCount = 0;
  let errCount = 0;

  grid.innerHTML = TEST_ENDPOINTS.map((ep) => {
    const st = epState[ep.id];
    const cls = !st ? "" : st.kind;
    if (st?.kind === "ok") okCount++;
    else if (st?.kind === "warn") warnCount++;
    else if (st?.kind === "err") errCount++;

    const badgeText = !st
      ? "SIN PROBAR"
      : st.kind === "ok"
      ? `DA (${st.status})`
      : st.kind === "warn"
      ? `DEGRADADO (${st.status})`
      : `NO DA (${st.status})`;
    const badgeCls = !st ? "info" : st.kind === "ok" ? "up" : st.kind === "warn" ? "degraded" : "down";

    return `
      <div class="ep-card ${cls}">
        <div class="ep-top">
          <div class="ep-route"><span class="ep-method">${ep.method}</span>${ep.path}</div>
          <span class="badge ${badgeCls}">${badgeText}</span>
        </div>
        <div class="ep-meta">
          <span>Servicio: <strong>${ep.service}</strong></span>
          ${st ? `<span>Réplica: <strong>${st.servedBy}</strong></span>` : ""}
          ${st ? `<span>BD: <strong>${st.dbSource}</strong></span>` : ""}
          ${st && st.cb !== "-" ? `<span>CB: <strong>${st.cb}</strong></span>` : ""}
          ${st ? `<span>${st.latency} ms</span>` : ""}
        </div>
        <div class="ep-actions">
          <button class="ep-btn" onclick="testAndShowEndpoint('${ep.id}')">▶ Probar</button>
          ${st ? `<button class="ep-btn" onclick="showEndpointResponse('${ep.id}')">{ } Ver JSON</button>` : ""}
        </div>
      </div>
    `;
  }).join("");

  const summary = document.getElementById("ep-summary");
  const totalTested = okCount + warnCount + errCount;
  summary.innerHTML = totalTested
    ? `
      <span class="chip">Probados: <strong>${totalTested}/${TEST_ENDPOINTS.length}</strong></span>
      <span class="chip" style="border-color:var(--green)">✓ Dan normal: <strong>${okCount}</strong></span>
      <span class="chip" style="border-color:var(--amber)">⚠ Dan degradado: <strong>${warnCount}</strong></span>
      <span class="chip" style="border-color:var(--red)">✕ No dan: <strong>${errCount}</strong></span>
    `
    : `<span class="muted">Pulsa "Probar Todos los Endpoints" para verificar qué responde en este momento.</span>`;
}

window.testSingleEndpoint = async function (id) {
  const ep = TEST_ENDPOINTS.find((e) => e.id === id);
  if (!ep) return;
  const start = performance.now();
  try {
    const res = await fetch(ep.path, { cache: "no-store" });
    const latency = Math.round(performance.now() - start);
    const servedBy = res.headers.get("X-Served-By") || "nginx";
    const dbSource = res.headers.get("X-DB-Source") || "-";
    const degraded = res.headers.get("X-Degraded-Mode") === "true";
    const cb = res.headers.get("X-Circuit-Breaker") || "-";
    const raw = await res.text();
    let parsed = raw;
    try {
      parsed = JSON.stringify(JSON.parse(raw), null, 2);
    } catch {}

    epState[id] = {
      status: res.status,
      kind: !res.ok ? "err" : degraded ? "warn" : "ok",
      servedBy,
      dbSource,
      degraded,
      cb,
      latency,
      body: parsed,
    };
  } catch (err) {
    epState[id] = {
      status: "ERR",
      kind: "err",
      servedBy: "-",
      dbSource: "-",
      degraded: false,
      cb: "-",
      latency: Math.round(performance.now() - start),
      body: String(err),
    };
  }
  renderEndpointMatrix();
};

window.testAndShowEndpoint = async function (id) {
  await window.testSingleEndpoint(id);
  window.showEndpointResponse(id);
};

window.showEndpointResponse = function (id) {
  const ep = TEST_ENDPOINTS.find((e) => e.id === id);
  const st = epState[id];
  if (!ep || !st) return;
  document.getElementById("ep-response-title").textContent = `${ep.method} ${ep.path}`;
  document.getElementById("ep-response-headers").innerHTML = `
    <span class="badge ${st.kind === "ok" ? "up" : st.kind === "warn" ? "degraded" : "down"}">HTTP ${st.status}</span>
    <span class="chip">Réplica: <strong>${st.servedBy}</strong></span>
    <span class="chip">BD: <strong>${st.dbSource}</strong></span>
    <span class="chip">Degradado: <strong>${st.degraded ? "SÍ" : "NO"}</strong></span>
    ${st.cb !== "-" ? `<span class="chip">CB: <strong>${st.cb}</strong></span>` : ""}
    <span class="chip">${st.latency} ms</span>
  `;
  document.getElementById("ep-response-body").textContent = st.body;
};

async function testAllEndpoints() {
  await Promise.all(TEST_ENDPOINTS.map((ep) => window.testSingleEndpoint(ep.id)));
}

document.getElementById("btn-test-all-ep").addEventListener("click", testAllEndpoints);

document.getElementById("btn-test-write").addEventListener("click", async () => {
  const start = performance.now();
  try {
    const res = await fetch("/api/interacciones/favoritos/", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ perfil: 2, serie: 1 }),
    });
    const latency = Math.round(performance.now() - start);
    const data = await res.json().catch(() => ({}));
    const servedBy = res.headers.get("X-Served-By") || "nginx";
    if (res.status === 201 && data.id) {
      await fetch(`/api/interacciones/favoritos/${data.id}/`, { method: "DELETE" });
      showToast(`✍ Escritura OK (201) en postgres-primary vía ${servedBy} (${latency} ms)`, "ok");
      logEvent(`Prueba de escritura POST /favoritos/ exitosa en <strong>postgres-primary</strong> (${servedBy}, ${latency} ms).`, "ok");
    } else {
      showToast(`✕ Escritura falló (HTTP ${res.status}): requiere PostgreSQL Primary e Interacciones activos`, "err");
      logEvent(`Prueba de escritura POST falló con <strong>HTTP ${res.status}</strong> (Primary o Interacciones caídos).`, "err");
    }
    document.getElementById("ep-response-title").textContent = `POST /api/interacciones/favoritos/ (Prueba de Escritura)`;
    document.getElementById("ep-response-headers").innerHTML = `
      <span class="badge ${res.status === 201 ? "up" : "down"}">HTTP ${res.status}</span>
      <span class="chip">Réplica: <strong>${servedBy}</strong></span>
      <span class="chip">BD: <strong>${res.status === 201 ? "postgres-primary" : "no disponible"}</strong></span>
      <span class="chip">${latency} ms</span>
    `;
    document.getElementById("ep-response-body").textContent = JSON.stringify(data, null, 2);
  } catch (err) {
    showToast(`Error de red al probar escritura: ${err.message}`, "err");
  }
});

document.getElementById("btn-auto-ep").addEventListener("click", (e) => {
  if (autoEpTimer) {
    clearInterval(autoEpTimer);
    autoEpTimer = null;
    e.target.textContent = "↻ Auto (3s): OFF";
  } else {
    testAllEndpoints();
    autoEpTimer = setInterval(testAllEndpoints, 3000);
    e.target.textContent = "↻ Auto (3s): ON";
  }
});

// Navegación por pestañas
document.querySelectorAll(".tab-btn").forEach((btn) => {
  btn.addEventListener("click", () => {
    document.querySelectorAll(".tab-btn").forEach((b) => b.classList.remove("active"));
    document.querySelectorAll(".tab-pane").forEach((p) => p.classList.remove("active"));
    btn.classList.add("active");
    document.getElementById(btn.dataset.tab).classList.add("active");
    if (btn.dataset.tab === "tab-traffic") {
      drawLiveChart();
    }
  });
});

renderEndpointMatrix();
testAllEndpoints().then(() => window.showEndpointResponse("ep-home"));
