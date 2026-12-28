(() => {
  "use strict";

  const STORAGE_KEY = "vimind_chat_state_v1";
  const API_BASE = String(window.VIMIND_API_BASE || "").replace(/\/+$/, "");
  const apiUrl = (path) => `${API_BASE}${path}`;

  const DEFAULT_SETTINGS = {
    theme: "dark",
    lang: "vi",
    serverUrl: "",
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
    vi: {
      newChat: "Tạo đoạn chat mới",
      recentChats: "Lịch sử hội thoại",
      settings: "Cài đặt",
      welcome: "Bạn muốn hỏi gì hôm nay?",
      chip1: "Khám phá ViMind",
      chip2: "Viết hàm Python",
      chip3: "Giải phương trình",
      inputPlaceholder: "Nhắn cho ViMind…",
      settingsTitle: "Cài đặt",
      settingsSubtitle: "Tùy chỉnh giao diện, ngôn ngữ và tham số phản hồi",
      newChatBtnShort: "Tạo chat mới",
      copyBtn: "Sao chép",
      copiedBtn: "Đã chép",
      regenBtn: "Tạo lại",
      historyEmpty: "Chưa có hội thoại nào.\nHãy gửi tin nhắn để bắt đầu.",
    },
    en: {
      newChat: "New chat",
      recentChats: "Recent chats",
      settings: "Settings",
      welcome: "What would you like to ask today?",
      chip1: "Explore ViMind",
      chip2: "Write Python code",
      chip3: "Solve an equation",
      inputPlaceholder: "Message ViMind…",
      settingsTitle: "Settings",
      settingsSubtitle: "Customize theme, language and response parameters",
      newChatBtnShort: "New chat",
      copyBtn: "Copy",
      copiedBtn: "Copied",
      regenBtn: "Regenerate",
      historyEmpty: "No conversations yet.\nSend a message to start.",
    },
  };

  function createSampleConversation() {
    return {
      id: "sample-intro",
      title: "Giới thiệu ViMind",
      updatedAt: Date.now() - 60000,
      messages: [
        {
          role: "user",
          content: "Chào ViMind, bạn có thể làm được những gì?",
        },
        {
          role: "assistant",
          content:
            "Chào bạn! Tôi là **ViMind** (`176M parameters`), mô hình ngôn ngữ nhỏ được huấn luyện từ đầu cho tiếng Việt và tiếng Anh.\n\n" +
            "Tôi có thể hỗ trợ bạn:\n" +
            "- Trả lời câu hỏi và giải thích kiến thức ngắn gọn.\n" +
            "- Viết, sửa lỗi và giải thích mã nguồn Python.\n" +
            "- Giải các bài toán đại số từng bước.\n\n" +
            "Hãy gửi câu hỏi của bạn để bắt đầu nhé!",
        },
      ],
    };
  }

  let state = loadState();
  let models = [...DEFAULT_MODELS];
  let activeAbortController = null;
  let sessionServerApiKey = "";
  let pendingAttachment = null;
  let recognition = null;
  let isRecording = false;
  let toastTimer = null;

  // DOM References
  const el = {
    sidebar: document.getElementById("sidebar"),
    sidebarBackdrop: document.getElementById("sidebar-backdrop"),
    sidebarToggleBtn: document.getElementById("sidebar-toggle-btn"),
    brandHomeBtn: document.getElementById("brand-home-btn"),
    newChatBtn: document.getElementById("new-chat-btn"),
    chatHistoryList: document.getElementById("chat-history-list"),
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
    attachmentBadge: document.getElementById("attachment-badge"),
    attachmentName: document.getElementById("attachment-name"),
    removeAttachmentBtn: document.getElementById("remove-attachment-btn"),
    chatInput: document.getElementById("chat-input"),
    fileInput: document.getElementById("file-input"),
    attachBtn: document.getElementById("attach-btn"),
    micBtn: document.getElementById("mic-btn"),
    sendBtn: document.getElementById("send-btn"),
    settingsModal: document.getElementById("settings-modal"),
    settingTheme: document.getElementById("setting-theme"),
    settingLang: document.getElementById("setting-lang"),
    settingServerUrl: document.getElementById("setting-server-url"),
    settingServerApiKey: document.getElementById("setting-server-api-key"),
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

  function loadState() {
    try {
      const raw = localStorage.getItem(STORAGE_KEY);
      if (raw) {
        const parsed = JSON.parse(raw);
        return {
          settings: { ...DEFAULT_SETTINGS, ...(parsed.settings || {}) },
          selectedModel: parsed.selectedModel || "vimind-176m",
          activeChatId: parsed.activeChatId ?? null,
          conversations: Array.isArray(parsed.conversations) ? parsed.conversations : [createSampleConversation()],
        };
      }
    } catch {
      // Ignore storage errors and fall back to defaults
    }
    return {
      settings: { ...DEFAULT_SETTINGS },
      selectedModel: "vimind-176m",
      activeChatId: null,
      conversations: [createSampleConversation()],
    };
  }

  function saveState() {
    try {
      localStorage.setItem(STORAGE_KEY, JSON.stringify(state));
    } catch {
      // Ignore storage quota errors
    }
  }

  function t(key) {
    const lang = state.settings.lang === "en" ? "en" : "vi";
    return I18N[lang][key] || I18N.vi[key] || key;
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
  }

  function applyLanguage() {
    document.documentElement.lang = state.settings.lang === "en" ? "en" : "vi";
    document.querySelectorAll("[data-i18n]").forEach((node) => {
      const key = node.getAttribute("data-i18n");
      if (key) {
        node.textContent = t(key);
      }
    });
    el.chatInput.placeholder = t("inputPlaceholder");
    renderHistory();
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

  function getActiveConversation() {
    if (!state.activeChatId) return null;
    return state.conversations.find((c) => c.id === state.activeChatId) || null;
  }

  function renderHistory() {
    el.chatHistoryList.innerHTML = "";
    if (!state.conversations.length) {
      const empty = document.createElement("div");
      empty.className = "history-empty";
      empty.textContent = t("historyEmpty");
      el.chatHistoryList.appendChild(empty);
      return;
    }

    const sorted = [...state.conversations].sort((a, b) => (b.updatedAt || 0) - (a.updatedAt || 0));
    for (const conv of sorted) {
      const item = document.createElement("div");
      item.className = `history-item${conv.id === state.activeChatId ? " active" : ""}`;
      item.setAttribute("role", "button");
      item.tabIndex = 0;

      const titleSpan = document.createElement("span");
      titleSpan.className = "history-item-title";
      titleSpan.textContent = conv.title || "New Chat";

      const delBtn = document.createElement("button");
      delBtn.className = "history-delete-btn";
      delBtn.type = "button";
      delBtn.title = "Xóa hội thoại";
      delBtn.innerHTML = "&times;";
      delBtn.addEventListener("click", (e) => {
        e.stopPropagation();
        deleteConversation(conv.id);
      });

      item.appendChild(titleSpan);
      item.appendChild(delBtn);

      const selectHandler = () => {
        if (activeAbortController) return;
        state.activeChatId = conv.id;
        saveState();
        renderHistory();
        renderActiveChat();
        closeMobileSidebar();
      };

      item.addEventListener("click", selectHandler);
      item.addEventListener("keydown", (e) => {
        if (e.key === "Enter" || e.key === " ") {
          e.preventDefault();
          selectHandler();
        }
      });

      el.chatHistoryList.appendChild(item);
    }
  }

  function deleteConversation(id) {
    if (activeAbortController) {
      activeAbortController.abort();
      activeAbortController = null;
      setStreamingUi(false);
    }
    state.conversations = state.conversations.filter((c) => c.id !== id);
    if (state.activeChatId === id) {
      state.activeChatId = null;
    }
    saveState();
    renderHistory();
    renderActiveChat();
  }

  function startNewChat() {
    if (activeAbortController) {
      activeAbortController.abort();
      activeAbortController = null;
      setStreamingUi(false);
    }
    state.activeChatId = null;
    saveState();
    renderHistory();
    renderActiveChat();
    closeMobileSidebar();
    el.chatInput.focus();
  }

  function renderActiveChat() {
    const conv = getActiveConversation();
    if (!conv || !conv.messages.length) {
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

    conv.messages.forEach((msg, idx) => {
      const isLast = idx === conv.messages.length - 1;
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

  function createMessageNode(msg, isLast) {
    const row = document.createElement("div");
    row.className = `msg-row ${msg.role}`;

    if (msg.role === "user") {
      row.innerHTML =
        `<div class="msg-user-header">` +
        `<span class="msg-author">User</span>` +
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

      if (msg.meta?.tok_per_sec) {
        const tel = document.createElement("span");
        tel.className = "msg-telemetry";
        tel.textContent = `${msg.meta.tok_per_sec} tok/s · ${msg.meta.tokens} tok`;
        actionsBar.appendChild(tel);
      }

      row.appendChild(actionsBar);
    }

    // Bind code block copy buttons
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
    updateSendButtonState();
  }

  function updateSendButtonState() {
    if (activeAbortController) {
      el.sendBtn.disabled = false;
      return;
    }
    const hasText = Boolean(el.chatInput.value.trim()) || Boolean(pendingAttachment);
    el.sendBtn.disabled = !hasText;
  }

  function setStreamingUi(isStreaming) {
    const sendIcon = el.sendBtn.querySelector(".icon-send");
    const stopIcon = el.sendBtn.querySelector(".icon-stop");
    el.sendBtn.classList.toggle("streaming", isStreaming);
    sendIcon.classList.toggle("hidden", isStreaming);
    stopIcon.classList.toggle("hidden", !isStreaming);
    el.sendBtn.title = isStreaming ? "Dừng tạo phản hồi" : "Gửi tin nhắn";
    updateSendButtonState();
  }

  async function sendMessage(rawPrompt) {
    if (activeAbortController) return;
    let content = (rawPrompt ?? el.chatInput.value).trim();
    if (!content && !pendingAttachment) return;

    if (pendingAttachment) {
      const attBlock = `[Tệp đính kèm: ${pendingAttachment.name}]\n\`\`\`\n${pendingAttachment.content}\n\`\`\``;
      content = content ? `${content}\n\n${attBlock}` : attBlock;
      clearAttachment();
    }

    el.chatInput.value = "";
    autoResizeInput();

    let conv = getActiveConversation();
    if (!conv) {
      conv = {
        id: `chat-${Date.now()}`,
        title: content.slice(0, 46) + (content.length > 46 ? "…" : ""),
        updatedAt: Date.now(),
        messages: [],
      };
      state.conversations.unshift(conv);
      state.activeChatId = conv.id;
    }

    conv.messages.push({ role: "user", content });
    conv.updatedAt = Date.now();
    const assistantMsg = { role: "assistant", content: "", streaming: true };
    conv.messages.push(assistantMsg);

    saveState();
    renderHistory();
    renderActiveChat();

    await streamAssistantReply(conv, assistantMsg);
  }

  async function regenerateLastTurn() {
    if (activeAbortController) return;
    const conv = getActiveConversation();
    if (!conv || !conv.messages.length) return;

    if (conv.messages[conv.messages.length - 1].role === "assistant") {
      conv.messages.pop();
    }
    const assistantMsg = { role: "assistant", content: "", streaming: true };
    conv.messages.push(assistantMsg);
    renderActiveChat();
    await streamAssistantReply(conv, assistantMsg);
  }

  async function streamAssistantReply(conv, assistantMsg) {
    const controller = new AbortController();
    activeAbortController = controller;
    setStreamingUi(true);

    const historyPayload = conv.messages
      .slice(0, -1)
      .map((m) => ({ role: m.role, content: m.content }));

    const effectiveModel = state.selectedModel;

    const reqBody = {
      messages: historyPayload,
      model: effectiveModel,
      temperature: Number(state.settings.temperature),
      top_p: Number(state.settings.topP),
      top_k: Number(state.settings.topK),
      repetition_penalty: Number(state.settings.repetitionPenalty),
      max_tokens: Number(state.settings.maxTokens),
    };
    const customServerUrl = (state.settings.serverUrl || "").trim();
    if (customServerUrl) {
      reqBody.server_url = customServerUrl;
      if (sessionServerApiKey) {
        reqBody.api_key = sessionServerApiKey;
      }
    }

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
          assistantMsg.content = "*(Đã dừng phản hồi)*";
        }
      } else {
        assistantMsg.content = err?.message
          ? `Không thể gửi yêu cầu: ${err.message}`
          : "Hiện chưa kết nối được tới máy chủ. Vui lòng thử lại sau.";
      }
    } finally {
      assistantMsg.streaming = false;
      if (activeAbortController === controller) {
        activeAbortController = null;
        setStreamingUi(false);
      }
      if (state.conversations.some((c) => c.id === conv.id)) {
        conv.updatedAt = Date.now();
        saveState();
        if (state.activeChatId === conv.id) {
          renderActiveChat();
        }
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

  function clearAttachment() {
    pendingAttachment = null;
    el.attachmentBadge.classList.add("hidden");
    el.attachmentName.textContent = "";
    el.fileInput.value = "";
    updateSendButtonState();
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
    el.settingServerUrl.value = state.settings.serverUrl || "";
    el.settingServerApiKey.value = sessionServerApiKey || "";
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
      applyTheme(state.settings.theme === "dark" ? "light" : "dark");
      saveState();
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

    el.attachBtn.addEventListener("click", () => el.fileInput.click());
    el.fileInput.addEventListener("change", () => {
      const file = el.fileInput.files?.[0];
      if (!file) return;
      if (file.size > 64 * 1024) {
        showToast("Vui lòng chọn tệp văn bản nhỏ hơn 64KB.");
        el.fileInput.value = "";
        return;
      }
      const reader = new FileReader();
      reader.onload = () => {
        pendingAttachment = { name: file.name, content: String(reader.result || "") };
        el.attachmentName.textContent = file.name;
        el.attachmentBadge.classList.remove("hidden");
        updateSendButtonState();
      };
      reader.readAsText(file);
    });
    el.removeAttachmentBtn.addEventListener("click", clearAttachment);

    el.micBtn.addEventListener("click", () => {
      const SpeechRec = window.SpeechRecognition || window.webkitSpeechRecognition;
      if (!SpeechRec) {
        showToast("Trình duyệt không hỗ trợ Speech Recognition (Voice Placeholder).");
        return;
      }
      if (isRecording && recognition) {
        recognition.stop();
        return;
      }
      recognition = new SpeechRec();
      recognition.lang = state.settings.lang === "en" ? "en-US" : "vi-VN";
      recognition.interimResults = false;
      recognition.onstart = () => {
        isRecording = true;
        el.micBtn.classList.add("recording");
      };
      recognition.onresult = (event) => {
        const transcript = event.results?.[0]?.[0]?.transcript || "";
        if (transcript) {
          el.chatInput.value = (el.chatInput.value ? el.chatInput.value + " " : "") + transcript;
          autoResizeInput();
        }
      };
      recognition.onerror = () => showToast("Không thể thu âm từ micro.");
      recognition.onend = () => {
        isRecording = false;
        el.micBtn.classList.remove("recording");
      };
      recognition.start();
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
      showToast("Đã khôi phục cài đặt mặc định.");
    });

    el.saveSettingsBtn.addEventListener("click", async () => {
      const nextServerUrl = el.settingServerUrl.value.trim();
      const nextApiKey = el.settingServerApiKey.value.trim();

      state.settings = {
        theme: el.settingTheme.value,
        lang: el.settingLang.value,
        serverUrl: nextServerUrl,
        temperature: Number(el.settingTemp.value),
        topP: Number(el.settingTopP.value),
        topK: Number(el.settingTopK.value),
        repetitionPenalty: Number(el.settingRepPenalty.value),
        maxTokens: Number(el.settingMaxTokens.value),
      };
      sessionServerApiKey = nextApiKey;

      if (nextServerUrl || nextApiKey) {
        try {
          const payload = { server_url: nextServerUrl };
          if (nextApiKey) payload.api_key = nextApiKey;
          const res = await fetch(apiUrl("/api/settings/inference"), {
            method: "PUT",
            headers: { "Content-Type": "application/json" },
            body: JSON.stringify(payload),
          });
          if (res.status === 400) {
            const errData = await res.json().catch(() => ({}));
            showToast(errData.detail || "Inference Server URL không hợp lệ.");
            return;
          }
        } catch {
          // Non-blocking when offline or endpoint disabled
        }
      }

      applyTheme(state.settings.theme);
      applyLanguage();
      updateStatusIndicators();
      saveState();
      closeModal(el.settingsModal);
      showToast("Đã lưu cài đặt!");
    });
  }

  function drawWelcomeWave() {
    const wave = document.querySelector(".hero-wave");
    for (let i = 0; i < 32; i++) {
      const line = document.createElementNS(wave.namespaceURI, "path");
      line.setAttribute("stroke", `hsl(${170 + i * 2.6} 85% 72%)`);
      line.setAttribute("d", `M0 60 Q90 ${65+i} 180 ${55-i} T320 ${15+i*3} S460 ${130-i*5} 520 60 T640 60`);
      wave.appendChild(line);
    }
  }

  function init() {
    drawWelcomeWave();
    applyTheme(state.settings.theme);
    bindEvents();
    applyLanguage();
    updateStatusIndicators();
    renderModelDropdown();
    loadBackendMeta();
  }

  init();
})();
