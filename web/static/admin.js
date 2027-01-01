(() => {
  "use strict";

  const TOKEN_KEY = "vimind_admin_token";
  const authorForm = document.getElementById("author-form");
  const authorFields = ["name", "title", "location", "bio", "github", "cv"];
  const collections = ["projects", "achievements"];

  function addAuthorRow(key, item = {}) {
    const row = document.createElement("fieldset");
    row.className = "admin-form";
    const project = key === "projects";
    row.innerHTML = `
      <label class="form-field">Tiêu đề<input name="itemTitle" maxlength="200" required></label>
      ${project
        ? '<label class="form-field">Liên kết<input name="url" type="url" required></label>'
        : '<label class="form-field">Mô tả<textarea name="description" rows="3" maxlength="4000" required></textarea></label>'}
      <button type="button" class="btn-secondary">Xóa mục</button>`;
    row.elements.itemTitle.value = item.title || "";
    const field = project ? "url" : "description";
    row.elements[field].value = item[field] || "";
    row.querySelector("button").onclick = () => row.remove();
    document.getElementById(key).append(row);
    return row;
  }

  async function loadAuthor() {
    const status = document.getElementById("author-status");
    authorForm.classList.add("hidden");
    status.textContent = "Đang tải…";
    try {
      const resp = await fetch(ui.apiUrl("/api/author"), { cache: "no-store" });
      if (!resp.ok) throw new Error();
      const data = await resp.json();
      for (const key of authorFields) {
        authorForm.elements[key].value = data[key];
      }
      for (const key of collections) {
        document.getElementById(key).replaceChildren();
        data[key].forEach(item => addAuthorRow(key, item));
      }
      authorForm.querySelector("output").textContent = "";
      authorForm.classList.remove("hidden");
      status.textContent = "";
    } catch {
      status.textContent = "Không tải được hồ sơ. Hãy tải lại trang.";
    }
  }

  for (const button of authorForm.querySelectorAll("[data-add]")) {
    button.onclick = () => addAuthorRow(button.dataset.add).elements.itemTitle.focus();
  }

  authorForm.onsubmit = async event => {
    event.preventDefault();
    const profile = {};
    for (const key of authorFields) {
      profile[key] = authorForm.elements[key].value.trim();
    }
    for (const key of collections) {
      const field = key === "projects" ? "url" : "description";
      profile[key] = Array.from(document.getElementById(key).children, row => ({
        title: row.elements.itemTitle.value.trim(),
        [field]: row.elements[field].value.trim(),
      }));
    }
    const output = authorForm.querySelector("output");
    const save = event.submitter;
    save.disabled = true;
    output.textContent = "Đang lưu…";
    try {
      const { resp, data } = await adminFetch("/api/admin/author", {
        method: "PUT",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify(profile),
      });
      output.textContent = resp.ok ? "Đã lưu hồ sơ." : resp.status === 422
        ? "Kiểm tra nội dung, liên kết HTTP(S) và giới hạn 100 mục mỗi danh sách."
        : authErrorMessage(resp.status, data);
    } catch {
      output.textContent = "Lỗi kết nối. Hãy thử lưu lại.";
    } finally {
      save.disabled = false;
    }
  };

  const ui = window.ViMindUI || {
    apiUrl: (path) => `${String(window.VIMIND_API_BASE || "").replace(/\/+$/, "")}${path}`,
    showToast: () => {},
    closeMobileSidebar: () => {},
  };

  let adminOpen = false;
  let adminToken = readToken();

  const el = {
    mainArea: document.querySelector(".main-area"),
    chatViewport: document.getElementById("chat-viewport"),
    composerDock: document.querySelector(".composer-dock"),
    navChatBtn: document.getElementById("nav-chat-btn"),
    navAdminBtn: document.getElementById("nav-admin-btn"),
    topbarAdminBtn: document.getElementById("topbar-admin-btn"),
    adminPanel: document.getElementById("admin-panel"),
    adminBackChatBtn: document.getElementById("admin-back-chat-btn"),
    adminLogoutBtn: document.getElementById("admin-logout-btn"),
    authCard: document.getElementById("admin-auth-card"),
    authForm: document.getElementById("admin-auth-form"),
    tokenInput: document.getElementById("admin-token-input"),
    unlockBtn: document.getElementById("admin-unlock-btn"),
    authError: document.getElementById("admin-auth-error"),
    dashboard: document.getElementById("admin-dashboard"),
    infModeBadge: document.getElementById("admin-inference-mode-badge"),
    infForm: document.getElementById("admin-inference-form"),
    infMode: document.getElementById("admin-inf-mode"),
    infApiType: document.getElementById("admin-inf-api-type"),
    infBaseUrl: document.getElementById("admin-inf-base-url"),
    infModel: document.getElementById("admin-inf-model"),
    infApiKey: document.getElementById("admin-inf-api-key"),
    infKeyHint: document.getElementById("admin-inf-key-hint"),
    infStartBtn: document.getElementById("admin-inf-start-btn"),
    infTestBtn: document.getElementById("admin-inf-test-btn"),
    infSaveBtn: document.getElementById("admin-inf-save-btn"),
    infResult: document.getElementById("admin-inf-result"),
    trafficDays: document.getElementById("admin-traffic-days"),
    trafficRefreshBtn: document.getElementById("admin-traffic-refresh-btn"),
    trafficError: document.getElementById("admin-traffic-error"),
    cfBadge: document.getElementById("admin-cf-badge"),
    cfNote: document.getElementById("admin-cf-note"),
    cfMetrics: document.getElementById("admin-cf-metrics"),
    cfRequests: document.getElementById("cf-requests"),
    cfPageviews: document.getElementById("cf-pageviews"),
    cfBytes: document.getElementById("cf-bytes"),
    cfUniques: document.getElementById("cf-uniques"),
    cfChart: document.getElementById("admin-cf-chart"),
    dbBackendBadge: document.getElementById("admin-db-backend-badge"),
    dbSessions: document.getElementById("db-sessions"),
    dbMessages: document.getElementById("db-messages"),
    dbTurns24h: document.getElementById("db-turns-24h"),
    dbBreakdown: document.getElementById("admin-db-breakdown"),
    recentTurnsBody: document.getElementById("admin-recent-turns-body"),
    feedbackRating: document.getElementById("admin-feedback-rating"),
    feedbackRefreshBtn: document.getElementById("admin-feedback-refresh-btn"),
    feedbackExportBtn: document.getElementById("admin-feedback-export-btn"),
    feedbackError: document.getElementById("admin-feedback-error"),
    fbTotal: document.getElementById("fb-total"),
    fbPositive: document.getElementById("fb-positive"),
    fbNegative: document.getElementById("fb-negative"),
    fbRate: document.getElementById("fb-rate"),
    feedbackReasons: document.getElementById("admin-feedback-reasons"),
    feedbackBody: document.getElementById("admin-feedback-body"),
  };

  function readToken() {
    try {
      return sessionStorage.getItem(TOKEN_KEY) || "";
    } catch {
      return "";
    }
  }

  function writeToken(token) {
    adminToken = token;
    try {
      if (token) {
        sessionStorage.setItem(TOKEN_KEY, token);
      } else {
        sessionStorage.removeItem(TOKEN_KEY);
      }
    } catch {
      // Ignore storage errors
    }
  }

  function formatNumber(value) {
    const num = Number(value);
    return Number.isFinite(num) ? num.toLocaleString("en-US") : "—";
  }

  function formatBytes(value) {
    const num = Number(value);
    if (!Number.isFinite(num) || num < 0) return "—";
    if (num < 1024) return `${num} B`;
    const units = ["KB", "MB", "GB", "TB"];
    let size = num;
    let idx = -1;
    while (size >= 1024 && idx < units.length - 1) {
      size /= 1024;
      idx += 1;
    }
    return `${size.toFixed(size >= 10 ? 1 : 2)} ${units[idx]}`;
  }

  function formatTime(raw) {
    if (!raw) return "—";
    const dt = new Date(raw);
    if (Number.isNaN(dt.getTime())) return String(raw);
    return dt.toLocaleString("en-US", {
      month: "short",
      day: "2-digit",
      hour: "2-digit",
      minute: "2-digit",
    });
  }

  function shortSession(id) {
    const s = String(id || "");
    if (!s) return "—";
    return s.length > 12 ? `${s.slice(0, 8)}…` : s;
  }

  function setAlert(node, variant, message) {
    if (!message) {
      node.textContent = "";
      node.className = "admin-alert hidden";
      return;
    }
    node.textContent = message;
    node.className = `admin-alert ${variant}`;
  }

  function authHeaders(extra = {}) {
    const headers = { ...extra };
    if (adminToken) {
      headers.Authorization = `Bearer ${adminToken}`;
    }
    return headers;
  }

  async function adminFetch(path, options = {}) {
    const resp = await fetch(ui.apiUrl(path), {
      ...options,
      headers: authHeaders(options.headers || {}),
    });
    let data = null;
    try {
      data = await resp.json();
    } catch {
      data = null;
    }
    return { resp, data };
  }

  function authErrorMessage(status, data) {
    if (data?.detail) return String(data.detail);
    if (status === 401) return "Missing or invalid admin Bearer token.";
    if (status === 403) return "Admin token rejected.";
    if (status === 503) return "Admin authentication is not configured on the server (VIMIND_ADMIN_TOKEN).";
    return `Authentication failed (HTTP ${status}).`;
  }

  function setPanelOpen(open) {
    adminOpen = open;
    el.adminPanel.classList.toggle("hidden", !open);
    el.chatViewport.classList.toggle("hidden", open);
    el.composerDock.classList.toggle("hidden", open);
    el.mainArea.classList.toggle("admin-open", open);
    el.navAdminBtn.classList.toggle("active", open);
    el.navChatBtn.classList.toggle("active", !open);
    el.topbarAdminBtn.classList.toggle("active", open);
    ui.closeMobileSidebar();

    if (open) {
      if (adminToken) {
        unlockAndLoad(adminToken, true);
      } else {
        showLockedView();
      }
    }
  }

  function showLockedView(errorMsg = "") {
    el.authCard.classList.remove("hidden");
    el.dashboard.classList.add("hidden");
    el.adminLogoutBtn.classList.add("hidden");
    setAlert(el.authError, "error", errorMsg);
  }

  function showUnlockedView() {
    el.authCard.classList.add("hidden");
    el.dashboard.classList.remove("hidden");
    el.adminLogoutBtn.classList.remove("hidden");
    setAlert(el.authError, "", "");
  }

  function renderInferenceConfig(cfg) {
    const mode = cfg?.mode === "llama" ? "llama" : "mock";
    el.infMode.value = mode;
    el.infApiType.value = cfg?.api_type === "completions" ? "completions" : "chat";
    el.infBaseUrl.value = cfg?.base_url || "";
    el.infModel.value = cfg?.model || "vimind-176m";
    el.infApiKey.value = "";

    const hasKey = Boolean(cfg?.has_api_key);
    el.infApiKey.placeholder = hasKey ? "(saved)" : "Optional bearer key";
    el.infKeyHint.textContent = hasKey
      ? "A server API key is saved. Leave blank to keep the existing key."
      : "No server API key saved.";

    el.infModeBadge.textContent = mode.toUpperCase();
    el.infModeBadge.className = `admin-status-badge ${mode === "llama" ? "online" : "muted"}`;
  }

  function normalizeCloudflare(raw) {
    const cf = raw && typeof raw === "object" ? raw : {};
    return {
      configured: Boolean(cf.configured),
      error: cf.error ? String(cf.error) : "",
      message: cf.message ? String(cf.message) : "",
      requests: cf.requests ?? 0,
      pageViews: cf.page_views ?? 0,
      bytes: cf.bytes ?? 0,
      uniques: cf.unique_visitors ?? 0,
      daily: Array.isArray(cf.daily) ? cf.daily : [],
    };
  }

  function normalizeDatabase(raw) {
    const db = raw?.storage && typeof raw.storage === "object" ? raw.storage : {};
    return {
      backend: String(db.backend || "unknown").toUpperCase(),
      error: db.error ? String(db.error) : "",
      totalSessions: db.total_sessions ?? 0,
      totalMessages: db.total_messages ?? 0,
      turns24h: db.turns_last_24h ?? 0,
      breakdown: db.by_backend && typeof db.by_backend === "object" ? db.by_backend : {},
      recentTurns: Array.isArray(db.recent_turns) ? db.recent_turns : [],
    };
  }

  function renderCloudflare(raw) {
    const cf = normalizeCloudflare(raw);
    el.cfChart.innerHTML = "";

    if (!cf.configured) {
      el.cfBadge.textContent = "Not Configured";
      el.cfBadge.className = "admin-status-badge warn";
      el.cfMetrics.classList.add("hidden");
      setAlert(
        el.cfNote,
        "info",
        cf.message ||
          "Cloudflare Analytics is not configured. Set CLOUDFLARE_API_TOKEN and CLOUDFLARE_ZONE_ID on the server to display edge traffic."
      );
      return;
    }

    if (cf.error) {
      el.cfBadge.textContent = "Error";
      el.cfBadge.className = "admin-status-badge error";
      el.cfMetrics.classList.add("hidden");
      setAlert(el.cfNote, "error", cf.error);
      return;
    }

    el.cfBadge.textContent = "Connected";
    el.cfBadge.className = "admin-status-badge online";
    el.cfMetrics.classList.remove("hidden");
    setAlert(el.cfNote, "", "");

    el.cfRequests.textContent = formatNumber(cf.requests);
    el.cfPageviews.textContent = formatNumber(cf.pageViews);
    el.cfBytes.textContent = formatBytes(cf.bytes);
    el.cfUniques.textContent = formatNumber(cf.uniques);

    if (!cf.daily.length) return;

    const maxReq = Math.max(
      1,
      ...cf.daily.map((d) => Number(d?.requests ?? 0) || 0)
    );
    const chartWrap = document.createElement("div");
    chartWrap.className = "bar-chart-grid";

    for (const point of cf.daily) {
      const value = Number(point?.requests ?? 0) || 0;
      const pct = Math.max(value > 0 ? 6 : 2, Math.round((value / maxReq) * 100));
      const dateStr = String(point?.date || point?.day || "");
      const label = dateStr.length >= 5 ? dateStr.slice(-5) : dateStr;

      const col = document.createElement("div");
      col.className = "bar-col";
      col.title = `${dateStr}: ${formatNumber(value)} requests`;

      const barTrack = document.createElement("div");
      barTrack.className = "bar-track";

      const barFill = document.createElement("div");
      barFill.className = "bar-fill";
      barFill.style.height = `${pct}%`;

      const barLabel = document.createElement("span");
      barLabel.className = "bar-label mono";
      barLabel.textContent = label;

      barTrack.appendChild(barFill);
      col.appendChild(barTrack);
      col.appendChild(barLabel);
      chartWrap.appendChild(col);
    }

    el.cfChart.appendChild(chartWrap);
  }

  function createRatingBadge(rating) {
    const badge = document.createElement("span");
    const numeric = Number(rating);
    if (numeric === 1) {
      badge.className = "rating-badge positive";
      badge.textContent = "👍 +1";
    } else if (numeric === -1) {
      badge.className = "rating-badge negative";
      badge.textContent = "👎 -1";
    } else {
      badge.className = "rating-badge none";
      badge.textContent = "—";
    }
    return badge;
  }

  function renderDatabase(raw) {
    const db = normalizeDatabase(raw);

    el.dbBackendBadge.textContent = db.backend;
    el.dbBackendBadge.className = `admin-status-badge ${
      db.error ? "error" : db.backend === "SUPABASE" ? "online" : db.backend === "SQLITE" ? "info" : "muted"
    }`;
    if (db.error) {
      setAlert(el.trafficError, "error", db.error);
    }

    el.dbSessions.textContent = formatNumber(db.totalSessions);
    el.dbMessages.textContent = formatNumber(db.totalMessages);
    el.dbTurns24h.textContent = formatNumber(db.turns24h);

    el.dbBreakdown.innerHTML = "";
    const keys = ["mock", "llama", "fallback", "error"];
    const extraKeys = Object.keys(db.breakdown).filter((k) => !keys.includes(k));
    for (const key of [...keys, ...extraKeys]) {
      if (!(key in db.breakdown) && !keys.includes(key)) continue;
      const pill = document.createElement("span");
      pill.className = `breakdown-pill backend-${key}`;

      const name = document.createElement("span");
      name.textContent = key;

      const count = document.createElement("strong");
      count.className = "mono";
      count.textContent = formatNumber(db.breakdown[key] ?? 0);

      pill.appendChild(name);
      pill.appendChild(count);
      el.dbBreakdown.appendChild(pill);
    }

    el.recentTurnsBody.innerHTML = "";
    if (!db.recentTurns.length) {
      const tr = document.createElement("tr");
      const td = document.createElement("td");
      td.colSpan = 7;
      td.className = "admin-table-empty";
      td.textContent = "No turns recorded yet.";
      tr.appendChild(td);
      el.recentTurnsBody.appendChild(tr);
      return;
    }

    for (const turn of db.recentTurns) {
      const tr = document.createElement("tr");

      const tdTime = document.createElement("td");
      tdTime.className = "mono nowrap";
      tdTime.textContent = formatTime(turn?.created_at || turn?.ts || turn?.timestamp);

      const tdSession = document.createElement("td");
      tdSession.className = "mono nowrap";
      tdSession.title = String(turn?.session_id || "");
      tdSession.textContent = shortSession(turn?.session_id);

      const tdModel = document.createElement("td");
      tdModel.className = "mono nowrap";
      tdModel.textContent = String(turn?.model || "—");

      const tdBackend = document.createElement("td");
      const badge = document.createElement("span");
      const backendName = String(turn?.backend || "unknown").toLowerCase();
      badge.className = `table-backend-badge backend-${backendName}`;
      badge.textContent = backendName;
      tdBackend.appendChild(badge);

      const tdPrompt = document.createElement("td");
      tdPrompt.className = "prompt-preview-cell";
      tdPrompt.textContent = String(turn?.user_preview || "—");

      const tdLatency = document.createElement("td");
      tdLatency.className = "mono nowrap";
      tdLatency.textContent =
        turn?.latency_ms != null && Number.isFinite(Number(turn.latency_ms))
          ? `${Math.round(Number(turn.latency_ms))} ms`
          : "—";

      const tdRating = document.createElement("td");
      tdRating.className = "nowrap";
      tdRating.appendChild(createRatingBadge(turn?.rating));

      tr.appendChild(tdTime);
      tr.appendChild(tdSession);
      tr.appendChild(tdModel);
      tr.appendChild(tdBackend);
      tr.appendChild(tdPrompt);
      tr.appendChild(tdLatency);
      tr.appendChild(tdRating);
      el.recentTurnsBody.appendChild(tr);
    }
  }

  function renderFeedback(raw) {
    const fb = raw && typeof raw === "object" ? raw : {};
    if (fb.error) {
      setAlert(el.feedbackError, "error", String(fb.error));
    }

    el.fbTotal.textContent = formatNumber(fb.total ?? 0);
    el.fbPositive.textContent = formatNumber(fb.positive ?? 0);
    el.fbNegative.textContent = formatNumber(fb.negative ?? 0);
    el.fbRate.textContent =
      fb.positive_rate != null && Number.isFinite(Number(fb.positive_rate))
        ? `${Number(fb.positive_rate).toFixed(1)}%`
        : "—";

    el.feedbackReasons.innerHTML = "";
    const byReason = fb.by_reason && typeof fb.by_reason === "object" ? fb.by_reason : {};
    const reasonKeys = Object.keys(byReason).sort((a, b) => (Number(byReason[b]) || 0) - (Number(byReason[a]) || 0));
    for (const key of reasonKeys) {
      const pill = document.createElement("span");
      pill.className = "breakdown-pill";

      const label = document.createElement("span");
      label.textContent = key.replaceAll("_", " ");

      const count = document.createElement("strong");
      count.className = "mono";
      count.textContent = formatNumber(byReason[key] ?? 0);

      pill.appendChild(label);
      pill.appendChild(count);
      el.feedbackReasons.appendChild(pill);
    }

    el.feedbackBody.innerHTML = "";
    const items = Array.isArray(fb.recent_feedback) ? fb.recent_feedback : [];
    if (!items.length) {
      const tr = document.createElement("tr");
      const td = document.createElement("td");
      td.colSpan = 6;
      td.className = "admin-table-empty";
      td.textContent = "No feedback recorded yet.";
      tr.appendChild(td);
      el.feedbackBody.appendChild(tr);
      return;
    }

    for (const item of items) {
      const tr = document.createElement("tr");

      const tdTime = document.createElement("td");
      tdTime.className = "mono nowrap";
      tdTime.textContent = formatTime(item?.updated_at || item?.created_at);

      const tdRating = document.createElement("td");
      tdRating.className = "nowrap";
      tdRating.appendChild(createRatingBadge(item?.rating));

      const tdModel = document.createElement("td");
      tdModel.className = "mono nowrap";
      tdModel.textContent = String(item?.model || "—");

      const tdReason = document.createElement("td");
      tdReason.className = "nowrap";
      tdReason.textContent = item?.reason ? String(item.reason).replaceAll("_", " ") : "—";

      const tdPrompt = document.createElement("td");
      tdPrompt.className = "prompt-preview-cell";
      tdPrompt.textContent = String(item?.user_preview || "—");

      const tdComment = document.createElement("td");
      tdComment.className = "comment-preview-cell";
      tdComment.textContent = item?.comment ? String(item.comment) : "—";

      tr.appendChild(tdTime);
      tr.appendChild(tdRating);
      tr.appendChild(tdModel);
      tr.appendChild(tdReason);
      tr.appendChild(tdPrompt);
      tr.appendChild(tdComment);
      el.feedbackBody.appendChild(tr);
    }
  }

  async function loadFeedback() {
    if (!el.feedbackBody) return;
    const days = Number(el.trafficDays.value) || 7;
    const rating = el.feedbackRating?.value || "all";
    el.feedbackRefreshBtn.disabled = true;
    setAlert(el.feedbackError, "", "");

    try {
      const { resp, data } = await adminFetch(
        `/api/admin/feedback?days=${encodeURIComponent(days)}&rating=${encodeURIComponent(rating)}`
      );
      if (resp.status === 401 || resp.status === 403 || resp.status === 503) {
        writeToken("");
        showLockedView(authErrorMessage(resp.status, data));
        return;
      }
      if (!resp.ok) {
        setAlert(el.feedbackError, "error", data?.detail || `Failed to load feedback (HTTP ${resp.status}).`);
        return;
      }
      renderFeedback(data?.feedback);
    } catch {
      setAlert(el.feedbackError, "error", "Could not reach /api/admin/feedback.");
    } finally {
      el.feedbackRefreshBtn.disabled = false;
    }
  }

  async function handleExportFeedback() {
    const days = Number(el.trafficDays.value) || 30;
    const rating = el.feedbackRating?.value || "all";
    el.feedbackExportBtn.disabled = true;
    setAlert(el.feedbackError, "", "");

    try {
      const resp = await fetch(
        ui.apiUrl(
          `/api/admin/feedback/export?days=${encodeURIComponent(days)}&rating=${encodeURIComponent(rating)}`
        ),
        { headers: authHeaders() }
      );
      if (resp.status === 401 || resp.status === 403 || resp.status === 503) {
        let data = null;
        try {
          data = await resp.json();
        } catch {
          data = null;
        }
        writeToken("");
        showLockedView(authErrorMessage(resp.status, data));
        return;
      }
      if (!resp.ok) {
        setAlert(el.feedbackError, "error", `Failed to export feedback (HTTP ${resp.status}).`);
        return;
      }

      const blob = await resp.blob();
      const url = URL.createObjectURL(blob);
      const link = document.createElement("a");
      link.href = url;
      link.download = "vimind-rlhf-feedback.jsonl";
      document.body.appendChild(link);
      link.click();
      link.remove();
      URL.revokeObjectURL(url);
      ui.showToast("Exported vimind-rlhf-feedback.jsonl.");
    } catch {
      setAlert(el.feedbackError, "error", "Could not export feedback JSONL.");
    } finally {
      el.feedbackExportBtn.disabled = false;
    }
  }

  async function loadTraffic() {
    const days = Number(el.trafficDays.value) || 7;
    el.trafficRefreshBtn.disabled = true;
    setAlert(el.trafficError, "", "");

    try {
      const { resp, data } = await adminFetch(`/api/admin/traffic?days=${encodeURIComponent(days)}`);
      if (resp.status === 401 || resp.status === 403 || resp.status === 503) {
        writeToken("");
        showLockedView(authErrorMessage(resp.status, data));
        return;
      }
      if (!resp.ok) {
        setAlert(el.trafficError, "error", data?.detail || `Failed to load traffic (HTTP ${resp.status}).`);
        return;
      }
      renderCloudflare(data?.cloudflare);
      renderDatabase(data);
    } catch {
      setAlert(el.trafficError, "error", "Could not reach /api/admin/traffic.");
    } finally {
      el.trafficRefreshBtn.disabled = false;
    }
  }

  async function unlockAndLoad(candidateToken, silentAuto = false) {
    const token = candidateToken.trim();
    if (!token) {
      showLockedView("Please enter an admin Bearer token.");
      return;
    }

    const previous = adminToken;
    adminToken = token;
    el.unlockBtn.disabled = true;
    setAlert(el.authError, "", "");

    try {
      const { resp, data } = await adminFetch("/api/admin/inference");
      if (resp.status === 401 || resp.status === 403 || resp.status === 503) {
        writeToken("");
        showLockedView(authErrorMessage(resp.status, data));
        return;
      }
      if (!resp.ok) {
        adminToken = previous;
        showLockedView(data?.detail || `Failed to verify admin token (HTTP ${resp.status}).`);
        return;
      }

      writeToken(token);
      el.tokenInput.value = "";
      showUnlockedView();
      loadAuthor();
      renderInferenceConfig(data?.config || {});
      setAlert(el.infResult, "", "");
      await Promise.all([loadTraffic(), loadFeedback()]);
      if (!silentAuto) {
        ui.showToast("Admin console unlocked.");
      }
    } catch {
      adminToken = previous;
      showLockedView("Could not reach the server to verify admin token.");
    } finally {
      el.unlockBtn.disabled = false;
    }
  }

  async function handleStartInference() {
    el.infStartBtn.disabled = true;
    setAlert(el.infResult, "info", "Contacting the Colab inference manager…");
    try {
      const { resp, data } = await adminFetch("/api/admin/inference/start", { method: "POST" });
      if (resp.status === 401 || resp.status === 403) {
        writeToken("");
        showLockedView(authErrorMessage(resp.status, data));
        return;
      }
      if (!resp.ok) {
        setAlert(el.infResult, "error", data?.detail || `Start request failed (HTTP ${resp.status}).`);
        return;
      }
      const messages = {
        starting: ["info", "Colab is starting. Use Test Connection in a minute to check availability."],
        retrying: ["warn", "The manager will retry the start request automatically."],
        ready: ["info", "The manager already lists a ready session. Use Test Connection to verify access."],
        stopping: ["warn", "The session is stopping. Try again when it has stopped."],
        stop_failed: ["error", "The previous session could not stop. Check the manager logs."],
        failed: ["error", "The session failed to start. Check the manager logs."],
      };
      const [variant, message] = messages[data?.status] || ["error", "Could not confirm the session status."];
      setAlert(el.infResult, variant, message);
    } catch {
      setAlert(el.infResult, "error", "Could not confirm the start request. Test Connection before trying again.");
    } finally {
      el.infStartBtn.disabled = false;
    }
  }

  async function handleTestInference() {
    el.infTestBtn.disabled = true;
    setAlert(el.infResult, "info", "Testing connection…");

    const payload = {
      base_url: el.infBaseUrl.value.trim(),
    };
    const key = el.infApiKey.value.trim();
    if (key) payload.api_key = key;

    try {
      const { resp, data } = await adminFetch("/api/admin/inference/test", {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify(payload),
      });
      if (resp.status === 401 || resp.status === 403 || resp.status === 503) {
        writeToken("");
        showLockedView(authErrorMessage(resp.status, data));
        return;
      }
      if (!resp.ok) {
        setAlert(el.infResult, "error", data?.detail || `Connection test failed (HTTP ${resp.status}).`);
        return;
      }

      const reachable = Boolean(data?.reachable);
      const modelsList = Array.isArray(data?.models) && data.models.length ? ` Models: ${data.models.join(", ")}.` : "";
      setAlert(
        el.infResult,
        reachable ? "online" : "warn",
        `${data?.message || (reachable ? "Server reachable." : "Server unreachable.")}${modelsList}`
      );
    } catch {
      setAlert(el.infResult, "error", "Could not reach /api/admin/inference/test.");
    } finally {
      el.infTestBtn.disabled = false;
    }
  }

  async function handleSaveInference(e) {
    e.preventDefault();
    el.infSaveBtn.disabled = true;
    setAlert(el.infResult, "", "");

    const payload = {
      mode: el.infMode.value === "llama" ? "llama" : "mock",
      api_type: el.infApiType.value === "completions" ? "completions" : "chat",
      base_url: el.infBaseUrl.value.trim(),
      model: el.infModel.value.trim() || "vimind-176m",
    };
    const key = el.infApiKey.value.trim();
    if (key) {
      payload.api_key = key;
    }

    try {
      const { resp, data } = await adminFetch("/api/admin/inference", {
        method: "PUT",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify(payload),
      });
      if (resp.status === 401 || resp.status === 403 || resp.status === 503) {
        writeToken("");
        showLockedView(authErrorMessage(resp.status, data));
        return;
      }
      if (!resp.ok) {
        setAlert(el.infResult, "error", data?.detail || `Failed to save config (HTTP ${resp.status}).`);
        return;
      }
      renderInferenceConfig(data?.config || {});
      setAlert(el.infResult, "online", "Inference configuration saved.");
      ui.showToast("Inference config saved.");
    } catch {
      setAlert(el.infResult, "error", "Could not reach /api/admin/inference.");
    } finally {
      el.infSaveBtn.disabled = false;
    }
  }

  function handleLogout() {
    writeToken("");
    el.tokenInput.value = "";
    setAlert(el.infResult, "", "");
    setAlert(el.trafficError, "", "");
    if (el.feedbackError) setAlert(el.feedbackError, "", "");
    showLockedView("");
    ui.showToast("Signed out of Admin Console.");
  }

  function bindEvents() {
    el.navChatBtn.addEventListener("click", () => setPanelOpen(false));
    el.navAdminBtn.addEventListener("click", () => setPanelOpen(true));
    el.topbarAdminBtn.addEventListener("click", () => setPanelOpen(!adminOpen));
    el.adminBackChatBtn.addEventListener("click", () => setPanelOpen(false));
    el.adminLogoutBtn.addEventListener("click", handleLogout);

    document.addEventListener("vimind:new-chat", () => {
      if (adminOpen) setPanelOpen(false);
    });

    el.authForm.addEventListener("submit", (e) => {
      e.preventDefault();
      unlockAndLoad(el.tokenInput.value);
    });

    el.infStartBtn.addEventListener("click", handleStartInference);
    el.infTestBtn.addEventListener("click", handleTestInference);
    el.infForm.addEventListener("submit", handleSaveInference);
    el.trafficDays.addEventListener("change", () => {
      loadTraffic();
      loadFeedback();
    });
    el.trafficRefreshBtn.addEventListener("click", loadTraffic);
    if (el.feedbackRating) el.feedbackRating.addEventListener("change", loadFeedback);
    if (el.feedbackRefreshBtn) el.feedbackRefreshBtn.addEventListener("click", loadFeedback);
    if (el.feedbackExportBtn) el.feedbackExportBtn.addEventListener("click", handleExportFeedback);
  }

  function init() {
    if (!el.adminPanel) return;
    bindEvents();
    if (location.hash === "#author") {
      document.getElementById("author-editor").open = true;
      setPanelOpen(true);
    }
  }

  init();
})();
