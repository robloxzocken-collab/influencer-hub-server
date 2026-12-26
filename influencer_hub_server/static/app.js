const byId = (id) => document.getElementById(id);
let apiToken = localStorage.getItem("influencerHubToken") || "";
let currentSettings = null;
byId("api-token").value = apiToken;

function showMessage(text, isError = false) {
  byId("message").textContent = text;
  byId("message").classList.toggle("error", isError);
}

function formatDate(value) {
  if (!value) return "Never";
  const date = new Date(value);
  return Number.isNaN(date.getTime()) ? value : date.toLocaleString();
}

async function api(path, options = {}) {
  const headers = new Headers(options.headers || {});
  if (apiToken) headers.set("Authorization", `Bearer ${apiToken}`);
  if (options.body) headers.set("Content-Type", "application/json");
  const response = await fetch(path, { ...options, headers });
  if (!response.ok) {
    let detail = `Request failed (${response.status})`;
    try {
      const body = await response.json();
      if (body.detail) detail = typeof body.detail === "string" ? body.detail : JSON.stringify(body.detail);
    } catch {}
    throw new Error(detail);
  }
  return response.json();
}

function addCell(row, value) {
  const cell = document.createElement("td");
  cell.textContent = value ?? "";
  row.append(cell);
}

function renderSources(sources) {
  const body = byId("sources-body");
  body.replaceChildren();
  if (!sources.length) {
    const row = document.createElement("tr");
    const cell = document.createElement("td");
    cell.colSpan = 5;
    cell.textContent = "No sources yet.";
    row.append(cell);
    body.append(row);
    return;
  }
  for (const source of sources) {
    const row = document.createElement("tr");
    addCell(row, source.name);
    addCell(row, source.platform);
    addCell(row, source.url);
    addCell(row, formatDate(source.last_scanned_at));
    addCell(row, source.last_error ? `${source.last_status}: ${source.last_error}` : source.last_status || "Not scanned");
    body.append(row);
  }
}

function renderMedia(media) {
  const body = byId("media-body");
  body.replaceChildren();
  byId("media-count").textContent = media.length ? `${media.length} unique files kept.` : "No media downloaded yet.";
  for (const item of media) {
    const row = document.createElement("tr");
    addCell(row, item.media_type);
    addCell(row, item.source_name || item.platform);
    addCell(row, item.file_path);
    addCell(row, item.sha256.slice(0, 16));
    addCell(row, formatDate(item.created_at));
    body.append(row);
  }
}

function renderActivity(activity) {
  const body = byId("activity-body");
  body.replaceChildren();
  for (const item of activity) {
    const row = document.createElement("tr");
    addCell(row, item.level);
    addCell(row, item.message);
    addCell(row, formatDate(item.created_at));
    body.append(row);
  }
}

async function loadSources() {
  renderSources(await api("/api/sources"));
}

async function loadMedia() {
  renderMedia(await api("/api/media"));
}

async function loadActivity() {
  renderActivity(await api("/api/activity"));
}

async function loadSettings() {
  currentSettings = await api("/api/settings");
  byId("setting-downloads").checked = currentSettings.downloads_enabled;
  byId("setting-interval").value = currentSettings.scan_interval_hours;
  byId("setting-timeout").value = currentSettings.request_timeout_seconds;
  byId("setting-delay").value = currentSettings.delay_between_requests_seconds;
  byId("setting-size").value = currentSettings.max_file_size_mb;
  byId("setting-proxy").value = currentSettings.proxy_configured ? "********" : "";
}

async function loadAll() {
  try {
    await Promise.all([loadSources(), loadMedia(), loadActivity(), loadSettings()]);
    showMessage("Dashboard updated.");
  } catch (error) {
    showMessage(error.message, true);
  }
}

byId("source-form").addEventListener("submit", async (event) => {
  event.preventDefault();
  try {
    await api("/api/sources", {
      method: "POST",
      body: JSON.stringify({
        name: byId("source-name").value,
        platform: byId("source-platform").value,
        url: byId("source-url").value,
      }),
    });
    byId("source-form").reset();
    showMessage("Source added and scan queued.");
    await Promise.all([loadSources(), loadActivity()]);
  } catch (error) {
    showMessage(error.message, true);
  }
});

byId("settings-form").addEventListener("submit", async (event) => {
  event.preventDefault();
  const proxy = byId("setting-proxy").value.trim();
  const payload = {
    downloads_enabled: byId("setting-downloads").checked,
    scan_interval_hours: Number(byId("setting-interval").value),
    request_timeout_seconds: Number(byId("setting-timeout").value),
    delay_between_requests_seconds: Number(byId("setting-delay").value),
    max_file_size_mb: Number(byId("setting-size").value),
  };
  if (!(currentSettings?.proxy_configured && proxy === "********")) payload.proxy_url = proxy;
  try {
    currentSettings = await api("/api/settings", { method: "PATCH", body: JSON.stringify(payload) });
    showMessage("Settings saved.");
    await loadSettings();
  } catch (error) {
    showMessage(error.message, true);
  }
});

byId("scan-now").addEventListener("click", async () => {
  try {
    await api("/api/scan", { method: "POST" });
    showMessage("Scan queued.");
  } catch (error) {
    showMessage(error.message, true);
  }
});

byId("refresh").addEventListener("click", loadAll);

byId("token-form").addEventListener("submit", async (event) => {
  event.preventDefault();
  apiToken = byId("api-token").value.trim();
  localStorage.setItem("influencerHubToken", apiToken);
  await loadAll();
});

fetch("/api/health")
  .then((response) => {
    byId("health").textContent = response.ok ? "Online" : "Unavailable";
    byId("health").classList.toggle("online", response.ok);
  })
  .catch(() => {
    byId("health").textContent = "Unavailable";
  });

loadAll();
