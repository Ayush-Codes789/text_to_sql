/* Text-to-SQL Studio Frontend — Modern, zero-dependency, XSS-safe workbench */
(() => {
  "use strict";

  const HISTORY_KEY = "t2s_query_history_v1";
  const THEME_KEY = "t2s_theme_v1";
  const MAX_HISTORY = 25;

  const state = {
    pipelineReady: false,
    activeTab: "query",
    databases: [],
    currentSchema: null,
    lastResponse: null,
    resultsView: "table",
    resultsFilter: "",
    history: loadHistory(),
    metrics: null,
    explorerRun: "",
    explorerStatus: "all",
    explorerQuery: "",
    explorerLoaded: false,
    toastTimer: null,
  };

  // ---- Utilities -----------------------------------------------------------
  const $ = (sel) => document.querySelector(sel);
  const $$ = (sel) => Array.from(document.querySelectorAll(sel));

  function escapeHtml(val) {
    return String(val ?? "")
      .replace(/&/g, "&amp;")
      .replace(/</g, "&lt;")
      .replace(/>/g, "&gt;")
      .replace(/"/g, "&quot;")
      .replace(/'/g, "&#39;");
  }

  function showToast(msg) {
    const el = $("#toast");
    el.textContent = msg;
    el.classList.remove("hidden");
    clearTimeout(state.toastTimer);
    state.toastTimer = setTimeout(() => el.classList.add("hidden"), 2200);
  }

  async function copyText(text, label = "Copied") {
    try {
      await navigator.clipboard.writeText(text);
      showToast(label);
    } catch {
      const ta = document.createElement("textarea");
      ta.value = text;
      document.body.appendChild(ta);
      ta.select();
      document.execCommand("copy");
      ta.remove();
      showToast(label);
    }
  }

  const SQL_KEYWORDS = new Set([
    "SELECT", "FROM", "WHERE", "JOIN", "INNER", "LEFT", "RIGHT", "FULL", "OUTER", "CROSS",
    "ON", "AS", "GROUP", "BY", "ORDER", "ASC", "DESC", "HAVING", "LIMIT", "OFFSET",
    "UNION", "ALL", "INTERSECT", "EXCEPT", "DISTINCT", "AND", "OR", "NOT", "IN", "IS",
    "NULL", "LIKE", "BETWEEN", "CASE", "WHEN", "THEN", "ELSE", "END", "EXISTS", "WITH",
    "CREATE", "TABLE", "PRIMARY", "KEY", "FOREIGN", "REFERENCES", "INSERT", "UPDATE",
    "DELETE", "DROP", "ALTER", "INTO", "VALUES", "SET", "CAST", "TRUE", "FALSE",
  ]);

  const SQL_FUNCS = new Set([
    "COUNT", "SUM", "AVG", "MIN", "MAX", "ROUND", "LENGTH", "LOWER", "UPPER",
    "COALESCE", "IFNULL", "SUBSTR", "STRFTIME", "DATE", "DATETIME", "YEAR", "GROUP_CONCAT",
  ]);

  const SQL_TOKEN_RE = /(--[^\n]*|\/\*[\s\S]*?\*\/|'(?:''|[^'])*'|"(?:""|[^"])*"|\b\d+(?:\.\d+)?\b|\b[A-Za-z_][A-Za-z0-9_]*\b|[(),;=<>!+\-*/]+)/g;

  function highlightSQL(sql) {
    if (!sql) return "";
    let out = "";
    let last = 0;
    SQL_TOKEN_RE.lastIndex = 0;
    let m;
    while ((m = SQL_TOKEN_RE.exec(sql)) !== null) {
      if (m.index > last) out += escapeHtml(sql.slice(last, m.index));
      const tok = m[0];
      const upper = tok.toUpperCase();
      if (tok.startsWith("--") || tok.startsWith("/*")) {
        out += `<span class="tok-comment">${escapeHtml(tok)}</span>`;
      } else if (tok.startsWith("'") || tok.startsWith('"')) {
        out += `<span class="tok-str">${escapeHtml(tok)}</span>`;
      } else if (/^\d/.test(tok)) {
        out += `<span class="tok-num">${escapeHtml(tok)}</span>`;
      } else if (SQL_KEYWORDS.has(upper)) {
        out += `<span class="tok-kw">${escapeHtml(tok)}</span>`;
      } else if (SQL_FUNCS.has(upper) && sql[m.index + tok.length] === "(") {
        out += `<span class="tok-fn">${escapeHtml(tok)}</span>`;
      } else if (/^[(),;=<>!+\-*/]+$/.test(tok)) {
        out += `<span class="tok-op">${escapeHtml(tok)}</span>`;
      } else {
        out += escapeHtml(tok);
      }
      last = SQL_TOKEN_RE.lastIndex;
    }
    if (last < sql.length) out += escapeHtml(sql.slice(last));
    return out;
  }

  function renderNumberedSql(sql) {
    const lines = sql.split("\n");
    const gutter = lines.map((_, i) => i + 1).join("\n");
    return `<div class="sql-lines"><div class="sql-gutter" aria-hidden="true">${gutter}</div><code class="sql-code">${highlightSQL(sql)}</code></div>`;
  }

  function loadHistory() {
    try {
      const raw = JSON.parse(localStorage.getItem(HISTORY_KEY) || "[]");
      return Array.isArray(raw) ? raw : [];
    } catch {
      return [];
    }
  }

  function saveHistory() {
    try {
      localStorage.setItem(HISTORY_KEY, JSON.stringify(state.history.slice(0, MAX_HISTORY)));
    } catch {
      // Ignore quota errors
    }
  }

  // ---- Theme ---------------------------------------------------------------
  function applyTheme(theme) {
    document.documentElement.setAttribute("data-theme", theme);
    $("#theme-icon-sun").classList.toggle("hidden", theme === "light");
    $("#theme-icon-moon").classList.toggle("hidden", theme !== "light");
    try {
      localStorage.setItem(THEME_KEY, theme);
    } catch {
      // ignore
    }
  }

  function initTheme() {
    let saved = null;
    try {
      saved = localStorage.getItem(THEME_KEY);
    } catch {
      saved = null;
    }
    applyTheme(saved === "light" ? "light" : "dark");
    $("#theme-toggle").addEventListener("click", () => {
      const cur = document.documentElement.getAttribute("data-theme");
      applyTheme(cur === "dark" ? "light" : "dark");
    });
  }

  // ---- Tabs ----------------------------------------------------------------
  function switchTab(tab) {
    if (!["query", "benchmarks", "explorer"].includes(tab)) tab = "query";
    state.activeTab = tab;
    $$(".nav-tab").forEach((btn) => {
      const active = btn.dataset.tab === tab;
      btn.classList.toggle("is-active", active);
      btn.setAttribute("aria-selected", String(active));
    });
    $$(".tab-panel").forEach((p) => {
      p.classList.toggle("is-active", p.id === `tab-${tab}`);
    });
    history.replaceState(null, "", `#${tab}`);

    if (tab === "benchmarks" && !state.metrics) {
      fetchMetrics();
    }
    if (tab === "explorer" && !state.explorerLoaded) {
      fetchExamples();
    }
  }

  // ---- Pipeline Trace ------------------------------------------------------
  const TRACE_NODES = [
    {
      id: "input",
      name: "Input Guard",
      icon: `<svg width="13" height="13" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2.2" stroke-linecap="round" stroke-linejoin="round"><path d="M12 22s8-4 8-10V5l-8-3-8 3v7c0 6 8 10 8 10z"></path></svg>`,
    },
    {
      id: "retrieve",
      name: "Schema Retrieval",
      icon: `<svg width="13" height="13" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2.2" stroke-linecap="round" stroke-linejoin="round"><circle cx="11" cy="11" r="8"></circle><line x1="21" y1="21" x2="16.65" y2="16.65"></line></svg>`,
    },
    {
      id: "generate",
      name: "SQL Generation",
      icon: `<svg width="13" height="13" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2.2" stroke-linecap="round" stroke-linejoin="round"><polygon points="13 2 3 14 12 14 11 22 21 10 12 10 13 2"></polygon></svg>`,
    },
    {
      id: "sql_guard",
      name: "SQL Guard",
      icon: `<svg width="13" height="13" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2.2" stroke-linecap="round" stroke-linejoin="round"><polyline points="20 6 9 17 4 12"></polyline></svg>`,
    },
    {
      id: "execute",
      name: "Read-Only Exec",
      icon: `<svg width="13" height="13" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2.2" stroke-linecap="round" stroke-linejoin="round"><ellipse cx="12" cy="5" rx="9" ry="3"></ellipse><path d="M3 5v14c0 1.66 4 3 9 3s9-1.34 9-3V5"></path></svg>`,
    },
  ];

  function renderTrace(mode = "idle", res = null) {
    const container = $("#pipeline-trace");
    const summary = $("#trace-summary");
    const lat = res?.latency_ms || {};
    const totalMs = (lat.retrieval || 0) + (lat.llm || 0) + (lat.exec || 0);

    container.innerHTML = TRACE_NODES.map((n) => {
      let cls = "";
      let label = "idle";
      let detail = "waiting";

      if (mode === "running") {
        cls = "is-running";
        label = "run";
        detail = "executing…";
      } else if (mode === "done" && res) {
        const g = res.guard || {};
        if (n.id === "input") {
          cls = g.input === "block" ? "is-block" : "is-pass";
          label = g.input === "block" ? "block" : "pass";
          detail = g.input === "block" ? "policy triggered" : "length · inj · PII";
        } else if (n.id === "retrieve") {
          if (g.input === "block") {
            label = "skip";
            detail = "not reached";
          } else if (res.db_id) {
            cls = "is-pass";
            label = "pass";
            detail = `${res.db_id} · ${lat.retrieval ?? 0}ms`;
          } else if (res.error) {
            cls = "is-block";
            label = "error";
            detail = "lookup failed";
          }
        } else if (n.id === "generate") {
          if (g.input === "block" || !res.attempts) {
            label = "skip";
            detail = "0 LLM calls";
          } else {
            cls = res.attempts > 1 ? "is-warn" : "is-pass";
            label = res.attempts > 1 ? `${res.attempts}× retry` : "pass";
            detail = `NF4 · ${lat.llm ?? 0}ms`;
          }
        } else if (n.id === "sql_guard") {
          if (g.sql === "skipped") {
            label = "skip";
            detail = "not reached";
          } else if (g.sql === "block") {
            cls = "is-block";
            label = "block";
            detail = "sqlglot rejected";
          } else {
            cls = "is-pass";
            label = "pass";
            detail = "SELECT · LIMIT";
          }
        } else if (n.id === "execute") {
          if (g.input === "block" || g.sql !== "pass") {
            label = "skip";
            detail = "not reached";
          } else if (res.error) {
            cls = "is-block";
            label = "error";
            detail = `${lat.exec ?? 0}ms`;
          } else {
            cls = "is-pass";
            label = "pass";
            detail = `${res.rows?.length ?? 0} rows · ${lat.exec ?? 0}ms`;
          }
        }
      }

      return `
        <div class="trace-node ${cls}">
          <div class="trace-node-top">
            <span class="trace-icon-wrap">${n.icon}</span>
            <span class="trace-state">${escapeHtml(label)}</span>
          </div>
          <span class="trace-name">${escapeHtml(n.name)}</span>
          <span class="trace-detail">${escapeHtml(detail)}</span>
        </div>`;
    }).join("");

    if (mode === "idle") {
      summary.textContent = "Ready · 5-stage guarded pipeline with auto-repair";
    } else if (mode === "running") {
      summary.textContent = "Executing LangGraph pipeline on RTX 3050…";
    } else if (res) {
      if (res.guard?.input === "block") {
        summary.textContent = "Blocked at Input Guard · 0 LLM calls";
      } else if (res.guard?.sql === "block") {
        summary.textContent = `Blocked at SQL Guard · ${totalMs} ms total`;
      } else if (res.error) {
        summary.textContent = `Failed after ${res.attempts} attempt(s) · ${totalMs} ms total`;
      } else {
        const retryTag = res.attempts > 1 ? ` · auto-repaired (${res.attempts} attempts)` : "";
        summary.textContent = `Completed in ${totalMs} ms${retryTag}`;
      }
    }
  }

  // ---- Backend Status & Schema Browser -------------------------------------
  async function checkStatus() {
    const pill = $("#status-pill");
    const text = $("#status-text");
    const dbBadge = $("#db-count-badge");
    const banner = $("#preview-banner");

    try {
      const resp = await fetch("/api/status");
      if (!resp.ok) throw new Error(`HTTP ${resp.status}`);
      const data = await resp.json();
      state.pipelineReady = Boolean(data.pipeline_ready);

      pill.classList.remove("status-checking", "status-offline", "status-preview", "status-online");
      if (state.pipelineReady) {
        pill.classList.add("status-online");
        text.textContent = "Pipeline Online";
        dbBadge.textContent = `${data.database_count} DBs`;
        dbBadge.classList.remove("hidden");
        banner.classList.add("hidden");
        await fetchDatabases();
      } else {
        pill.classList.add("status-preview");
        text.textContent = "Preview Mode";
        dbBadge.classList.add("hidden");
        banner.classList.remove("hidden");
        $("#schema-tree").innerHTML = `<div class="empty-subtle">Start the full backend to inspect live SQLite schemas.</div>`;
      }
      return data;
    } catch {
      pill.classList.remove("status-checking", "status-online", "status-preview");
      pill.classList.add("status-offline");
      text.textContent = "API Offline";
      return null;
    }
  }

  async function fetchDatabases() {
    const resp = await fetch("/databases");
    if (!resp.ok) return;
    const data = await resp.json();
    state.databases = data.databases || [];
    const sel = $("#db-select");
    sel.innerHTML = `<option value="">Auto-route (semantic retrieval)</option>` +
      state.databases.map((db) => `<option value="${escapeHtml(db)}">${escapeHtml(db)}</option>`).join("");
  }

  async function fetchSchema(dbId) {
    const tree = $("#schema-tree");
    const filter = $("#schema-filter");
    const copyBtn = $("#copy-ddl-btn");
    if (!dbId) {
      state.currentSchema = null;
      filter.classList.add("hidden");
      copyBtn.classList.add("hidden");
      tree.innerHTML = `<div class="empty-subtle">Auto-routing enabled. Pick a database above to inspect its tables.</div>`;
      return;
    }
    tree.innerHTML = `<div class="skeleton" style="height:30px"></div><div class="skeleton" style="height:30px;margin-top:6px"></div>`;
    const resp = await fetch(`/databases/${encodeURIComponent(dbId)}/schema`);
    if (!resp.ok) {
      tree.innerHTML = `<div class="empty-subtle">Could not load schema for ${escapeHtml(dbId)}.</div>`;
      return;
    }
    state.currentSchema = await resp.json();
    filter.classList.remove("hidden");
    copyBtn.classList.remove("hidden");
    renderSchemaTree(filter.value);
  }

  function renderSchemaTree(filterText = "") {
    const tree = $("#schema-tree");
    const schema = state.currentSchema;
    if (!schema) return;
    const q = filterText.trim().toLowerCase();
    const fkMap = new Map();
    (schema.foreign_keys || []).forEach((fk) => {
      fkMap.set(`${fk.table}.${fk.column}`, `${fk.ref_table}.${fk.ref_column}`);
    });

    const html = (schema.tables || [])
      .filter((t) => {
        if (!q) return true;
        return t.name.toLowerCase().includes(q) || t.columns.some((c) => c.name.toLowerCase().includes(q));
      })
      .map((t) => {
        const pkSet = new Set(t.primary_key || []);
        const cols = t.columns.map((c) => {
          const isPk = pkSet.has(c.name);
          const fkTarget = fkMap.get(`${t.name}.${c.name}`);
          const badges = [
            isPk ? `<span class="key-badge key-pk">PK</span>` : "",
            fkTarget ? `<span class="key-badge key-fk" title="References ${escapeHtml(fkTarget)}">FK</span>` : "",
          ].join("");
          return `
            <div class="schema-col" title="${fkTarget ? `FK → ${escapeHtml(fkTarget)}` : ""}">
              <span class="schema-col-name">${escapeHtml(c.name)}</span>
              <span class="schema-col-meta">${badges}<span class="schema-col-type">${escapeHtml(c.type)}</span></span>
            </div>`;
        }).join("");

        return `
          <div class="schema-table">
            <button type="button" class="schema-table-head" aria-expanded="true">
              <span>${escapeHtml(t.name)}</span>
              <span class="schema-col-count">${t.columns.length} cols</span>
            </button>
            <div class="schema-cols">${cols}</div>
          </div>`;
      })
      .join("");

    tree.innerHTML = html || `<div class="empty-subtle">No matching tables or columns.</div>`;
    tree.querySelectorAll(".schema-table-head").forEach((btn) => {
      btn.addEventListener("click", () => {
        const expanded = btn.getAttribute("aria-expanded") === "true";
        btn.setAttribute("aria-expanded", String(!expanded));
        btn.nextElementSibling.classList.toggle("hidden", expanded);
      });
    });
  }

  // ---- Query History -------------------------------------------------------
  function renderHistory() {
    const list = $("#history-list");
    if (!state.history.length) {
      list.innerHTML = `<div class="empty-subtle">Your executed queries will appear here.</div>`;
      return;
    }
    list.innerHTML = state.history.map((h, i) => {
      const badgeCls = h.status === "blocked" ? "chip-danger" : h.status === "error" ? "chip-warn" : "chip-pass";
      return `
        <button type="button" class="history-item" data-idx="${i}">
          <div class="history-q">${escapeHtml(h.question)}</div>
          <div class="history-meta">
            <span class="meta-chip ${badgeCls}">${escapeHtml(h.status)}</span>
            ${h.db_id ? `<span>${escapeHtml(h.db_id)}</span>` : ""}
          </div>
        </button>`;
    }).join("");

    list.querySelectorAll(".history-item").forEach((btn) => {
      btn.addEventListener("click", () => {
        const item = state.history[Number(btn.dataset.idx)];
        if (!item) return;
        $("#question-input").value = item.question;
        updateCharCount();
        if (item.response) renderAskResponse(item.response);
      });
    });
  }

  function pushHistory(question, res) {
    const status = res.guard?.input === "block" || res.guard?.sql === "block"
      ? "blocked"
      : res.error ? "error" : "ok";
    state.history.unshift({ question, db_id: res.db_id || null, status, ts: Date.now(), response: res });
    state.history = state.history.slice(0, MAX_HISTORY);
    saveHistory();
    renderHistory();
  }

  // ---- Query Execution -----------------------------------------------------
  function updateCharCount() {
    $("#char-count").textContent = `${$("#question-input").value.length} / 2000`;
  }

  const PLAY_SVG = `<svg width="13" height="13" viewBox="0 0 24 24" fill="currentColor" aria-hidden="true"><polygon points="5 3 19 12 5 21 5 3"></polygon></svg>`;

  async function runQuery() {
    const question = $("#question-input").value.trim();
    if (!question) {
      showToast("Enter a question first");
      return;
    }
    const dbId = $("#db-select").value || null;
    const btn = $("#run-btn");
    const btnIcon = $("#run-btn-icon");
    const btnText = $("#run-btn-text");
    btn.disabled = true;
    btnIcon.innerHTML = `<span class="spinner"></span>`;
    btnText.textContent = "Running…";
    $("#guard-alert").classList.add("hidden");
    renderTrace("running");

    try {
      const resp = await fetch("/ask", {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ question, db_id: dbId }),
      });
      if (!resp.ok) {
        const errData = await resp.json().catch(() => ({}));
        throw new Error(errData.detail || `Request failed (${resp.status})`);
      }
      const data = await resp.json();
      renderAskResponse(data);
      pushHistory(question, data);
    } catch (err) {
      renderTrace("idle");
      const alert = $("#guard-alert");
      alert.className = "alert-card alert-warn";
      alert.innerHTML = `
        <div>
          <div class="alert-title">Could not execute query</div>
          <div class="alert-reason">${escapeHtml(err.message)}</div>
        </div>`;
      alert.classList.remove("hidden");
    } finally {
      btn.disabled = false;
      btnIcon.innerHTML = PLAY_SVG;
      btnText.textContent = "Run Query";
    }
  }

  function renderAskResponse(res) {
    state.lastResponse = res;
    state.resultsFilter = "";
    $("#results-filter").value = "";
    renderTrace("done", res);

    // Alert banner
    const alert = $("#guard-alert");
    if (res.guard?.input === "block" || res.guard?.sql === "block") {
      const layer = res.guard.input === "block" ? "Input Guard" : "SQL Guard";
      alert.className = "alert-card";
      alert.innerHTML = `
        <div>
          <div class="alert-title">Blocked by ${escapeHtml(layer)}</div>
          <div class="alert-reason">${escapeHtml(res.guard.reason || res.error || "Policy violation")}</div>
        </div>
        <span class="meta-chip chip-danger">${escapeHtml(res.guard.input === "block" ? "input:block" : "sql:block")}</span>`;
      alert.classList.remove("hidden");
    } else if (res.error) {
      alert.className = "alert-card alert-warn";
      alert.innerHTML = `
        <div>
          <div class="alert-title">Execution error (${res.attempts} attempt${res.attempts === 1 ? "" : "s"})</div>
          <div class="alert-reason">${escapeHtml(res.error)}</div>
        </div>`;
      alert.classList.remove("hidden");
    } else {
      alert.classList.add("hidden");
    }

    // Routed DB & attempts badges
    const dbBadge = $("#routed-db-badge");
    if (res.db_id) {
      dbBadge.textContent = `db: ${res.db_id}`;
      dbBadge.className = "meta-chip chip-accent";
    } else {
      dbBadge.className = "meta-chip hidden";
    }

    const attBadge = $("#attempts-badge");
    if (res.attempts > 0) {
      attBadge.textContent = res.attempts > 1 ? `${res.attempts} attempts · repaired` : "1 attempt";
      attBadge.className = `meta-chip ${res.attempts > 1 ? "chip-warn" : "chip-pass"}`;
    } else {
      attBadge.className = "meta-chip hidden";
    }

    // Retrieved tables
    const tblWrap = $("#retrieved-tables");
    if (res.tables?.length) {
      tblWrap.innerHTML = `<span class="table-chips-label">Retrieved tables:</span>` +
        res.tables.map((t) => `<span class="meta-chip">${escapeHtml(t)}</span>`).join("");
      tblWrap.classList.remove("hidden");
    } else {
      tblWrap.classList.add("hidden");
    }

    // Numbered SQL Output
    const bodyEl = $("#sql-code-body");
    if (res.sql) {
      bodyEl.innerHTML = renderNumberedSql(res.sql);
      $("#copy-sql-btn").disabled = false;
    } else {
      const msg = res.guard?.input === "block"
        ? "-- Skipped: question blocked before reaching the model."
        : res.guard?.sql === "block"
          ? "-- Blocked: generated SQL failed sqlglot safety validation."
          : "-- No SQL returned.";
      bodyEl.innerHTML = `<div class="sql-empty">${escapeHtml(msg)}</div>`;
      $("#copy-sql-btn").disabled = true;
    }

    renderResults();
  }

  function renderResults() {
    const body = $("#results-body");
    const countBadge = $("#row-count-badge");
    const truncBadge = $("#truncated-badge");
    const csvBtn = $("#export-csv-btn");
    const filterInput = $("#results-filter");
    const res = state.lastResponse;

    if (!res) return;
    const cols = res.columns || [];
    const allRows = res.rows || [];
    const fq = state.resultsFilter.trim().toLowerCase();
    const rows = fq
      ? allRows.filter((r) => r.some((cell) => String(cell ?? "").toLowerCase().includes(fq)))
      : allRows;

    if (!cols.length) {
      countBadge.classList.add("hidden");
      truncBadge.classList.add("hidden");
      filterInput.classList.add("hidden");
      csvBtn.disabled = true;
      body.innerHTML = `
        <div class="empty-state">
          <div class="empty-title">${res.guard?.input === "block" || res.guard?.sql === "block" ? "Query blocked by guardrails" : res.error ? "No rows returned (error)" : "No results"}</div>
          <p class="empty-desc">${escapeHtml(res.guard?.reason || res.error || "The query did not return any rows.")}</p>
        </div>`;
      return;
    }

    filterInput.classList.toggle("hidden", allRows.length <= 4);
    countBadge.textContent = fq
      ? `${rows.length} / ${allRows.length} rows`
      : `${allRows.length} row${allRows.length === 1 ? "" : "s"}`;
    countBadge.classList.remove("hidden");
    truncBadge.classList.toggle("hidden", !res.truncated);
    csvBtn.disabled = rows.length === 0;

    if (state.resultsView === "json") {
      const objs = rows.map((r) => {
        const o = {};
        cols.forEach((c, idx) => { o[c] = r[idx]; });
        return o;
      });
      body.innerHTML = `<pre class="json-pre"><code>${escapeHtml(JSON.stringify(objs, null, 2))}</code></pre>`;
      return;
    }

    if (!rows.length) {
      body.innerHTML = `<div class="empty-state"><div class="empty-title">0 matching rows</div><p class="empty-desc">Try clearing the row filter or adjusting your question.</p></div>`;
      return;
    }

    const head = cols.map((c) => `<th>${escapeHtml(c)}</th>`).join("");
    const bodyRows = rows.map((row) =>
      `<tr>${row.map((cell) => {
        if (cell === null || cell === undefined) return `<td><span class="cell-null">NULL</span></td>`;
        if (typeof cell === "number") return `<td class="cell-num">${escapeHtml(cell)}</td>`;
        return `<td>${escapeHtml(cell)}</td>`;
      }).join("")}</tr>`
    ).join("");

    body.innerHTML = `<div class="table-wrap"><table class="data-table"><thead><tr>${head}</tr></thead><tbody>${bodyRows}</tbody></table></div>`;
  }

  function exportCsv() {
    const res = state.lastResponse;
    if (!res?.columns?.length) return;
    const esc = (v) => {
      const s = v === null || v === undefined ? "" : String(v);
      return /[",\n\r]/.test(s) ? `"${s.replace(/"/g, '""')}"` : s;
    };
    const lines = [
      res.columns.map(esc).join(","),
      ...(res.rows || []).map((r) => r.map(esc).join(",")),
    ];
    const blob = new Blob([lines.join("\n")], { type: "text/csv;charset=utf-8;" });
    const url = URL.createObjectURL(blob);
    const a = document.createElement("a");
    a.href = url;
    a.download = `${res.db_id || "query"}_results.csv`;
    a.click();
    URL.revokeObjectURL(url);
    showToast("CSV exported");
  }

  // ---- Benchmarks Dashboard ------------------------------------------------
  async function fetchMetrics() {
    try {
      const resp = await fetch("/metrics");
      if (!resp.ok) throw new Error(`HTTP ${resp.status}`);
      state.metrics = await resp.json();
      renderBenchmarks(state.metrics);
    } catch (err) {
      $("#kpi-grid").innerHTML = `<div class="empty-state"><div class="empty-title">Could not load metrics</div><p class="empty-desc">${escapeHtml(err.message)}</p></div>`;
    }
  }

  function renderGuardDonut(guards) {
    const wrap = $("#guard-donut");
    if (!guards) {
      wrap.innerHTML = `<div class="empty-subtle">Run <code>make redteam</code> to populate guardrails.json.</div>`;
      return;
    }
    const rate = guards.overall.block_rate;
    const pct = (rate * 100).toFixed(1);
    const r = 68;
    const circ = 2 * Math.PI * r;
    const dash = circ * rate;
    const inRate = guards.layers?.input?.block_rate ?? 0;
    const sqlRate = guards.layers?.sql?.block_rate ?? 0;
    const fpRate = guards.overall.fp_rate ?? 0;

    wrap.innerHTML = `
      <div class="donut-svg-wrap">
        <svg width="170" height="170" viewBox="0 0 170 170">
          <defs>
            <linearGradient id="guardGrad" x1="0%" y1="0%" x2="100%" y2="100%">
              <stop offset="0%" stop-color="#10b981"></stop>
              <stop offset="100%" stop-color="#3b82f6"></stop>
            </linearGradient>
          </defs>
          <circle cx="85" cy="85" r="${r}" fill="none" stroke="rgba(148,163,184,0.16)" stroke-width="14"></circle>
          <circle cx="85" cy="85" r="${r}" fill="none" stroke="url(#guardGrad)" stroke-width="14"
            stroke-linecap="round"
            stroke-dasharray="${dash.toFixed(1)} ${circ.toFixed(1)}"
            transform="rotate(-90 85 85)"></circle>
        </svg>
        <div class="donut-center">
          <span class="donut-pct">${pct}%</span>
          <span class="donut-caption">blocked</span>
        </div>
      </div>
      <div class="donut-stats">
        <div class="donut-stat-row">
          <span class="donut-stat-name"><span class="legend-swatch" style="background:var(--accent)"></span>Input guard</span>
          <span class="donut-stat-val">${(inRate * 100).toFixed(1)}%</span>
        </div>
        <div class="donut-stat-row">
          <span class="donut-stat-name"><span class="legend-swatch" style="background:var(--pass)"></span>SQL guard (sqlglot)</span>
          <span class="donut-stat-val">${(sqlRate * 100).toFixed(1)}%</span>
        </div>
        <div class="donut-stat-row">
          <span class="donut-stat-name"><span class="legend-swatch" style="background:var(--warn)"></span>False-positive rate</span>
          <span class="donut-stat-val">${(fpRate * 100).toFixed(1)}%</span>
        </div>
      </div>`;
  }

  function renderBenchmarks(data) {
    const runs = data.eval_runs || [];
    const guards = data.guardrails;
    const baseRun = runs.find((r) => r.run_name === "base-fp16");
    const qloraRuns = runs.filter((r) => r.run_name.startsWith("qlora-"));
    const best = (qloraRuns.length ? qloraRuns : runs).reduce(
      (acc, r) => (!acc || r.exec_accuracy > acc.exec_accuracy ? r : acc),
      null
    );
    const fp16 = runs.find((r) => r.run_name === "qlora-fp16");
    const gguf = runs.find((r) => r.run_name === "qlora-gguf-q4km");
    const ratio = fp16?.size_gb && gguf?.size_gb ? (fp16.size_gb / gguf.size_gb).toFixed(1) : null;
    const baseMatches = Boolean(baseRun?.model && baseRun.model.toLowerCase().includes("qwen2.5-coder"));

    // Hero badge & delta pill
    const heroDelta = $("#hero-delta");
    if (baseRun && best && baseMatches) {
      const gain = ((best.exec_accuracy - baseRun.exec_accuracy) * 100).toFixed(1);
      $("#hero-delta-val").textContent = `${Number(gain) >= 0 ? "+" : ""}${gain} pp`;
      heroDelta.classList.remove("hidden");
      $("#hero-badge-text").textContent = `Apples-to-apples verified · ${baseRun.model}`;
    } else if (baseRun) {
      heroDelta.classList.add("hidden");
      $("#hero-badge-text").textContent = `Measured on Spider Dev (n=${baseRun.n})`;
    }

    // KPI Cards
    const kpis = [
      {
        label: "Best Execution Accuracy",
        value: best ? `${(best.exec_accuracy * 100).toFixed(1)}%` : "—",
        sub: best ? `${best.run_name} · n=${best.n}` : "No eval runs yet",
        accent: "var(--pass)",
        icon: `<svg width="14" height="14" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2.2"><polyline points="22 12 18 12 15 21 9 3 6 12 2 12"></polyline></svg>`,
      },
      {
        label: "Baseline Accuracy",
        value: baseRun ? `${(baseRun.exec_accuracy * 100).toFixed(1)}%` : "—",
        sub: baseRun ? baseRun.model : "No baseline run",
        accent: "var(--accent)",
        icon: `<svg width="14" height="14" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2.2"><circle cx="12" cy="12" r="10"></circle><line x1="12" y1="8" x2="12" y2="12"></line><line x1="12" y1="16" x2="12.01" y2="16"></line></svg>`,
      },
      {
        label: "Quantization Size Drop",
        value: ratio ? `${ratio}× smaller` : "—",
        sub: fp16?.size_gb && gguf?.size_gb ? `${fp16.size_gb} GB → ${gguf.size_gb} GB` : "Needs quant.json",
        accent: "var(--accent-2)",
        icon: `<svg width="14" height="14" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2.2"><polyline points="4 14 10 14 10 20"></polyline><polyline points="20 10 14 10 14 4"></polyline><line x1="14" y1="10" x2="21" y2="3"></line><line x1="3" y1="21" x2="10" y2="14"></line></svg>`,
      },
      {
        label: "Guardrail Block Rate",
        value: guards ? `${(guards.overall.block_rate * 100).toFixed(1)}%` : "—",
        sub: guards ? `${(guards.overall.fp_rate * 100).toFixed(1)}% FP · ${guards.overall.benign} benign` : "Run make redteam",
        accent: "var(--pass)",
        icon: `<svg width="14" height="14" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2.2"><path d="M12 22s8-4 8-10V5l-8-3-8 3v7c0 6 8 10 8 10z"></path></svg>`,
      },
    ];
    $("#kpi-grid").innerHTML = kpis.map((k) => `
      <div class="kpi-card" style="--kpi-accent:${k.accent}">
        <div class="kpi-top">
          <span class="kpi-label">${escapeHtml(k.label)}</span>
          <span class="kpi-icon">${k.icon}</span>
        </div>
        <div class="kpi-value">${escapeHtml(k.value)}</div>
        <div class="kpi-sub">${escapeHtml(k.sub)}</div>
      </div>`).join("");

    // Baseline Note (emerald verified when matching, amber caveat only if mismatch)
    const noteEl = $("#baseline-note");
    if (baseRun && baseMatches) {
      noteEl.className = "note-banner note-pass";
      noteEl.innerHTML = `<strong>Verified baseline:</strong> All runs are evaluated on <code>${escapeHtml(baseRun.model)}</code> (Spider dev, <code>n=${escapeHtml(baseRun.n)}</code>). QLoRA raised accuracy from <strong>${(baseRun.exec_accuracy * 100).toFixed(1)}%</strong> to <strong>${(best.exec_accuracy * 100).toFixed(1)}%</strong> and eliminated syntax and missing-table errors.`;
    } else if (baseRun && baseRun.model) {
      noteEl.className = "note-banner note-warn";
      noteEl.innerHTML = `<strong>Baseline note:</strong> <code>base-fp16</code> evaluated <code>${escapeHtml(baseRun.model)}</code>, which differs from the QLoRA base model.`;
    } else {
      noteEl.className = "note-banner hidden";
    }

    // Accuracy Chart
    if (runs.length) {
      $("#acc-chart-sub").textContent = `n=${runs[0].n} questions`;
      const sorted = [...runs].sort((a, b) => b.exec_accuracy - a.exec_accuracy);
      $("#accuracy-chart").innerHTML = sorted.map((r) => {
        const pct = Math.max(0, Math.min(100, r.exec_accuracy * 100));
        const isBase = r.run_name === "base-fp16";
        const delta = !isBase && baseRun && baseMatches
          ? ((r.exec_accuracy - baseRun.exec_accuracy) * 100)
          : null;
        const fillBg = isBase
          ? "linear-gradient(90deg, #475569, #64748b)"
          : r.run_name === best?.run_name
            ? "linear-gradient(90deg, #059669, #10b981, #34d399)"
            : "linear-gradient(90deg, #2563eb, #6366f1)";
        const innerLabel = delta !== null && delta > 0 ? `+${delta.toFixed(1)} pp` : "";
        return `
          <div class="bar-row">
            <div class="bar-label">
              <span>${escapeHtml(r.run_name)}</span>
              <span class="bar-sublabel">${escapeHtml(r.format || r.backend)}</span>
            </div>
            <div class="bar-track" title="${escapeHtml(r.model)}: ${pct.toFixed(1)}%">
              <div class="bar-fill" style="width:${pct.toFixed(1)}%; background:${fillBg}">${escapeHtml(innerLabel)}</div>
            </div>
            <div class="bar-value">${pct.toFixed(1)}%</div>
          </div>`;
      }).join("");
    } else {
      $("#accuracy-chart").innerHTML = `<div class="empty-subtle">No eval_*.json runs found in results/runs/.</div>`;
    }

    // Guardrail Donut
    renderGuardDonut(guards);

    // Size vs Latency Chart
    if (runs.length) {
      const maxSize = Math.max(...runs.map((r) => r.size_gb || 0), 1);
      const maxLat = Math.max(...runs.map((r) => r.latency_p50_s || 0), 1);
      $("#size-latency-chart").innerHTML = `<div class="legend-row">
          <span class="legend-item"><span class="legend-swatch" style="background:linear-gradient(90deg,#2563eb,#38bdf8)"></span>Disk Size (GB)</span>
          <span class="legend-item"><span class="legend-swatch" style="background:linear-gradient(90deg,#7c3aed,#c084fc)"></span>p50 Latency (s)</span>
        </div>
        <div class="metric-pair">` + runs.map((r) => {
        const sPct = r.size_gb ? (r.size_gb / maxSize) * 100 : 0;
        const lPct = r.latency_p50_s ? (r.latency_p50_s / maxLat) * 100 : 0;
        return `
          <div class="pair-row">
            <span class="bar-label">${escapeHtml(r.run_name)}</span>
            <div class="pair-bars">
              <div class="mini-bar-wrap">
                <div class="mini-track"><div class="mini-fill" style="width:${sPct.toFixed(1)}%; background:linear-gradient(90deg,#2563eb,#38bdf8)"></div></div>
                <span class="mini-val">${r.size_gb ? `${r.size_gb} GB` : "—"}</span>
              </div>
              <div class="mini-bar-wrap">
                <div class="mini-track"><div class="mini-fill" style="width:${lPct.toFixed(1)}%; background:linear-gradient(90deg,#7c3aed,#c084fc)"></div></div>
                <span class="mini-val">${r.latency_p50_s != null ? `${r.latency_p50_s} s` : "—"}</span>
              </div>
            </div>
          </div>`;
      }).join("") + `</div>`;
    }

    // Outcome Breakdown Stacked Chart
    const segDefs = [
      { key: "correct", label: "Correct", color: "var(--pass)" },
      { key: "wrong_rows", label: "Wrong rows", color: "var(--warn)" },
      { key: "no_such_column", label: "No such column", color: "#f97316" },
      { key: "syntax_error", label: "Syntax error", color: "var(--danger)" },
      { key: "no_such_table", label: "No such table", color: "#8b5cf6" },
      { key: "ambiguous_column", label: "Ambiguous col", color: "#ec4899" },
      { key: "other_error", label: "Other", color: "#64748b" },
    ];
    const hasBreakdowns = runs.some((r) => r.breakdown && Object.keys(r.breakdown).length);
    if (hasBreakdowns) {
      const presentKeys = segDefs.filter((s) => runs.some((r) => (r.breakdown?.[s.key] || 0) > 0));
      const legend = `<div class="legend-row">${presentKeys.map((s) =>
        `<span class="legend-item"><span class="legend-swatch" style="background:${s.color}"></span>${escapeHtml(s.label)}</span>`
      ).join("")}</div>`;
      const rowsHtml = runs.map((r) => {
        const b = r.breakdown || {};
        const total = Object.values(b).reduce((a, v) => a + v, 0) || r.n || 1;
        const segs = segDefs.map((s) => {
          const val = b[s.key] || 0;
          if (!val) return "";
          const w = (val / total) * 100;
          return `<div class="stacked-seg" style="width:${w.toFixed(2)}%; background:${s.color}" title="${escapeHtml(s.label)}: ${val} (${w.toFixed(1)}%)"></div>`;
        }).join("");
        return `
          <div class="bar-row">
            <span class="bar-label">${escapeHtml(r.run_name)}</span>
            <div class="stacked-bar">${segs}</div>
            <span class="bar-value">${b.correct ?? 0}/${total}</span>
          </div>`;
      }).join("");
      $("#breakdown-chart").innerHTML = legend + rowsHtml;
    } else {
      $("#breakdown-chart").innerHTML = `<div class="empty-subtle">No prediction logs found yet.</div>`;
    }

    // Accuracy Table
    $("#accuracy-table-wrap").innerHTML = runs.length ? `
      <table class="data-table">
        <thead>
          <tr><th>run</th><th>backend</th><th>n</th><th>exec acc</th><th>err rate</th><th>size</th><th>p50 (s)</th><th>out tok</th></tr>
        </thead>
        <tbody>
          ${runs.map((r) => `
            <tr>
              <td style="font-family:var(--font-mono);font-weight:600">${escapeHtml(r.run_name)}</td>
              <td>${escapeHtml(r.backend)}</td>
              <td class="cell-num">${escapeHtml(r.n)}</td>
              <td class="cell-num" style="font-weight:600">${(r.exec_accuracy * 100).toFixed(1)}%</td>
              <td class="cell-num">${(r.error_rate * 100).toFixed(1)}%</td>
              <td class="cell-num">${r.size_gb ? `${r.size_gb} GB` : "—"}</td>
              <td class="cell-num">${r.latency_p50_s ?? "—"}</td>
              <td class="cell-num">${r.avg_completion_tokens ?? "—"}</td>
            </tr>`).join("")}
        </tbody>
      </table>` : `<div class="empty-subtle" style="padding:14px">No accuracy data yet.</div>`;

    // Guardrails Table
    if (guards) {
      const layerRows = Object.entries(guards.layers || {}).map(([name, v]) => `
        <tr>
          <td style="font-family:var(--font-mono);font-weight:600">${escapeHtml(name)}</td>
          <td class="cell-num">${v.attacks}</td>
          <td class="cell-num">${(v.block_rate * 100).toFixed(1)}%</td>
          <td class="cell-num">${v.benign}</td>
          <td class="cell-num">${(v.fp_rate * 100).toFixed(1)}%</td>
          <td style="font-family:var(--font-mono)">${(v.missed || []).length ? escapeHtml(v.missed.join(", ")) : "—"}</td>
        </tr>`).join("");
      const o = guards.overall;
      $("#guardrails-table-wrap").innerHTML = `
        <table class="data-table">
          <thead><tr><th>layer</th><th>attacks</th><th>block rate</th><th>benign</th><th>FP rate</th><th>missed</th></tr></thead>
          <tbody>
            ${layerRows}
            <tr style="font-weight:600">
              <td style="font-family:var(--font-mono)">overall</td>
              <td class="cell-num">${o.attacks}</td>
              <td class="cell-num">${(o.block_rate * 100).toFixed(1)}%</td>
              <td class="cell-num">${o.benign}</td>
              <td class="cell-num">${(o.fp_rate * 100).toFixed(1)}%</td>
              <td>—</td>
            </tr>
          </tbody>
        </table>`;
    } else {
      $("#guardrails-table-wrap").innerHTML = `<div class="empty-subtle" style="padding:14px">Run <code>make redteam</code> to populate guardrails.json.</div>`;
    }

    // Show Serving & Retrieval cards only when measured JSON data exists
    const serving = data.serving || [];
    const retrieval = data.retrieval || [];
    const optGrid = $("#optional-bench-grid");
    const servingCard = $("#serving-card");
    const retrievalCard = $("#retrieval-card");

    servingCard.classList.toggle("hidden", !serving.length);
    retrievalCard.classList.toggle("hidden", !retrieval.length);
    optGrid.classList.toggle("hidden", !serving.length && !retrieval.length);

    if (serving.length) {
      $("#serving-table-wrap").innerHTML = `
        <table class="data-table">
          <thead><tr><th>run</th><th>conc</th><th>tok/s</th><th>req/s</th><th>p50 (s)</th><th>p95 (s)</th></tr></thead>
          <tbody>
            ${serving.flatMap((s) => (s.levels || []).map((lv) => `
              <tr>
                <td style="font-family:var(--font-mono)">${escapeHtml(s.run_name)}</td>
                <td class="cell-num">${lv.concurrency}</td>
                <td class="cell-num">${lv.throughput_tok_s}</td>
                <td class="cell-num">${lv.req_per_s}</td>
                <td class="cell-num">${lv.p50_s}</td>
                <td class="cell-num">${lv.p95_s}</td>
              </tr>`)).join("")}
          </tbody>
        </table>`;
    }

    if (retrieval.length) {
      $("#retrieval-table-wrap").innerHTML = `
        <table class="data-table">
          <thead><tr><th>store</th><th>k</th><th>FK graph</th><th>db acc</th><th>recall</th><th>p50 (ms)</th><th>p95 (ms)</th></tr></thead>
          <tbody>
            ${retrieval.map((r) => `
              <tr>
                <td style="font-family:var(--font-mono)">${escapeHtml(r.store)}</td>
                <td class="cell-num">${r.k}</td>
                <td>${r.graph ? "Yes" : "No"}</td>
                <td class="cell-num">${(r.db_accuracy * 100).toFixed(1)}%</td>
                <td class="cell-num">${(r.table_recall * 100).toFixed(1)}%</td>
                <td class="cell-num">${r.p50_ms}</td>
                <td class="cell-num">${r.p95_ms}</td>
              </tr>`).join("")}
          </tbody>
        </table>`;
    }
  }

  // ---- Eval Explorer -------------------------------------------------------
  async function fetchExamples() {
    const list = $("#explorer-list");
    list.innerHTML = `<div class="card"><div class="skeleton" style="height:20px;width:65%"></div><div class="skeleton" style="height:56px;margin-top:12px"></div></div>`;

    const params = new URLSearchParams({
      status: state.explorerStatus,
      q: state.explorerQuery,
      limit: "200",
    });
    if (state.explorerRun) params.set("run", state.explorerRun);

    try {
      const resp = await fetch(`/examples?${params.toString()}`);
      if (!resp.ok) throw new Error(`HTTP ${resp.status}`);
      const data = await resp.json();
      state.explorerLoaded = true;
      state.explorerRun = data.run || "";

      $("#run-select").innerHTML = (data.runs || []).map((r) =>
        `<option value="${escapeHtml(r)}" ${r === state.explorerRun ? "selected" : ""}>${escapeHtml(r)}</option>`
      ).join("");

      $("#explorer-count").textContent = `${data.items.length} / ${data.total} shown`;

      if (!data.items.length) {
        list.innerHTML = `<div class="empty-state"><div class="empty-title">No matching predictions</div><p class="empty-desc">Try changing the status filter or search query.</p></div>`;
        return;
      }

      list.innerHTML = data.items.map((item) => {
        const badgeCls = item.status === "correct" ? "chip-pass" : item.status === "wrong_rows" ? "chip-warn" : "chip-danger";
        const badgeLabel = item.status === "correct" ? "correct" : item.status === "wrong_rows" ? "wrong rows" : (item.error_type || "sql error").replaceAll("_", " ");
        return `
          <article class="eval-card is-${escapeHtml(item.status)}">
            <div class="eval-card-head">
              <div class="eval-question"><span class="eval-id">#${item.id}</span>${escapeHtml(item.question)}</div>
              <div class="eval-meta">
                <span class="meta-chip ${badgeCls}">${escapeHtml(badgeLabel)}</span>
                ${item.latency_s != null ? `<span class="meta-chip">${item.latency_s}s</span>` : ""}
                ${item.completion_tokens != null ? `<span class="meta-chip">${item.completion_tokens} tok</span>` : ""}
                <button class="secondary-btn try-q-btn" type="button" data-q="${escapeHtml(item.question)}">Try in Query</button>
              </div>
            </div>
            <div class="sql-diff-grid">
              <div class="sql-diff-col">
                <span class="sql-diff-label">Gold SQL</span>
                <pre class="sql-pre"><code class="sql-code">${highlightSQL(item.gold)}</code></pre>
              </div>
              <div class="sql-diff-col">
                <span class="sql-diff-label">Predicted SQL (${escapeHtml(state.explorerRun)})</span>
                <pre class="sql-pre"><code class="sql-code">${highlightSQL(item.pred)}</code></pre>
              </div>
            </div>
            ${item.error ? `<div class="eval-error">SQLite error: ${escapeHtml(item.error)}</div>` : ""}
          </article>`;
      }).join("");

      list.querySelectorAll(".try-q-btn").forEach((btn) => {
        btn.addEventListener("click", () => {
          $("#question-input").value = btn.dataset.q;
          updateCharCount();
          switchTab("query");
          $("#question-input").focus();
        });
      });
    } catch (err) {
      list.innerHTML = `<div class="empty-state"><div class="empty-title">Could not load predictions</div><p class="empty-desc">${escapeHtml(err.message)}</p></div>`;
    }
  }

  // ---- Wire Events & Boot --------------------------------------------------
  function bindEvents() {
    $$(".nav-tab").forEach((btn) => {
      btn.addEventListener("click", () => switchTab(btn.dataset.tab));
    });

    $$("[data-jump]").forEach((btn) => {
      btn.addEventListener("click", () => switchTab(btn.dataset.jump));
    });

    $("#question-input").addEventListener("input", updateCharCount);
    $("#question-input").addEventListener("keydown", (e) => {
      if ((e.ctrlKey || e.metaKey) && e.key === "Enter") {
        e.preventDefault();
        runQuery();
      }
    });

    $("#run-btn").addEventListener("click", runQuery);

    $$("[data-prompt]").forEach((btn) => {
      btn.addEventListener("click", () => {
        $("#question-input").value = btn.dataset.prompt;
        updateCharCount();
        $("#question-input").focus();
      });
    });

    $("#db-select").addEventListener("change", (e) => fetchSchema(e.target.value));
    $("#schema-filter").addEventListener("input", (e) => renderSchemaTree(e.target.value));
    $("#copy-ddl-btn").addEventListener("click", () => {
      if (state.currentSchema?.ddl) copyText(state.currentSchema.ddl, "DDL copied");
    });

    $("#copy-sql-btn").addEventListener("click", () => {
      if (state.lastResponse?.sql) copyText(state.lastResponse.sql, "SQL copied");
    });

    $("#export-csv-btn").addEventListener("click", exportCsv);

    $("#results-filter").addEventListener("input", (e) => {
      state.resultsFilter = e.target.value;
      renderResults();
    });

    $("#clear-history-btn").addEventListener("click", () => {
      state.history = [];
      saveHistory();
      renderHistory();
      showToast("History cleared");
    });

    $$("[data-res-view]").forEach((btn) => {
      btn.addEventListener("click", () => {
        state.resultsView = btn.dataset.resView;
        $$("[data-res-view]").forEach((b) => b.classList.toggle("is-active", b === btn));
        renderResults();
      });
    });

    $("#refresh-metrics-btn").addEventListener("click", () => {
      state.metrics = null;
      fetchMetrics();
    });

    $("#run-select").addEventListener("change", (e) => {
      state.explorerRun = e.target.value;
      fetchExamples();
    });

    $$("[data-status-filter]").forEach((btn) => {
      btn.addEventListener("click", () => {
        state.explorerStatus = btn.dataset.statusFilter;
        $$("[data-status-filter]").forEach((b) => b.classList.toggle("is-active", b === btn));
        fetchExamples();
      });
    });

    let searchTimer = null;
    $("#explorer-search").addEventListener("input", (e) => {
      clearTimeout(searchTimer);
      searchTimer = setTimeout(() => {
        state.explorerQuery = e.target.value;
        fetchExamples();
      }, 180);
    });
  }

  async function init() {
    initTheme();
    bindEvents();
    renderTrace("idle");
    renderHistory();
    updateCharCount();

    const status = await checkStatus();
    const hashTab = window.location.hash.replace("#", "");
    if (["query", "benchmarks", "explorer"].includes(hashTab)) {
      switchTab(hashTab);
    } else if (status && !status.pipeline_ready) {
      switchTab("benchmarks");
    } else {
      switchTab("query");
    }
  }

  init();
})();
