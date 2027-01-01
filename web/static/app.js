(() => {
  "use strict";

  const STORAGE_KEY = ViMindTheme.key;
  const MAX_MESSAGE_CHARS = 4000;
  const MAX_FEEDBACK_COMMENT_CHARS = 1000;
  const CHAR_COUNTER_THRESHOLD = 3200;
  const FEEDBACK_REASONS = [
    { id: "incorrect", labelKey: "feedbackReasonIncorrect" },
    { id: "unhelpful", labelKey: "feedbackReasonUnhelpful" },
    { id: "incomplete", labelKey: "feedbackReasonIncomplete" },
    { id: "off_topic", labelKey: "feedbackReasonOffTopic" },
    { id: "formatting", labelKey: "feedbackReasonFormatting" },
    { id: "other", labelKey: "feedbackReasonOther" },
  ];
  const API_BASE = String(window.VIMIND_API_BASE || "").replace(/\/+$/, "");
  const apiUrl = (path) => `${API_BASE}${path}`;

  const DEFAULT_SETTINGS = {
    theme: "light",
    lang: "en",
    temperature: 0.6,
    topP: 0.9,
    topK: 40,
    repetitionPenalty: 1.15,
    maxTokens: 256,
  };

  const DEFAULT_MODELS = [
    {
      id: "vimind-176m",
      name: "ViMind-176M",
      tag: "Continual",
      description: "176M parameter model (Math + Python + Replay)",
    },
    {
      id: "vimind-176m-pretrain",
      name: "ViMind-176M Base",
      tag: "Pretrain",
      description: "176M pretrained checkpoint (smollm-corpus)",
    },
  ];

  const I18N = {
    en: {
      sidebarAria: "Navigation sidebar",
      homeTitle: "Go to home",
      newChat: "New chat",
      chatNav: "Chat",
      adminConsole: "Admin Console",
      userView: "User View",
      settings: "Settings",
      userLabel: "User",
      adminLabel: "Admin",
      paramsTitle: "Settings & Sampling",
      openSettingsAria: "Open settings",
      sidebarToggleAria: "Open sidebar",
      themeToggleTitle: "Toggle light / dark theme",
      themeToggleAria: "Toggle light or dark theme",
      welcome: "What would you like to ask today?",
      selectModelAria: "Select model",
      inputAria: "Type a message for ViMind",
      inputPlaceholder: "Message ViMind…",
      sendTitle: "Send message",
      stopTitle: "Stop generating",
      chip1: "Explore ViMind",
      chip1Prompt: "Hi ViMind, what can you do?",
      chip2: "Write Python code",
      chip2Prompt: "Write a Python binary search function with a short explanation.",
      chip3: "Solve an equation",
      chip3Prompt: "Solve the linear equation 3x + 7 = 22 step by step.",
      settingsTitle: "Settings",
      settingsSubtitle: "Customize theme, language, and response parameters",
      closeAria: "Close",
      themeLabel: "Theme",
      themeDark: "Dark",
      themeLight: "Light",
      langLabel: "Language",
      resetDefaults: "Reset defaults",
      saveSettings: "Save settings",
      settingsResetToast: "Settings reset to defaults.",
      settingsSavedToast: "Settings saved!",
      newChatBtnShort: "New chat",
      copyBtn: "Copy",
      copiedBtn: "Copied",
      regenBtn: "Regenerate",
      stoppedNote: "*(Response stopped)*",
      messageTooLongToast: "Message is too long (max 4,000 characters).",
      requestFailedPrefix: "Unable to send request:",
      serverOfflineMsg: "Could not reach the server. Please try again later.",
      feedbackUpAria: "Good response",
      feedbackDownAria: "Bad response",
      feedbackPanelTitle: "What went wrong with this response? (optional)",
      feedbackReasonIncorrect: "Incorrect",
      feedbackReasonUnhelpful: "Unhelpful",
      feedbackReasonIncomplete: "Incomplete",
      feedbackReasonOffTopic: "Off-topic",
      feedbackReasonFormatting: "Formatting",
      feedbackReasonOther: "Other",
      feedbackCommentPlaceholder: "Add optional details…",
      feedbackSubmit: "Submit",
      feedbackCancel: "Close",
      feedbackSavedToast: "Feedback saved.",
      feedbackRemovedToast: "Feedback removed.",
      feedbackErrorToast: "Could not save feedback. Please try again.",
    },
    vi: {
      sidebarAria: "Sidebar điều hướng",
      homeTitle: "Về màn hình chính",
      newChat: "Tạo đoạn chat mới",
      chatNav: "Trò chuyện",
      adminConsole: "Quản trị",
      userView: "Giao diện người dùng",
      settings: "Cài đặt",
      userLabel: "Người dùng",
      adminLabel: "Quản trị viên",
      paramsTitle: "Cài đặt & Sampling",
      openSettingsAria: "Mở cài đặt",
      sidebarToggleAria: "Mở thanh bên",
      themeToggleTitle: "Chuyển giao diện Sáng / Tối",
      themeToggleAria: "Chuyển giao diện Sáng hoặc Tối",
      welcome: "Bạn muốn hỏi gì hôm nay?",
      selectModelAria: "Chọn mô hình",
      inputAria: "Nhập tin nhắn cho ViMind",
      inputPlaceholder: "Nhắn cho ViMind…",
      sendTitle: "Gửi tin nhắn",
      stopTitle: "Dừng tạo phản hồi",
      chip1: "Khám phá ViMind",
      chip1Prompt: "Chào ViMind, bạn có thể làm được những gì?",
      chip2: "Viết hàm Python",
      chip2Prompt: "Viết hàm Python Binary Search kèm giải thích ngắn gọn.",
      chip3: "Giải phương trình",
      chip3Prompt: "Giải phương trình bậc nhất 3x + 7 = 22 từng bước.",
      settingsTitle: "Cài đặt",
      settingsSubtitle: "Tùy chỉnh giao diện, ngôn ngữ và tham số phản hồi",
      closeAria: "Đóng",
      themeLabel: "Giao diện (Theme)",
      themeDark: "Tối (Dark)",
      themeLight: "Sáng (Light)",
      langLabel: "Ngôn ngữ (Language)",
      resetDefaults: "Khôi phục mặc định",
      saveSettings: "Lưu cài đặt",
      settingsResetToast: "Đã khôi phục cài đặt mặc định.",
      settingsSavedToast: "Đã lưu cài đặt!",
      newChatBtnShort: "Tạo chat mới",
      copyBtn: "Sao chép",
      copiedBtn: "Đã chép",
      regenBtn: "Tạo lại",
      stoppedNote: "*(Đã dừng phản hồi)*",
      messageTooLongToast: "Tin nhắn quá dài (tối đa 4.000 ký tự).",
      requestFailedPrefix: "Không thể gửi yêu cầu:",
      serverOfflineMsg: "Hiện chưa kết nối được tới máy chủ. Vui lòng thử lại sau.",
      feedbackUpAria: "Phản hồi tốt",
      feedbackDownAria: "Phản hồi chưa tốt",
      feedbackPanelTitle: "Phản hồi này có vấn đề gì? (tùy chọn)",
      feedbackReasonIncorrect: "Sai thông tin",
      feedbackReasonUnhelpful: "Chưa hữu ích",
      feedbackReasonIncomplete: "Chưa đầy đủ",
      feedbackReasonOffTopic: "Lạc đề",
      feedbackReasonFormatting: "Định dạng",
      feedbackReasonOther: "Khác",
      feedbackCommentPlaceholder: "Thêm chi tiết (tùy chọn)…",
      feedbackSubmit: "Gửi",
      feedbackCancel: "Đóng",
      feedbackSavedToast: "Đã lưu đánh giá.",
      feedbackRemovedToast: "Đã xóa đánh giá.",
      feedbackErrorToast: "Không thể lưu đánh giá. Vui lòng thử lại.",
    },
  };

  function createSessionId() {
    if (typeof crypto !== "undefined" && typeof crypto.randomUUID === "function") {
      return crypto.randomUUID();
    }
    return `s-${Date.now().toString(36)}-${Math.random().toString(36).slice(2, 10)}`;
  }

  let state = loadState();
  let models = [...DEFAULT_MODELS];
  let sessionId = createSessionId();
  let messages = [];
  let activeAbortController = null;
  let toastTimer = null;

  const el = {
    sidebar: document.getElementById("sidebar"),
    sidebarBackdrop: document.getElementById("sidebar-backdrop"),
    sidebarToggleBtn: document.getElementById("sidebar-toggle-btn"),
    brandHomeBtn: document.getElementById("brand-home-btn"),
    newChatBtn: document.getElementById("new-chat-btn"),
    openSettingsBtn: document.getElementById("open-settings-btn"),
    openParamsBtn: document.getElementById("open-params-btn"),
    themeToggleBtn: document.getElementById("theme-toggle-btn"),
    chatViewport: document.getElementById("chat-viewport"),
    welcomeView: document.getElementById("welcome-view"),
    messagesView: document.getElementById("messages-view"),
    suggestionChips: document.getElementById("suggestion-chips"),
    composerForm: document.getElementById("composer-form"),
    modelSelectorBtn: document.getElementById("model-selector-btn"),
    selectedModelLabel: document.getElementById("selected-model-label"),
    modelDropdown: document.getElementById("model-dropdown"),
    chatInput: document.getElementById("chat-input"),
    charCounter: document.getElementById("char-counter"),
    sendBtn: document.getElementById("send-btn"),
    settingsModal: document.getElementById("settings-modal"),
    settingTheme: document.getElementById("setting-theme"),
    settingLang: document.getElementById("setting-lang"),
    settingTemp: document.getElementById("setting-temp"),
    settingTopP: document.getElementById("setting-top-p"),
    settingTopK: document.getElementById("setting-top-k"),
    settingRepPenalty: document.getElementById("setting-rep-penalty"),
    settingMaxTokens: document.getElementById("setting-max-tokens"),
    valTemp: document.getElementById("val-temp"),
    valTopP: document.getElementById("val-top-p"),
    valTopK: document.getElementById("val-top-k"),
    valRepPenalty: document.getElementById("val-rep-penalty"),
    valMaxTokens: document.getElementById("val-max-tokens"),
    resetSettingsBtn: document.getElementById("reset-settings-btn"),
    saveSettingsBtn: document.getElementById("save-settings-btn"),
    toast: document.getElementById("toast"),
  };

  function sanitizeSettings(raw) {
    const src = raw && typeof raw === "object" ? raw : {};
    return {
      theme: src.theme === "dark" ? "dark" : "light",
      lang: src.lang === "vi" ? "vi" : "en",
      temperature: Number.isFinite(Number(src.temperature)) ? Number(src.temperature) : DEFAULT_SETTINGS.temperature,
      topP: Number.isFinite(Number(src.topP)) ? Number(src.topP) : DEFAULT_SETTINGS.topP,
      topK: Number.isFinite(Number(src.topK)) ? Number(src.topK) : DEFAULT_SETTINGS.topK,
      repetitionPenalty: Number.isFinite(Number(src.repetitionPenalty))
        ? Number(src.repetitionPenalty)
        : DEFAULT_SETTINGS.repetitionPenalty,
      maxTokens: Number.isFinite(Number(src.maxTokens))
        ? Math.min(768, Math.max(64, Number(src.maxTokens)))
        : DEFAULT_SETTINGS.maxTokens,
    };
  }

  function loadState() {
    try {
      const raw = localStorage.getItem(STORAGE_KEY);
      if (raw) {
        const parsed = JSON.parse(raw);
        const clean = {
          settings: sanitizeSettings(parsed?.settings),
          selectedModel: typeof parsed?.selectedModel === "string" && parsed.selectedModel ? parsed.selectedModel : "vimind-176m",
        };
        const hadLegacyKeys =
          parsed &&
          typeof parsed === "object" &&
          ("conversations" in parsed ||
            "activeChatId" in parsed ||
            "serverUrl" in parsed ||
            "apiKey" in parsed ||
            (parsed.settings && typeof parsed.settings === "object" && ("serverUrl" in parsed.settings || "apiKey" in parsed.settings)));
        if (hadLegacyKeys) {
          clean.settings.lang = "en";
          localStorage.setItem(STORAGE_KEY, JSON.stringify(clean));
        }
        return clean;
      }
    } catch {
      // Ignore storage errors and fall back to defaults
    }
    return {
      settings: { ...DEFAULT_SETTINGS },
      selectedModel: "vimind-176m",
    };
  }

  function saveState() {
    try {
      localStorage.setItem(
        STORAGE_KEY,
        JSON.stringify({
          settings: sanitizeSettings(state.settings),
          selectedModel: state.selectedModel,
        })
      );
    } catch {
      // Ignore storage quota errors
    }
  }

  function t(key) {
    const lang = state.settings.lang === "vi" ? "vi" : "en";
    return I18N[lang][key] || I18N.en[key] || key;
  }

  function showToast(msg) {
    el.toast.textContent = msg;
    el.toast.classList.remove("hidden");
    clearTimeout(toastTimer);
    toastTimer = setTimeout(() => {
      el.toast.classList.add("hidden");
    }, 2800);
  }

  function applyTheme(theme) {
    const normalized = theme === "light" ? "light" : "dark";
    document.documentElement.setAttribute("data-theme", normalized);
    state.settings.theme = normalized;
    el.settingTheme.value = normalized;
  }

  function applyLanguage() {
    const lang = state.settings.lang === "vi" ? "vi" : "en";
    document.documentElement.lang = lang;

    document.querySelectorAll("[data-i18n]").forEach((node) => {
      const key = node.getAttribute("data-i18n");
      if (key) node.textContent = t(key);
    });
    document.querySelectorAll("[data-i18n-title]").forEach((node) => {
      const key = node.getAttribute("data-i18n-title");
      if (key) node.setAttribute("title", t(key));
    });
    document.querySelectorAll("[data-i18n-aria-label]").forEach((node) => {
      const key = node.getAttribute("data-i18n-aria-label");
      if (key) node.setAttribute("aria-label", t(key));
    });
    el.suggestionChips.querySelectorAll("[data-prompt-key]").forEach((chip) => {
      const key = chip.getAttribute("data-prompt-key");
      if (key) chip.setAttribute("data-prompt", t(key));
    });

    el.chatInput.placeholder = t("inputPlaceholder");
    setStreamingUi(Boolean(activeAbortController));
    renderActiveChat();
  }

  function updateStatusIndicators() {
    const foundModel = models.find((m) => m.id === state.selectedModel);
    const labelName = foundModel ? foundModel.name : "ViMind-176M";
    el.selectedModelLabel.textContent = `Model: ${labelName}`;
  }

  function escapeHtml(str) {
    return String(str)
      .replace(/&/g, "&amp;")
      .replace(/</g, "&lt;")
      .replace(/>/g, "&gt;")
      .replace(/"/g, "&quot;")
      .replace(/'/g, "&#39;");
  }

  function formatInlineMarkdown(escapedLine) {
    let s = escapedLine;
    s = s.replace(/`([^`]+)`/g, '<code class="inline-code">$1</code>');
    s = s.replace(/\*\*([^*]+)\*\*/g, "<strong>$1</strong>");
    s = s.replace(/\*([^*]+)\*/g, "<em>$1</em>");
    return s;
  }

  function renderMarkdown(rawText) {
    const source = String(rawText || "");
    const segments = source.split(/```([a-zA-Z0-9_+-]*)\n?([\s\S]*?)```/g);
    let html = "";

    for (let i = 0; i < segments.length; i += 3) {
      const textPart = segments[i] || "";
      html += renderTextBlocks(textPart);

      if (i + 2 < segments.length) {
        const lang = escapeHtml(segments[i + 1] || "text");
        const code = escapeHtml(segments[i + 2].replace(/\n$/, ""));
        html +=
          `<div class="code-block">` +
          `<div class="code-block-header"><span>${lang}</span>` +
          `<button class="mini-btn copy-code-btn" type="button">${escapeHtml(t("copyBtn"))}</button></div>` +
          `<pre><code>${code}</code></pre></div>`;
      }
    }
    return html;
  }

  function renderTextBlocks(raw) {
    const lines = escapeHtml(raw).split("\n");
    let out = "";
    let listType = null;
    let paragraph = [];

    const flushParagraph = () => {
      if (paragraph.length) {
        out += `<p>${paragraph.map(formatInlineMarkdown).join("<br>")}</p>`;
        paragraph = [];
      }
    };

    const closeList = () => {
      if (listType) {
        out += `</${listType}>`;
        listType = null;
      }
    };

    for (const line of lines) {
      const trimmed = line.trim();
      if (!trimmed) {
        flushParagraph();
        closeList();
        continue;
      }

      const ulMatch = trimmed.match(/^[-*•]\s+(.*)$/);
      const olMatch = trimmed.match(/^\d+\.\s+(.*)$/);
      const quoteMatch = trimmed.match(/^&gt;\s?(.*)$/);

      if (ulMatch) {
        flushParagraph();
        if (listType !== "ul") {
          closeList();
          out += "<ul>";
          listType = "ul";
        }
        out += `<li>${formatInlineMarkdown(ulMatch[1])}</li>`;
      } else if (olMatch) {
        flushParagraph();
        if (listType !== "ol") {
          closeList();
          out += "<ol>";
          listType = "ol";
        }
        out += `<li>${formatInlineMarkdown(olMatch[1])}</li>`;
      } else if (quoteMatch) {
        flushParagraph();
        closeList();
        out += `<blockquote>${formatInlineMarkdown(quoteMatch[1])}</blockquote>`;
      } else {
        closeList();
        paragraph.push(trimmed);
      }
    }

    flushParagraph();
    closeList();
    return out;
  }

  function startNewChat() {
    if (activeAbortController) {
      activeAbortController.abort();
      activeAbortController = null;
      setStreamingUi(false);
    }
    sessionId = createSessionId();
    messages = [];
    renderActiveChat();
    closeMobileSidebar();
    document.dispatchEvent(new CustomEvent("vimind:new-chat"));
    el.chatInput.focus();
  }

  function renderActiveChat() {
    if (!messages.length) {
      el.welcomeView.classList.remove("hidden");
      el.messagesView.classList.add("hidden");
      el.suggestionChips.classList.remove("hidden");
      el.messagesView.innerHTML = "";
      return;
    }

    el.welcomeView.classList.add("hidden");
    el.messagesView.classList.remove("hidden");
    el.suggestionChips.classList.add("hidden");
    el.messagesView.innerHTML = "";

    messages.forEach((msg, idx) => {
      const isLast = idx === messages.length - 1;
      el.messagesView.appendChild(createMessageNode(msg, isLast));
    });

    scrollToBottom();
  }

  function createUserAvatarSvg() {
    return (
      `<span class="user-avatar" aria-hidden="true">` +
      `<svg viewBox="0 0 36 36" fill="none">` +
      `<circle cx="18" cy="18" r="18" fill="#E2E8F0"/>` +
      `<circle cx="18" cy="14" r="6" fill="#F1C27D"/>` +
      `<path d="M12 13c0-4 2.5-6.5 6-6.5s6 2.5 6 6.5c-1.5-2-4-2.5-6-2.5S13.5 11 12 13z" fill="#1E293B"/>` +
      `<path d="M7.5 31.5c1.8-5.2 5.7-7.5 10.5-7.5s8.7 2.3 10.5 7.5" fill="#3B82F6"/>` +
      `</svg></span>`
    );
  }

  function getFeedbackState(msg) {
    if (!msg.feedback || typeof msg.feedback !== "object") {
      msg.feedback = {
        rating: null,
        reason: null,
        comment: "",
        draftReason: null,
        draftComment: "",
        panelOpen: false,
        saving: false,
      };
    }
    return msg.feedback;
  }

  function rerenderMessageRow(msg) {
    const idx = messages.indexOf(msg);
    if (idx < 0) return;
    const existing = el.messagesView.children[idx];
    if (!existing) return;
    const next = createMessageNode(msg, idx === messages.length - 1);
    el.messagesView.replaceChild(next, existing);
  }

  function thumbsSvg(direction) {
    if (direction === "up") {
      return (
        `<svg width="14" height="14" viewBox="0 0 24 24" fill="none" stroke="currentColor" ` +
        `stroke-width="2" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true">` +
        `<path d="M7 10v12"/>` +
        `<path d="M15 5.88 14 10h5.83a2 2 0 0 1 1.92 2.56l-2.33 8A2 2 0 0 1 17.5 22H4a2 2 0 0 1-2-2v-8a2 2 0 0 1 2-2h2.76a2 2 0 0 0 1.79-1.11L12 2a3.13 3.13 0 0 1 3 3.88Z"/>` +
        `</svg>`
      );
    }
    return (
      `<svg width="14" height="14" viewBox="0 0 24 24" fill="none" stroke="currentColor" ` +
      `stroke-width="2" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true">` +
      `<path d="M17 14V2"/>` +
      `<path d="M9 18.12 10 14H4.17a2 2 0 0 1-1.92-2.56l2.33-8A2 2 0 0 1 6.5 2H20a2 2 0 0 1 2 2v8a2 2 0 0 1-2 2h-2.76a2 2 0 0 0-1.79 1.11L12 22a3.13 3.13 0 0 1-3-3.88Z"/>` +
      `</svg>`
    );
  }

  async function handleFeedbackToggle(msg, targetRating) {
    const msgId = msg.meta?.message_id;
    if (!msgId) return;
    const sid = msg.meta?.session_id || sessionId;
    const fb = getFeedbackState(msg);
    if (fb.saving) return;

    const prev = { ...fb };
    fb.saving = true;
    rerenderMessageRow(msg);

    try {
      if (fb.rating === targetRating) {
        const resp = await fetch(
          apiUrl(`/api/feedback/${encodeURIComponent(msgId)}?session_id=${encodeURIComponent(sid)}`),
          { method: "DELETE" }
        );
        if (!resp.ok) throw new Error(`HTTP ${resp.status}`);
        fb.rating = null;
        fb.reason = null;
        fb.comment = "";
        fb.draftReason = null;
        fb.draftComment = "";
        fb.panelOpen = false;
        showToast(t("feedbackRemovedToast"));
      } else {
        const resp = await fetch(apiUrl("/api/feedback"), {
          method: "PUT",
          headers: { "Content-Type": "application/json" },
          body: JSON.stringify({
            message_id: msgId,
            session_id: sid,
            rating: targetRating,
            reason: null,
            comment: null,
          }),
        });
        if (!resp.ok) throw new Error(`HTTP ${resp.status}`);
        const data = await resp.json();
        const saved = data?.feedback;
        fb.rating = saved?.rating === -1 ? -1 : 1;
        fb.reason = saved?.reason || null;
        fb.comment = saved?.comment || "";
        fb.draftReason = fb.reason;
        fb.draftComment = fb.comment;
        fb.panelOpen = fb.rating === -1;
        showToast(t("feedbackSavedToast"));
      }
    } catch {
      Object.assign(fb, prev);
      showToast(t("feedbackErrorToast"));
    } finally {
      fb.saving = false;
      rerenderMessageRow(msg);
    }
  }

  async function handleFeedbackSubmit(msg) {
    const msgId = msg.meta?.message_id;
    if (!msgId) return;
    const sid = msg.meta?.session_id || sessionId;
    const fb = getFeedbackState(msg);
    if (fb.saving) return;

    const cleanComment = String(fb.draftComment || "").trim().slice(0, MAX_FEEDBACK_COMMENT_CHARS);
    fb.saving = true;
    rerenderMessageRow(msg);

    try {
      const resp = await fetch(apiUrl("/api/feedback"), {
        method: "PUT",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({
          message_id: msgId,
          session_id: sid,
          rating: -1,
          reason: fb.draftReason || null,
          comment: cleanComment || null,
        }),
      });
      if (!resp.ok) throw new Error(`HTTP ${resp.status}`);
      const data = await resp.json();
      const saved = data?.feedback;
      fb.rating = -1;
      fb.reason = saved?.reason || null;
      fb.comment = saved?.comment || "";
      fb.draftReason = fb.reason;
      fb.draftComment = fb.comment;
      fb.panelOpen = false;
      showToast(t("feedbackSavedToast"));
    } catch {
      showToast(t("feedbackErrorToast"));
    } finally {
      fb.saving = false;
      rerenderMessageRow(msg);
    }
  }

  function createFeedbackPanel(msg) {
    const fb = getFeedbackState(msg);
    const panel = document.createElement("div");
    panel.className = "feedback-panel";

    const title = document.createElement("div");
    title.className = "feedback-panel-title";
    title.textContent = t("feedbackPanelTitle");
    panel.appendChild(title);

    const reasonsWrap = document.createElement("div");
    reasonsWrap.className = "feedback-reasons";
    FEEDBACK_REASONS.forEach((reason) => {
      const chip = document.createElement("button");
      chip.type = "button";
      chip.className = `feedback-reason-chip${fb.draftReason === reason.id ? " selected" : ""}`;
      chip.dataset.reason = reason.id;
      chip.textContent = t(reason.labelKey);
      chip.setAttribute("aria-pressed", String(fb.draftReason === reason.id));
      chip.disabled = fb.saving;
      chip.addEventListener("click", () => {
        fb.draftReason = fb.draftReason === reason.id ? null : reason.id;
        reasonsWrap.querySelectorAll(".feedback-reason-chip").forEach((node) => {
          const isSelected = node.dataset.reason === fb.draftReason;
          node.classList.toggle("selected", isSelected);
          node.setAttribute("aria-pressed", String(isSelected));
        });
      });
      reasonsWrap.appendChild(chip);
    });
    panel.appendChild(reasonsWrap);

    const textarea = document.createElement("textarea");
    textarea.className = "feedback-comment-input";
    textarea.rows = 2;
    textarea.maxLength = MAX_FEEDBACK_COMMENT_CHARS;
    textarea.placeholder = t("feedbackCommentPlaceholder");
    textarea.value = fb.draftComment || "";
    textarea.disabled = fb.saving;
    textarea.addEventListener("input", () => {
      fb.draftComment = textarea.value;
    });
    panel.appendChild(textarea);

    const actions = document.createElement("div");
    actions.className = "feedback-panel-actions";

    const cancelBtn = document.createElement("button");
    cancelBtn.type = "button";
    cancelBtn.className = "btn-secondary";
    cancelBtn.textContent = t("feedbackCancel");
    cancelBtn.disabled = fb.saving;
    cancelBtn.addEventListener("click", () => {
      fb.draftReason = fb.reason;
      fb.draftComment = fb.comment;
      fb.panelOpen = false;
      rerenderMessageRow(msg);
    });

    const submitBtn = document.createElement("button");
    submitBtn.type = "button";
    submitBtn.className = "btn-primary";
    submitBtn.textContent = t("feedbackSubmit");
    submitBtn.disabled = fb.saving;
    submitBtn.addEventListener("click", () => handleFeedbackSubmit(msg));

    actions.appendChild(cancelBtn);
    actions.appendChild(submitBtn);
    panel.appendChild(actions);

    return panel;
  }

  function createMessageNode(msg, isLast) {
    const row = document.createElement("div");
    row.className = `msg-row ${msg.role}`;

    if (msg.role === "user") {
      row.innerHTML =
        `<div class="msg-user-header">` +
        `<span class="msg-author">${escapeHtml(t("userLabel"))}</span>` +
        createUserAvatarSvg() +
        `</div>` +
        `<div class="msg-user-bubble">${escapeHtml(msg.content)}</div>`;
      return row;
    }

    const bodyHtml = renderMarkdown(msg.content) + (msg.streaming ? '<span class="typing-cursor"></span>' : "");

    row.innerHTML =
      `<div class="msg-assistant-header">` +
      `<span class="assistant-avatar"><img src="/assets/icon.png" alt="ViMind" /></span>` +
      `<span class="msg-author">ViMind</span>` +
      `</div>` +
      `<div class="msg-assistant-body">${bodyHtml}</div>`;

    if (!msg.streaming) {
      const actionsBar = document.createElement("div");
      actionsBar.className = "msg-actions-bar";

      if (isLast) {
        const newBtn = document.createElement("button");
        newBtn.className = "msg-pill-btn";
        newBtn.type = "button";
        newBtn.textContent = t("newChatBtnShort");
        newBtn.addEventListener("click", startNewChat);
        actionsBar.appendChild(newBtn);
      }

      const copyBtn = document.createElement("button");
      copyBtn.className = "msg-icon-action";
      copyBtn.type = "button";
      copyBtn.textContent = t("copyBtn");
      copyBtn.addEventListener("click", () => {
        navigator.clipboard?.writeText(msg.content).then(() => {
          copyBtn.textContent = t("copiedBtn");
          setTimeout(() => {
            copyBtn.textContent = t("copyBtn");
          }, 1500);
        });
      });
      actionsBar.appendChild(copyBtn);

      if (isLast) {
        const regenBtn = document.createElement("button");
        regenBtn.className = "msg-icon-action";
        regenBtn.type = "button";
        regenBtn.textContent = t("regenBtn");
        regenBtn.addEventListener("click", regenerateLastTurn);
        actionsBar.appendChild(regenBtn);
      }

      if (msg.meta?.message_id) {
        const fb = getFeedbackState(msg);

        const upBtn = document.createElement("button");
        upBtn.type = "button";
        upBtn.className = `msg-icon-action feedback-btn${fb.rating === 1 ? " active-up" : ""}`;
        upBtn.setAttribute("data-feedback", "up");
        upBtn.setAttribute("aria-label", t("feedbackUpAria"));
        upBtn.setAttribute("title", t("feedbackUpAria"));
        upBtn.setAttribute("aria-pressed", String(fb.rating === 1));
        upBtn.disabled = fb.saving;
        upBtn.innerHTML = thumbsSvg("up");
        upBtn.addEventListener("click", () => handleFeedbackToggle(msg, 1));
        actionsBar.appendChild(upBtn);

        const downBtn = document.createElement("button");
        downBtn.type = "button";
        downBtn.className = `msg-icon-action feedback-btn${fb.rating === -1 ? " active-down" : ""}`;
        downBtn.setAttribute("data-feedback", "down");
        downBtn.setAttribute("aria-label", t("feedbackDownAria"));
        downBtn.setAttribute("title", t("feedbackDownAria"));
        downBtn.setAttribute("aria-pressed", String(fb.rating === -1));
        downBtn.disabled = fb.saving;
        downBtn.innerHTML = thumbsSvg("down");
        downBtn.addEventListener("click", () => handleFeedbackToggle(msg, -1));
        actionsBar.appendChild(downBtn);
      }

      if (msg.meta?.tok_per_sec) {
        const tel = document.createElement("span");
        tel.className = "msg-telemetry";
        tel.textContent = `${msg.meta.tok_per_sec} tok/s · ${msg.meta.tokens} tok`;
        actionsBar.appendChild(tel);
      }

      row.appendChild(actionsBar);

      if (msg.meta?.message_id && getFeedbackState(msg).panelOpen) {
        row.appendChild(createFeedbackPanel(msg));
      }
    }

    row.querySelectorAll(".copy-code-btn").forEach((btn) => {
      btn.addEventListener("click", () => {
        const codeEl = btn.closest(".code-block")?.querySelector("code");
        if (codeEl) {
          navigator.clipboard?.writeText(codeEl.textContent || "");
          btn.textContent = t("copiedBtn");
          setTimeout(() => {
            btn.textContent = t("copyBtn");
          }, 1400);
        }
      });
    });

    return row;
  }

  function scrollToBottom() {
    el.chatViewport.scrollTop = el.chatViewport.scrollHeight;
  }

  function renderModelDropdown() {
    el.modelDropdown.innerHTML = "";
    models.forEach((m) => {
      const opt = document.createElement("button");
      opt.type = "button";
      opt.className = `model-option${m.id === state.selectedModel ? " selected" : ""}`;
      opt.innerHTML =
        `<div class="model-option-top">` +
        `<span>${escapeHtml(m.name)}</span>` +
        `<span class="model-option-tag">${escapeHtml(m.tag)}</span>` +
        `</div>` +
        `<div class="model-option-desc">${escapeHtml(m.description)}</div>`;
      opt.addEventListener("click", () => {
        state.selectedModel = m.id;
        saveState();
        updateStatusIndicators();
        renderModelDropdown();
        el.modelDropdown.classList.add("hidden");
        el.modelSelectorBtn.setAttribute("aria-expanded", "false");
      });
      el.modelDropdown.appendChild(opt);
    });
  }

  function autoResizeInput() {
    el.chatInput.style.height = "auto";
    el.chatInput.style.height = `${Math.min(el.chatInput.scrollHeight, 160)}px`;
    updateCharCounter();
    updateSendButtonState();
  }

  function updateCharCounter() {
    if (!el.charCounter) return;
    const len = el.chatInput.value.length;
    if (len < CHAR_COUNTER_THRESHOLD) {
      el.charCounter.classList.add("hidden");
      el.charCounter.classList.remove("near-limit", "at-limit");
      el.charCounter.textContent = "";
      return;
    }
    el.charCounter.textContent = `${len.toLocaleString("en-US")}/${MAX_MESSAGE_CHARS.toLocaleString("en-US")}`;
    el.charCounter.classList.remove("hidden");
    el.charCounter.classList.toggle("near-limit", len >= 3600 && len < MAX_MESSAGE_CHARS);
    el.charCounter.classList.toggle("at-limit", len >= MAX_MESSAGE_CHARS);
  }

  function updateSendButtonState() {
    if (activeAbortController) {
      el.sendBtn.disabled = false;
      return;
    }
    el.sendBtn.disabled = !el.chatInput.value.trim();
  }

  function setStreamingUi(isStreaming) {
    const sendIcon = el.sendBtn.querySelector(".icon-send");
    const stopIcon = el.sendBtn.querySelector(".icon-stop");
    el.sendBtn.classList.toggle("streaming", isStreaming);
    sendIcon.classList.toggle("hidden", isStreaming);
    stopIcon.classList.toggle("hidden", !isStreaming);
    const label = isStreaming ? t("stopTitle") : t("sendTitle");
    el.sendBtn.title = label;
    el.sendBtn.setAttribute("aria-label", label);
    updateSendButtonState();
  }

  async function sendMessage(rawPrompt) {
    if (activeAbortController) return;
    const content = (rawPrompt ?? el.chatInput.value).trim();
    if (!content) return;
    if (content.length > MAX_MESSAGE_CHARS) {
      showToast(t("messageTooLongToast"));
      return;
    }

    el.chatInput.value = "";
    autoResizeInput();

    messages.push({ role: "user", content });
    const assistantMsg = { role: "assistant", content: "", streaming: true };
    messages.push(assistantMsg);

    renderActiveChat();
    await streamAssistantReply(messages, sessionId, assistantMsg);
  }

  async function regenerateLastTurn() {
    if (activeAbortController || !messages.length) return;

    if (messages[messages.length - 1].role === "assistant") {
      messages.pop();
    }
    const assistantMsg = { role: "assistant", content: "", streaming: true };
    messages.push(assistantMsg);
    renderActiveChat();
    await streamAssistantReply(messages, sessionId, assistantMsg);
  }

  async function streamAssistantReply(activeMessages, activeSessionId, assistantMsg) {
    const controller = new AbortController();
    activeAbortController = controller;
    setStreamingUi(true);

    const historyPayload = activeMessages
      .slice(0, -1)
      .map((m) => ({ role: m.role, content: m.content }));

    const reqBody = {
      messages: historyPayload,
      model: state.selectedModel,
      session_id: activeSessionId,
      temperature: Number(state.settings.temperature),
      top_p: Number(state.settings.topP),
      top_k: Number(state.settings.topK),
      repetition_penalty: Number(state.settings.repetitionPenalty),
      max_tokens: Number(state.settings.maxTokens),
    };

    try {
      const resp = await fetch(apiUrl("/api/chat/completions"), {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        signal: controller.signal,
        body: JSON.stringify(reqBody),
      });

      if (!resp.ok || !resp.body) {
        let detail = `HTTP ${resp.status}`;
        try {
          const errJson = await resp.json();
          if (errJson?.detail) detail = errJson.detail;
        } catch {
          // Keep HTTP status fallback
        }
        throw new Error(detail);
      }

      const reader = resp.body.getReader();
      const decoder = new TextDecoder("utf-8");
      let buffer = "";

      while (true) {
        const { done, value } = await reader.read();
        if (done) break;
        if (messages !== activeMessages) break;
        buffer += decoder.decode(value, { stream: true });

        const parts = buffer.split("\n\n");
        buffer = parts.pop() || "";

        for (const part of parts) {
          const line = part.trim();
          if (!line.startsWith("data:")) continue;
          const payloadStr = line.slice(5).trim();
          if (payloadStr === "[DONE]") continue;

          try {
            const payload = JSON.parse(payloadStr);
            if (payload.type === "delta" && payload.content) {
              assistantMsg.content += payload.content;
              updateStreamingMessageDom(assistantMsg);
            } else if (payload.type === "meta") {
              assistantMsg.meta = payload;
            } else if (payload.type === "error") {
              assistantMsg.content += `\n\n> ⚠️ ${payload.message}`;
            }
          } catch {
            // Skip malformed SSE line
          }
        }
      }
    } catch (err) {
      if (err.name === "AbortError") {
        if (!assistantMsg.content) {
          assistantMsg.content = t("stoppedNote");
        }
      } else {
        assistantMsg.content = err?.message
          ? `${t("requestFailedPrefix")} ${err.message}`
          : t("serverOfflineMsg");
      }
    } finally {
      assistantMsg.streaming = false;
      if (activeAbortController === controller) {
        activeAbortController = null;
        setStreamingUi(false);
      }
      if (messages === activeMessages) {
        renderActiveChat();
      }
    }
  }

  function updateStreamingMessageDom(assistantMsg) {
    const lastRow = el.messagesView.lastElementChild;
    const bodyEl = lastRow?.querySelector(".msg-assistant-body");
    if (bodyEl) {
      bodyEl.innerHTML = renderMarkdown(assistantMsg.content) + '<span class="typing-cursor"></span>';
      scrollToBottom();
    }
  }

  function openModal(modalEl) {
    modalEl.classList.remove("hidden");
  }

  function closeModal(modalEl) {
    modalEl.classList.add("hidden");
  }

  function openSettingsModal() {
    el.settingTheme.value = state.settings.theme;
    el.settingLang.value = state.settings.lang;
    el.settingTemp.value = state.settings.temperature;
    el.settingTopP.value = state.settings.topP;
    el.settingTopK.value = state.settings.topK;
    el.settingRepPenalty.value = state.settings.repetitionPenalty;
    el.settingMaxTokens.value = state.settings.maxTokens;
    syncSliderLabels();
    openModal(el.settingsModal);
  }

  function syncSliderLabels() {
    el.valTemp.textContent = el.settingTemp.value;
    el.valTopP.textContent = el.settingTopP.value;
    el.valTopK.textContent = el.settingTopK.value;
    el.valRepPenalty.textContent = el.settingRepPenalty.value;
    el.valMaxTokens.textContent = el.settingMaxTokens.value;
  }

  function closeMobileSidebar() {
    el.sidebar.classList.remove("open");
    el.sidebarBackdrop.classList.remove("open");
  }

  async function loadBackendMeta() {
    try {
      const mRes = await fetch(apiUrl("/api/models"));
      if (mRes.ok) {
        const mJson = await mRes.json();
        if (Array.isArray(mJson.models) && mJson.models.length) {
          models = mJson.models;
        }
      }
    } catch {
      // Keep default model list when backend is unavailable
    }
    if (!models.some((m) => m.id === state.selectedModel) && models.length) {
      state.selectedModel = models[0].id;
    }
    updateStatusIndicators();
    renderModelDropdown();
  }

  function bindEvents() {
    el.sidebarToggleBtn.addEventListener("click", () => {
      el.sidebar.classList.add("open");
      el.sidebarBackdrop.classList.add("open");
    });

    el.sidebarBackdrop.addEventListener("click", closeMobileSidebar);
    el.brandHomeBtn.addEventListener("click", startNewChat);
    el.newChatBtn.addEventListener("click", startNewChat);

    el.themeToggleBtn.addEventListener("click", () => {
      applyTheme(ViMindTheme.toggle());
    });

    el.openSettingsBtn.addEventListener("click", () => {
      closeMobileSidebar();
      openSettingsModal();
    });
    el.openParamsBtn.addEventListener("click", () => {
      closeMobileSidebar();
      openSettingsModal();
    });

    document.querySelectorAll("[data-close-modal]").forEach((btn) => {
      btn.addEventListener("click", () => {
        const id = btn.getAttribute("data-close-modal");
        const target = id ? document.getElementById(id) : null;
        if (target) closeModal(target);
      });
    });

    el.settingsModal.addEventListener("click", (e) => {
      if (e.target === el.settingsModal) closeModal(el.settingsModal);
    });

    el.suggestionChips.querySelectorAll(".suggestion-chip").forEach((chip) => {
      chip.addEventListener("click", () => {
        const prompt = chip.getAttribute("data-prompt");
        if (prompt) sendMessage(prompt);
      });
    });

    el.modelSelectorBtn.addEventListener("click", (e) => {
      e.stopPropagation();
      const willOpen = el.modelDropdown.classList.contains("hidden");
      el.modelDropdown.classList.toggle("hidden", !willOpen);
      el.modelSelectorBtn.setAttribute("aria-expanded", String(willOpen));
    });

    document.addEventListener("click", (e) => {
      if (!el.modelDropdown.contains(e.target) && !el.modelSelectorBtn.contains(e.target)) {
        el.modelDropdown.classList.add("hidden");
        el.modelSelectorBtn.setAttribute("aria-expanded", "false");
      }
    });

    el.chatInput.addEventListener("input", autoResizeInput);
    el.chatInput.addEventListener("keydown", (e) => {
      if (e.key === "Enter" && !e.shiftKey) {
        e.preventDefault();
        if (!el.sendBtn.disabled && !activeAbortController) {
          sendMessage();
        }
      }
    });

    el.composerForm.addEventListener("submit", (e) => {
      e.preventDefault();
      if (activeAbortController) {
        activeAbortController.abort();
      } else {
        sendMessage();
      }
    });

    [el.settingTemp, el.settingTopP, el.settingTopK, el.settingRepPenalty, el.settingMaxTokens].forEach((input) => {
      input.addEventListener("input", syncSliderLabels);
    });

    el.resetSettingsBtn.addEventListener("click", () => {
      state.settings = { ...DEFAULT_SETTINGS };
      applyTheme(state.settings.theme);
      applyLanguage();
      updateStatusIndicators();
      saveState();
      openSettingsModal();
      showToast(t("settingsResetToast"));
    });

    el.saveSettingsBtn.addEventListener("click", () => {
      state.settings = sanitizeSettings({
        theme: el.settingTheme.value,
        lang: el.settingLang.value,
        temperature: el.settingTemp.value,
        topP: el.settingTopP.value,
        topK: el.settingTopK.value,
        repetitionPenalty: el.settingRepPenalty.value,
        maxTokens: el.settingMaxTokens.value,
      });

      applyTheme(state.settings.theme);
      applyLanguage();
      updateStatusIndicators();
      saveState();
      closeModal(el.settingsModal);
      showToast(t("settingsSavedToast"));
    });
  }

  function drawWelcomeWave() {
    const wave = document.querySelector(".hero-wave");
    if (!wave) return;
    const reducedMotion = matchMedia("(prefers-reduced-motion: reduce)");
    let visible = false;
    function updateMotion() {
      if (visible && !reducedMotion.matches) wave.unpauseAnimations();
      else wave.pauseAnimations();
    }

    for (let i = 0; i < 22; i++) {
      const line = document.createElementNS(wave.namespaceURI, "path");
      line.setAttribute("stroke", i === 11 ? "var(--accent)" : "currentColor");
      const frames = Array.from({ length: 25 }, (_, frame) => {
        const phase = frame * Math.PI / 12 + i * 0.12;
        const left = 55 - i + 12 * Math.sin(phase);
        const middle = 15 + i * 3 + 15 * Math.cos(phase);
        const right = 130 - i * 5 + 18 * Math.sin(phase - 2);
        return `M0 60 Q90 ${65 + i + 8 * Math.sin(phase)} 180 ${left} T320 ${middle} S460 ${right} 520 60 T640 60`;
      });
      line.setAttribute("d", frames[0]);
      const motion = document.createElementNS(wave.namespaceURI, "animate");
      motion.setAttribute("attributeName", "d");
      motion.setAttribute("values", frames.join(";"));
      motion.setAttribute("dur", "9s");
      motion.setAttribute("repeatCount", "indefinite");
      line.append(motion);
      wave.append(line);
    }
    reducedMotion.addEventListener("change", updateMotion);
    new IntersectionObserver(([entry]) => {
      visible = entry.isIntersecting;
      updateMotion();
    }).observe(wave);
    updateMotion();
  }

  async function loadGitHubStars() {
    const link = document.querySelector(".github-stars");
    if (!link) return;
    try {
      const response = await fetch(`https://api.github.com/repos${link.pathname}`);
      if (!response.ok) return;
      const { stargazers_count: stars } = await response.json();
      if (!Number.isInteger(stars) || stars < 0) return;
      const count = link.querySelector("span");
      count.textContent = `★ ${stars.toLocaleString()}`;
      count.hidden = false;
    } catch {
      // The repository link still works when GitHub is unreachable.
    }
  }

  function init() {
    window.ViMindUI = {
      apiUrl,
      showToast,
      closeMobileSidebar,
    };
    ViMindTheme.watch(theme => {
      if (theme !== state.settings.theme) applyTheme(theme);
    });
    drawWelcomeWave();
    applyTheme(state.settings.theme);
    bindEvents();
    applyLanguage();
    updateCharCounter();
    updateStatusIndicators();
    renderModelDropdown();
    loadBackendMeta();
    loadGitHubStars();
  }

  init();
})();
