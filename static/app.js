"use strict";

const byId = (id) => document.getElementById(id);
const dateFormat = new Intl.DateTimeFormat("es", {
  dateStyle: "medium",
  timeStyle: "medium",
});
const numberFormat = new Intl.NumberFormat("es", { maximumFractionDigits: 1 });
let refreshing = false;

function element(tag, className, content) {
  const item = document.createElement(tag);
  if (className) item.className = className;
  if (content !== undefined) item.textContent = content;
  return item;
}

function badge(label, tone) {
  return element("span", "badge " + tone, label);
}

function dateTime(value) {
  if (!value) return element("span", "", "—");
  // SQLite returns naive timestamps for values the backend records in UTC.
  const iso = /(?:Z|[+-]\d{2}:\d{2})$/i.test(value) ? value : value + "Z";
  const date = new Date(iso);
  if (Number.isNaN(date.getTime())) return element("span", "", "—");
  const time = element("time", "", dateFormat.format(date));
  time.dateTime = date.toISOString();
  return time;
}

function metricBar(label, value) {
  const available = Number.isFinite(value);
  const tone = !available ? "" : value >= 90 ? "bad" : value >= 75 ? "warn" : "good";
  const metric = element("div", "metric " + tone);
  const heading = element("div", "metric-label", label);
  heading.append(element("span", "", available ? numberFormat.format(value) + " %" : "Sin datos"));
  metric.append(heading);
  if (available) {
    const progress = element("progress");
    progress.max = 100;
    progress.value = Math.min(100, Math.max(0, value));
    progress.setAttribute("aria-label", label);
    metric.append(progress);
  }
  return metric;
}

function nodeCard(node) {
  const card = element("article", "node");
  const header = element("div", "node-header");
  header.append(element("h3", "", node.hostname), badge(node.status, node.status === "ONLINE" ? "good" : "bad"));

  const metric = node.latest_metric;
  const metadata = element("div", "metadata");
  const seen = element("p", "", "Última conexión · ");
  seen.append(dateTime(node.last_seen));
  const latency = metric?.latency_ms;
  metadata.append(
    element("p", "", [node.ip_address, node.os_info].filter(Boolean).join(" · ")),
    seen,
    element("p", "", "Latencia · " + (Number.isFinite(latency) ? numberFormat.format(latency) + " ms" : "Sin datos")),
  );

  const services = element("div", "services");
  services.append(element("span", "", "Servicios"));
  const states = Object.entries(metric?.services_status ?? {});
  for (const [name, healthy] of states) {
    services.append(badge(name + " · " + (healthy ? "OK" : "CAÍDO"), healthy ? "good" : "bad"));
  }
  if (!states.length) services.append(element("span", "metadata", "Sin datos"));

  card.append(
    header,
    metadata,
    metricBar("CPU", metric?.cpu_percent),
    metricBar("RAM", metric?.ram_percent),
    metricBar("Disco", metric?.disk_percent),
    services,
  );
  return card;
}

function renderNodes(nodes) {
  byId("total").textContent = nodes.length;
  byId("online").textContent = nodes.filter((node) => node.status === "ONLINE").length;
  byId("offline").textContent = nodes.filter((node) => node.status === "OFFLINE").length;
  byId("nodes").replaceChildren(...nodes.map(nodeCard));
  const message = byId("nodes-message");
  message.hidden = nodes.length > 0;
  message.textContent = "Todavía no hay nodos registrados.";
}

function incidentRow(incident, hostnames) {
  const row = element("tr");
  const cells = [
    badge(incident.severity, incident.severity === "CRITICAL" ? "bad" : "warn"),
    incident.hostname ?? hostnames.get(incident.node_id) ?? ("Nodo #" + incident.node_id),
    incident.metric_type,
    incident.message,
    badge(incident.resolved ? "RESUELTO" : "ACTIVO", incident.resolved ? "good" : "bad"),
    dateTime(incident.created_at),
  ];
  for (const value of cells) {
    const cell = element("td");
    cell.append(value);
    row.append(cell);
  }
  return row;
}

function incidentMessage(message) {
  const row = element("tr");
  const cell = element("td", "empty", message);
  cell.colSpan = 6;
  row.append(cell);
  byId("incidents").replaceChildren(row);
}

async function fetchList(resource) {
  const response = await fetch("/api/v1/" + resource, {
    cache: "no-store",
    signal: AbortSignal.timeout(8000),
  });
  if (!response.ok) throw new Error("HTTP " + response.status);
  const data = await response.json();
  if (!Array.isArray(data)) throw new Error("Formato de respuesta inesperado");
  return data;
}

const data = { nodes: null, incidents: null };

async function refresh() {
  if (refreshing) return;
  refreshing = true;
  byId("refresh").disabled = true;
  try {
    const [nodes, incidents] = await Promise.allSettled([fetchList("nodes"), fetchList("incidents")]);
    const nodesOk = nodes.status === "fulfilled";
    const incidentsOk = incidents.status === "fulfilled";
    if (nodesOk) data.nodes = nodes.value;
    if (incidentsOk) data.incidents = incidents.value;

    if (data.nodes) {
      renderNodes(data.nodes);
    } else {
      byId("nodes-message").textContent = "No se pudieron cargar los nodos.";
    }

    if (data.incidents) {
      byId("active").textContent = data.incidents.filter((incident) => !incident.resolved).length;
      const hostnames = new Map((data.nodes ?? []).map((node) => [node.id, node.hostname]));
      if (data.incidents.length) {
        byId("incidents").replaceChildren(...data.incidents.map((incident) => incidentRow(incident, hostnames)));
      } else {
        incidentMessage("Todavía no hay incidentes registrados.");
      }
    } else {
      incidentMessage("No se pudieron cargar los incidentes.");
    }

    const connection = byId("connection");
    const sync = byId("sync");
    if (nodesOk && incidentsOk) {
      connection.className = "connection good";
      connection.textContent = "API conectada";
      sync.textContent = "Última actualización · " + dateFormat.format(new Date()) + " · Cada 5 s";
    } else {
      connection.className = "connection " + (nodesOk || incidentsOk ? "warn" : "bad");
      connection.textContent = nodesOk || incidentsOk ? "API con respuesta parcial" : "API sin conexión";
      const unavailable = [!nodesOk && "nodos", !incidentsOk && "incidentes"].filter(Boolean).join(" e ");
      sync.textContent = "Sin actualización de " + unavailable + " · Reintento automático";
    }
  } finally {
    refreshing = false;
    byId("refresh").disabled = false;
  }
}

byId("refresh").addEventListener("click", refresh);
void refresh();
setInterval(refresh, 5000);
