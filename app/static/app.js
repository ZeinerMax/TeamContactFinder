"use strict";

// ---------- helpers ----------
const $ = (id) => document.getElementById(id);

function el(tag, props = {}, ...children) {
  const node = document.createElement(tag);
  for (const [k, v] of Object.entries(props)) {
    if (k === "class") node.className = v;
    else if (k.startsWith("on")) node.addEventListener(k.slice(2), v);
    else node.setAttribute(k, v);
  }
  for (const c of children.flat()) {
    if (c == null || c === false) continue;
    node.append(c instanceof Node ? c : document.createTextNode(String(c)));
  }
  return node;
}

async function api(path, opts = {}) {
  const res = await fetch(path, {
    headers: { "Content-Type": "application/json" },
    ...opts,
    body: opts.body ? JSON.stringify(opts.body) : undefined,
  });
  if (res.status === 401) { location.href = "/login"; throw new Error("Please log in."); }
  let data = null;
  try { data = await res.json(); } catch { /* empty body */ }
  if (!res.ok) throw new Error((data && data.detail) || `Request failed (${res.status})`);
  return data;
}

function showError(id, msg) {
  const node = $(id);
  node.textContent = msg || "";
  node.classList.toggle("hidden", !msg);
}

function showView(name) {
  for (const v of ["viewStart", "viewSetup", "viewResults"]) $(v).classList.toggle("hidden", v !== name);
}

function modelLabel(id) {
  const m = state.config.models.find((x) => x.id === id);
  return m ? m.label : id || "unknown model";
}

function dateOf(iso) { return (iso || "").slice(0, 10); }

// ---------- state ----------
const state = {
  config: { has_api_key: false, model: "", models: [] },
  history: [],
  activeId: null,       // selected history entry
  sentence: "",
  model: "",
  eventSource: null,
  results: null,
  tab: "contacts",
};

// ---------- config / settings dialog ----------
async function loadConfig() {
  state.config = await api("/api/config");
  const fill = (select, value) => {
    select.replaceChildren(...state.config.models.map((m) =>
      el("option", { value: m.id }, `${m.label} (${m.cost_note})`)));
    select.value = value;
  };
  fill($("defaultModel"), state.config.model);
  fill($("modelPick"), state.model || state.config.model);
  $("keyNote").classList.toggle("hidden", state.config.has_api_key);
  $("logout").classList.toggle("hidden", !state.config.auth_enabled);
  $("searchBtn").disabled = !state.config.has_api_key;
  $("sentence").disabled = !state.config.has_api_key;
}

function openSettings(e) {
  if (e) e.preventDefault();
  $("apiKey").value = "";
  $("keyStatus").textContent = state.config.has_api_key
    ? "A key is saved. Leave empty to keep it."
    : "No key saved yet. Get one at console.anthropic.com.";
  $("defaultModel").value = state.config.model;
  $("settingsDialog").showModal();
}

$("settingsForm").addEventListener("submit", async (e) => {
  if (e.submitter && e.submitter.value !== "save") return;
  e.preventDefault();
  const body = { model: $("defaultModel").value };
  const key = $("apiKey").value.trim();
  if (key) body.api_key = key;
  try {
    await api("/api/config", { method: "POST", body });
    $("settingsDialog").close();
    await loadConfig();
  } catch (err) {
    $("keyStatus").textContent = err.message;
  }
});

// ---------- history sidebar ----------
async function loadHistory() {
  state.history = await api("/api/history");
  renderHistory();
}

function renderHistory() {
  const box = $("history");
  if (!state.history.length) {
    box.replaceChildren(el("div", { class: "empty-hist" }, "No searches yet."));
    return;
  }
  box.replaceChildren(...state.history.map((h) => {
    const sub = h.status === "running" ? "running…"
      : h.status === "failed" ? `failed · ${dateOf(h.created)}`
      : h.status === "interrupted" ? `interrupted · ${h.team_count} teams · ${dateOf(h.created)}`
      : `${h.team_count} teams · ${dateOf(h.created)}`;
    return el("button", {
      class: "hist" + (h.id === state.activeId ? " active" : ""),
      title: h.sentence || h.output_file,
      onclick: () => openEntry(h.id),
    }, el("span", { class: `dot ${h.status}` }), h.title, el("small", {}, sub));
  }));
}

function openEntry(id) {
  const h = state.history.find((x) => x.id === id);
  if (!h) return;
  state.activeId = id;
  history.replaceState(null, "", `#s=${encodeURIComponent(id)}`);
  renderHistory();
  if (h.status === "running") {
    state.sentence = h.sentence;
    state.model = h.model;
    fillSetup(h.settings, h.model);
    showView("viewSetup");
    setRunning(true);
    followRun(id, true);
  } else {
    openResults(h);
  }
}

// ---------- start view ----------
function newSearch() {
  closeStream();
  state.activeId = null;
  history.replaceState(null, "", location.pathname);
  renderHistory();
  showError("startError", "");
  showView("viewStart");
  $("sentence").focus();
}

$("newSearch").addEventListener("click", newSearch);
$("openSettings").addEventListener("click", openSettings);
$("logout").addEventListener("click", async () => {
  try { await fetch("/api/logout", { method: "POST" }); } finally { location.href = "/login"; }
});
$("keyNoteLink").addEventListener("click", openSettings);
document.querySelectorAll(".chip").forEach((chip) =>
  chip.addEventListener("click", () => { $("sentence").value = chip.textContent; $("sentence").focus(); }));

$("searchForm").addEventListener("submit", async (e) => {
  e.preventDefault();
  const sentence = $("sentence").value.trim();
  if (!sentence) return;
  showError("startError", "");
  $("searchBtn").disabled = true;
  $("searchBtn").textContent = "Thinking…";
  try {
    await interpret(sentence, state.config.model);
  } catch (err) {
    showError("startError", err.message);
  } finally {
    $("searchBtn").disabled = !state.config.has_api_key;
    $("searchBtn").textContent = "Search";
  }
});

async function interpret(sentence, model) {
  const data = await api("/api/interpret", { method: "POST", body: { sentence, model } });
  state.sentence = sentence;
  state.model = data.model;
  fillSetup(data.settings, data.model);
  $("progress").classList.add("hidden");
  setRunning(false);
  showError("setupError", "");
  showView("viewSetup");
}

// ---------- settings card ----------
function fillSetup(s, model) {
  $("setupSentence").textContent = `“${state.sentence}”`;
  $("modelPick").value = model;
  if (!s) return;
  $("fPhrase").value = s.phrase || "";
  $("fCountry").value = s.country || "";
  $("fRegions").value = (s.regions || []).join(", ");
  $("fLanguage").value = s.language || "";
  $("fMax").value = s.max_teams || 30;
  $("fOutput").value = s.output_name || "";
  $("fTitle").value = s.title || "";
}

function readSetup() {
  return {
    title: $("fTitle").value.trim() || $("fPhrase").value.trim(),
    phrase: $("fPhrase").value.trim(),
    country: $("fCountry").value.trim(),
    regions: $("fRegions").value.split(",").map((r) => r.trim()).filter(Boolean),
    language: $("fLanguage").value || null,
    max_teams: parseInt($("fMax").value, 10) || 30,
    output_name: $("fOutput").value.trim() || "search",
  };
}

function setRunning(running) {
  for (const id of ["previewBtn", "runBtn", "modelPick", "fPhrase", "fCountry", "fRegions", "fLanguage", "fMax", "fOutput", "fTitle"]) {
    $(id).disabled = running;
  }
}

$("modelPick").addEventListener("change", async () => {
  const model = $("modelPick").value;
  showError("setupError", "");
  $("modelPick").disabled = true;
  try {
    await interpret(state.sentence, model);
  } catch (err) {
    showError("setupError", err.message);
    $("modelPick").value = state.model;
  } finally {
    $("modelPick").disabled = false;
  }
});

async function startRun(dryRun) {
  const settings = readSetup();
  if (!settings.phrase || !settings.country) {
    showError("setupError", "Search phrase and country are required.");
    return;
  }
  showError("setupError", "");
  setRunning(true); // disable the buttons before the request, so a double-click can't start twice
  try {
    const data = await api("/api/searches", {
      method: "POST",
      body: { sentence: state.sentence, model: state.model, settings, dry_run: dryRun },
    });
    if (data.entry) {
      state.activeId = data.entry.id;
      history.replaceState(null, "", `#s=${encodeURIComponent(data.entry.id)}`);
      await loadHistory();
    }
    followRun(data.run_id, !dryRun, settings.max_teams);
  } catch (err) {
    setRunning(false);
    showError("setupError", err.message);
  }
}

$("previewBtn").addEventListener("click", () => startRun(true));
$("runBtn").addEventListener("click", () => startRun(false));

// ---------- live progress ----------
function closeStream() {
  if (state.eventSource) { state.eventSource.close(); state.eventSource = null; }
}

function followRun(runId, isRealRun, maxTeams) {
  closeStream();
  const log = $("log");
  log.replaceChildren();
  $("progress").classList.remove("hidden");
  $("progressTitle").textContent = isRealRun ? "Running" : "Previewing candidates";
  $("progressText").textContent = isRealRun ? "Searching and filtering… (this takes a few minutes)" : "Searching…";
  const bar = $("progressBar");
  bar.style.width = "0";
  bar.parentElement.classList.add("indeterminate");
  let candidates = 0;

  const add = (cls, text) => {
    log.append(el("div", { class: cls }, text));
    log.scrollTop = log.scrollHeight;
  };

  const es = new EventSource(`/api/runs/${encodeURIComponent(runId)}/events`);
  state.eventSource = es;
  es.onmessage = async (msg) => {
    const ev = JSON.parse(msg.data);
    if (ev.type === "added") {
      const [done, total] = ev.progress;
      bar.parentElement.classList.remove("indeterminate");
      bar.style.width = `${Math.min(100, (done / total) * 100)}%`;
      $("progressText").textContent = `${done} of ${total} teams`;
      add("ok", `✓ ${ev.domain}  (${ev.confidence})`);
    } else if (ev.type === "skipped") {
      add("skip", `✗ ${ev.url}  ${ev.reason}`);
    } else if (ev.type === "candidate") {
      candidates += 1;
      add("cand", `• ${ev.domain}  ${ev.url}`);
      $("progressText").textContent = `${candidates} candidate sites`;
    } else if (ev.type === "log") {
      if (/error|failed|traceback/i.test(ev.text)) add("skip", ev.text);
    } else if (ev.type === "finished") {
      closeStream();
      bar.parentElement.classList.remove("indeterminate");
      bar.style.width = "100%";
      setRunning(false);
      if (!isRealRun) {
        $("progressTitle").textContent = "Preview done";
        $("progressText").textContent = ev.exit_code === 0
          ? `${candidates} candidate sites found. Adjust the settings or run the search.`
          : "The preview stopped with an error.";
        return;
      }
      await loadHistory();
      const h = state.history.find((x) => x.id === runId);
      if (ev.exit_code === 0 && h) {
        openResults(h);
      } else {
        $("progressTitle").textContent = "Search failed";
        $("progressText").textContent = (h && h.error) || "The finder stopped with an error.";
      }
    }
  };
  es.onerror = () => {
    // The server closes the stream after "finished"; anything else is a lost connection.
    if (state.eventSource === es) {
      closeStream();
      $("progressText").textContent = "Lost connection to the app. Reopen the search from the sidebar.";
      setRunning(false);
    }
  };
}

// ---------- results ----------
async function openResults(h) {
  closeStream();
  state.activeId = h.id;
  renderHistory();
  showView("viewResults");
  $("resultsTitle").textContent = `${h.title} · ${h.team_count} teams`;
  $("resultsMeta").textContent = [
    h.output_file,
    dateOf(h.created),
    h.model ? `set up by ${modelLabel(h.model)}` : null,
    h.status === "interrupted" ? "interrupted, partial results" : null,
  ].filter(Boolean).join(" · ");
  $("downloadBtn").href = `/api/searches/${encodeURIComponent(h.id)}/download`;
  showError("resultsError", "");
  $("table").replaceChildren();
  $("tableFilter").value = "";
  state.sort = null;
  try {
    state.results = await api(`/api/searches/${encodeURIComponent(h.id)}/results`);
  } catch (err) {
    state.results = null;
    showError("resultsError", err.message);
    return;
  }
  const counts = {
    contacts: state.results.contacts.rows.length,
    skipped: state.results.skipped.rows.length,
    run_log: state.results.run_log.rows.length,
  };
  document.querySelectorAll("#tabs button").forEach((b) => {
    const names = { contacts: "Contacts", skipped: "Skipped", run_log: "Run log" };
    b.textContent = `${names[b.dataset.tab]} (${counts[b.dataset.tab]})`;
  });
  selectTab("contacts");
}

document.querySelectorAll("#tabs button").forEach((b) =>
  b.addEventListener("click", () => selectTab(b.dataset.tab)));

function selectTab(tab, keepView) {
  if (!keepView) { state.sort = null; $("tableFilter").value = ""; }
  state.tab = tab;
  document.querySelectorAll("#tabs button").forEach((b) => b.classList.toggle("on", b.dataset.tab === tab));
  if (!state.results) return;
  if (tab === "contacts") renderContacts(state.results.contacts);
  else renderPlain(state.results[tab]);
}

function sponsorCell(list) {
  const shown = list.slice(0, 3).map((s) => el("span", { class: "sp" }, s));
  const rest = list.length - shown.length;
  return el("td", {}, shown, rest > 0 ? el("span", { class: "more" }, `+${rest}`) : null);
}

// Each column: name, key(row) used for sorting (number or string), cell(row) builds the <td>, numeric = sorts biggest first.
const CONTACT_COLS = [
  ["Team", (r) => r["Team Name"]],
  ["Region", (r) => r["City/Region"]],
  ["Manager / role", (r) => [r["Manager/Owner Name"], r["Role/Title"]].filter(Boolean).join(", ")],
  ["Email", (r) => r["Personal Work Email"] || r["Generic Team Email"] || r["Best Lead (if no email)"]],
].map(([name, get]) => ({ name, key: (r) => get(r) || "", cell: (r) => el("td", {}, get(r) || "—") }));
CONTACT_COLS.push({
  name: "Sponsors", numeric: true,
  key: (r) => (r.sponsor_list || []).length,
  cell: (r) => sponsorCell(r.sponsor_list || []),
});

function plainCols(headers) {
  return headers.map((h) => ({ name: h, key: (r) => r[h] || "", cell: (r) => el("td", {}, linkify(r[h] || "")) }));
}

function linkify(value) {
  return /^https?:\/\/\S+$/i.test(value)
    ? el("a", { href: value, target: "_blank", rel: "noopener noreferrer" }, value)
    : value;
}

function visibleRows(sheet, cols) {
  const q = $("tableFilter").value.trim().toLowerCase();
  const rows = q
    ? sheet.rows.filter((r) => (sheet.headers.map((h) => r[h] || "").join(" ") + " " + (r.sponsor_list || []).join(" ")).toLowerCase().includes(q))
    : sheet.rows.slice();
  const col = state.sort && cols.find((c) => c.name === state.sort.col);
  if (col) {
    const empty = (v) => v === "" || v == null;
    rows.sort((a, b) => {
      const x = col.key(a), y = col.key(b);
      if (empty(x) !== empty(y)) return empty(x) ? 1 : -1;  // blanks always last
      const c = typeof x === "number" && typeof y === "number"
        ? x - y
        : String(x).localeCompare(String(y), undefined, { numeric: true, sensitivity: "base" });
      return c * state.sort.dir;
    });
  }
  return { rows, filtered: !!q };
}

function headerCell(col) {
  const on = state.sort && state.sort.col === col.name;
  const arrow = on ? (state.sort.dir === 1 ? " ▲" : " ▼") : "";
  const th = el("th", { class: "sortable" + (on ? " sorted" : ""), title: "Click to sort" }, col.name + arrow);
  th.addEventListener("click", () => {
    const firstDir = col.numeric ? -1 : 1;  // numbers: biggest on top first
    state.sort = on ? { col: col.name, dir: -state.sort.dir } : { col: col.name, dir: firstDir };
    rerenderTable();
  });
  return th;
}

function rerenderTable() {
  if (state.results) selectTab(state.tab, true);
}

function drawTable(sheet, cols, emptyText, onRow) {
  const table = $("table");
  const { rows, filtered } = visibleRows(sheet, cols);
  $("filterCount").textContent = filtered ? `${rows.length} of ${sheet.rows.length} rows` : "";
  const head = el("thead", {}, el("tr", {}, cols.map(headerCell)));
  if (!rows.length) {
    table.replaceChildren(head, el("tbody", {}, el("tr", {}, el("td", { class: "empty", colspan: cols.length },
      filtered ? "No rows match the filter." : emptyText))));
    return;
  }
  const body = rows.map((r) => {
    const tr = el("tr", onRow ? { class: "row" } : {}, cols.map((c) => c.cell(r)));
    if (onRow) tr.addEventListener("click", () => onRow(tr, r));
    return tr;
  });
  table.replaceChildren(head, el("tbody", {}, body));
}

function renderContacts(sheet) {
  drawTable(sheet, CONTACT_COLS, "No contacts in this file.", (tr, r) => toggleDetail(tr, r, sheet.headers));
}

function toggleDetail(tr, row, headers) {
  const next = tr.nextElementSibling;
  if (next && next.classList.contains("detail")) {
    next.remove();
    tr.classList.remove("open");
    return;
  }
  tr.classList.add("open");
  const items = headers.flatMap((h) => [el("dt", {}, h), el("dd", {}, linkify(row[h] || "—"))]);
  tr.after(el("tr", { class: "detail" }, el("td", { colspan: CONTACT_COLS.length }, el("dl", {}, items))));
}

function renderPlain(sheet) {
  drawTable(sheet, plainCols(sheet.headers), "Nothing here.", null);
}

$("tableFilter").addEventListener("input", rerenderTable);

// ---------- boot ----------
(async function boot() {
  try {
    await loadConfig();
    await loadHistory();
  } catch (err) {
    showError("startError", `Could not load the app: ${err.message}`);
  }
  const m = location.hash.match(/^#s=(.+)$/);
  if (m) openEntry(decodeURIComponent(m[1]));
  else if (!state.config.has_api_key) openSettings();
})();
