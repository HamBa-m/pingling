/* Pingling v0.5.0 — WhatsApp-native Diglot-Weave frontend (zero external CDNs) */
(() => {
  const CYRILLIC = "абвгдеёжзийклмнопрстуфхцчшщъыьэюя?".split("");
  const EMOJIS = ["😀","😅","😂","😊","😍","🤔","😎","😴","🤯","🙏","👍","👎","🔥","☕","🍵","❄️","📚","💻","🚇","🍕","❤️","🎉","✨","💯"];
  const CONTACT_META = {
    artyom: { phone: "+7 921 482-19-04", about: "probably making pasta at midnight", subtitle: "online" },
    dmitriy: { phone: "+7 911 703-55-18", about: "in the lab. call only if it's broken.", subtitle: "SPbU Lab" },
    elena: { phone: "+7 812 328-94-11", about: "SPbU · Office hours Tue/Thu 14:00–16:00", subtitle: "St. Petersburg University" },
    mariya: { phone: "+7 952 619-40-27", about: "looking for good coffee & dry sidewalks ☁️", subtitle: "online" },
    pingling_bot: { phone: "Official account", about: "Weekly reports, journey stats & milestones. Text 'help' anytime.", subtitle: "Official account" },
  };
  const CONTACT_META_FEMALE_USER = {
    artyom: { phone: "+7 921 482-19-04", about: "sketching layouts & burning midnight tea", subtitle: "online" },
    dmitriy: { phone: "+7 911 703-55-18", about: "at the lab. ping only if the build is red.", subtitle: "SPbU Lab" },
    elena: { phone: "+7 812 328-94-11", about: "SPbU · Office hours Tue/Thu 14:00–16:00", subtitle: "St. Petersburg University" },
    mariya: { phone: "+7 952 619-40-27", about: "hunting decent espresso around Petrogradskaya ☕", subtitle: "online" },
    pingling_bot: CONTACT_META.pingling_bot,
  };
  function getContactMeta(personaId) {
    const isFemale = state && state.user && String(state.user.gender || "").toLowerCase() === "female";
    const table = isFemale ? CONTACT_META_FEMALE_USER : CONTACT_META;
    return table[personaId] || { phone: "+7 812 000-00-00", about: "Hey there! I am using Pingling.", subtitle: "online" };
  }
  const BOT_ID = "pingling_bot";
  const VERIFIED_SVG = `<span class="verified-badge" title="Official Pingling account">✓</span>`;
  const $ = (id) => document.getElementById(id);

  let state = null;
  let activePersonaId = null;
  let activePersonaData = null;
  let activePersonaRole = "";
  let lastRenderedSender = null;
  let lastRenderedDateKey = null;
  let openPopover = null;
  let perfTimer = null;
  let jobPollTimer = null;
  const typingPersonas = new Set();
  const pendingOutgoing = new Map(); // personaId -> { text, created_at }

  function escapeHtml(s) {
    const d = document.createElement("div");
    d.textContent = s == null ? "" : String(s);
    return d.innerHTML;
  }

  function dateKey(iso) {
    if (!iso) return "";
    const d = new Date(iso);
    return Number.isNaN(d.getTime()) ? "" : d.toDateString();
  }

  function dateLabel(iso) {
    const d = new Date(iso);
    if (Number.isNaN(d.getTime())) return "";
    const now = new Date();
    if (d.toDateString() === now.toDateString()) return "Today";
    const yest = new Date(now);
    yest.setDate(now.getDate() - 1);
    if (d.toDateString() === yest.toDateString()) return "Yesterday";
    return d.toLocaleDateString([], { weekday: "short", month: "short", day: "numeric" });
  }

  function formatTime(iso) {
    if (!iso) return "";
    const d = new Date(iso);
    if (Number.isNaN(d.getTime())) return "";
    const now = new Date();
    if (d.toDateString() === now.toDateString()) {
      return d.toLocaleTimeString([], { hour: "2-digit", minute: "2-digit" });
    }
    return d.toLocaleDateString([], { weekday: "short" });
  }

  async function api(url, opts = {}) {
    const res = await fetch(url, {
      headers: { "Content-Type": "application/json" },
      ...opts,
    });
    const data = await res.json();
    if (!res.ok) throw new Error(data.detail || `Error ${res.status}`);
    return data;
  }

  function closePopover() {
    if (openPopover) {
      openPopover.remove();
      openPopover = null;
    }
  }

  function closeDrawers() {
    $("cyrillic-drawer").classList.add("hidden");
    $("emoji-drawer").classList.add("hidden");
  }

  async function showWordPopover(anchorEl, msgId, tok) {
    closePopover();
    const pop = document.createElement("div");
    pop.className = "meaning-popover";

    const enLine = document.createElement("div");
    enLine.className = "pop-en";
    enLine.textContent = tok.english || tok.original || "";
    pop.appendChild(enLine);

    if (tok.render_script === "cyrillic" && tok.translit) {
      const trLine = document.createElement("div");
      trLine.className = "pop-sub";
      trLine.textContent = tok.translit;
      pop.appendChild(trLine);
    }

    document.body.appendChild(pop);
    const rect = anchorEl.getBoundingClientRect();
    const popRect = pop.getBoundingClientRect();
    let top = rect.top - popRect.height - 6;
    if (top < 8) top = rect.bottom + 6;
    let left = rect.left + rect.width / 2 - popRect.width / 2;
    left = Math.max(8, Math.min(window.innerWidth - popRect.width - 8, left));
    pop.style.top = `${top}px`;
    pop.style.left = `${left}px`;
    openPopover = pop;

    anchorEl.classList.add("clicked");
    if (msgId && tok.item_id) {
      try {
        await api(`/api/messages/${encodeURIComponent(msgId)}/click`, {
          method: "POST",
          body: JSON.stringify({ item_id: tok.item_id }),
        });
      } catch {
        // Non-blocking telemetry failure
      }
    }
  }

  function applyUserAvatar(url) {
    if (!url) return;
    const busted = `${url}?t=${Date.now()}`;
    const sImg = $("sidebar-user-img");
    const pImg = $("profile-user-img");
    if (sImg) sImg.src = busted;
    if (pImg) pImg.src = busted;
  }

  function renderHeader(st) {
    $("level-headline").textContent = st.level.cefr_band;
    $("level-headline").title = st.level.title;
    $("words-badge").textContent = `${st.words_learned} ${st.words_learned === 1 ? "word" : "words"}`;
    if (st.user && st.user.avatar_url) {
      applyUserAvatar(st.user.avatar_url);
    }
  }

  function avatarHtml(p) {
    if (p.avatar_url) {
      return `<img src="${escapeHtml(p.avatar_url)}" alt="${escapeHtml(p.name)}" />`;
    }
    return `<span class="avatar-initial">${escapeHtml(p.avatar_initials || "?")}</span>`;
  }

  function nameWithBadgeHtml(p) {
    return `${escapeHtml(p.name)}${p.persona_id === BOT_ID ? " " + VERIFIED_SVG : ""}`;
  }

  function setAvatarEl(el, p) {
    el.style.background = p.avatar_color;
    el.innerHTML = avatarHtml(p);
  }

  function renderChatList(st) {
    const totalUnread = (st.chats || []).reduce((acc, c) => acc + (c.unread_count || 0), 0);
    document.title = totalUnread > 0 ? `(${totalUnread}) Pingling` : "Pingling";
    const list = $("chat-list");
    const sorted = [...st.chats].sort((a, b) => {
      if (a.last_time && b.last_time) return new Date(b.last_time) - new Date(a.last_time);
      if (a.last_time) return -1;
      if (b.last_time) return 1;
      return 0;
    });
    list.innerHTML = sorted
      .map((c) => {
        const active = c.persona_id === activePersonaId ? "active" : "";
        const isTyping = typingPersonas.has(c.persona_id) || c.job_state === "typing";
        const isEmpty = !c.last_message;
        const tickPrefix = !isEmpty && c.last_sender === "user" ? `<span class="ticks preview-ticks">✓✓</span> ` : "";
        const previewHtml = isTyping
          ? `<span class="preview-typing">typing…</span>`
          : isEmpty
            ? `<span class="preview-empty">No messages yet</span>`
            : `${tickPrefix}${escapeHtml(c.last_message)}`;
        const badge = c.unread_count > 0 ? `<span class="unread-badge">${c.unread_count}</span>` : "";
        return `<div class="chat-row ${active}" data-pid="${escapeHtml(c.persona_id)}">` +
          `<div class="avatar" style="background:${escapeHtml(c.avatar_color)}">${avatarHtml(c)}</div>` +
          `<div class="chat-row-body">` +
          `<div class="chat-row-top"><span class="chat-row-name">${nameWithBadgeHtml(c)}</span>` +
          `<span class="chat-row-time">${escapeHtml(formatTime(c.last_time))}</span></div>` +
          `<div class="chat-row-bottom"><span class="chat-row-preview">${previewHtml}</span>${badge}</div>` +
          `</div></div>`;
      })
      .join("");

    list.querySelectorAll(".chat-row").forEach((el) => {
      el.addEventListener("click", () => openChat(el.dataset.pid));
    });
  }

  function buildMessageBody(msg) {
    const textWrap = document.createElement("div");
    textWrap.className = "bubble-text";

    const tokens = Array.isArray(msg.tokens) ? msg.tokens : [];
    const clickedSet = new Set(Array.isArray(msg.clicked_items) ? msg.clicked_items : []);
    if (tokens.length === 0) {
      textWrap.textContent = msg.text || "";
      return textWrap;
    }

    tokens.forEach((tok) => {
      if (tok.type === "ru") {
        const span = document.createElement("span");
        span.className = "ru-token" + (tok.render_script === "cyrillic" ? " cyrillic" : "");
        if (clickedSet.has(tok.item_id)) span.classList.add("clicked");
        span.textContent = tok.display;
        span.title = tok.render_script === "cyrillic" && tok.translit ? tok.translit : "Click for meaning";
        span.addEventListener("click", (e) => {
          e.stopPropagation();
          showWordPopover(span, msg.message_id, tok);
        });
        textWrap.appendChild(span);
      } else {
        textWrap.appendChild(document.createTextNode(tok.text || ""));
      }
    });
    return textWrap;
  }

  function appendDateDividerIfNeeded(iso) {
    const dk = dateKey(iso);
    if (!dk || dk === lastRenderedDateKey) return;
    lastRenderedDateKey = dk;
    lastRenderedSender = null;
    const box = $("message-list");
    const row = document.createElement("div");
    row.className = "msg-row date-divider";
    const pill = document.createElement("div");
    pill.className = "date-pill";
    pill.textContent = dateLabel(iso);
    row.appendChild(pill);
    box.appendChild(row);
  }

  function updateScrollButton() {
    const box = $("message-list");
    const distFromBottom = box.scrollHeight - box.scrollTop - box.clientHeight;
    $("btn-scroll-bottom").classList.toggle("hidden", distFromBottom < 120);
  }

  function scrollToBottom(smooth = false) {
    const box = $("message-list");
    box.scrollTo({ top: box.scrollHeight, behavior: smooth ? "smooth" : "auto" });
  }

  function appendMessage(msg, { pending = false } = {}) {
    const box = $("message-list");
    if (msg.created_at) appendDateDividerIfNeeded(msg.created_at);

    const row = document.createElement("div");
    if (msg.sender === "system_event") {
      row.className = "msg-row event";
      const pill = document.createElement("div");
      pill.className = "event-pill";
      pill.textContent = msg.text;
      row.appendChild(pill);
      lastRenderedSender = null;
    } else {
      const isOut = msg.sender === "user";
      const sameSender = lastRenderedSender === msg.sender;
      row.className = `msg-row ${isOut ? "out" : "in"}${sameSender ? " grouped" : ""}`;

      const bubble = document.createElement("div");
      bubble.className = `bubble ${isOut ? "out" : "in"}${sameSender ? "" : " has-tail"}`;
      bubble.appendChild(buildMessageBody(msg));

      const meta = document.createElement("div");
      meta.className = "bubble-meta";
      meta.appendChild(document.createTextNode(formatTime(msg.created_at)));
      if (isOut) {
        const isUnseen = pending || msg.read_at === null;
        const ticks = document.createElement("span");
        ticks.className = isUnseen ? "ticks pending" : "ticks";
        ticks.textContent = isUnseen ? " ✓" : " ✓✓";
        meta.appendChild(ticks);
      }
      bubble.appendChild(meta);
      row.appendChild(bubble);
      lastRenderedSender = msg.sender;
    }

    box.appendChild(row);
    scrollToBottom(false);
    updateScrollButton();
    return row;
  }

  function syncJobPoller() {
    const hasActiveJob = Boolean(
      state && Array.isArray(state.chats) && state.chats.some((c) => c.job_state === "queued" || c.job_state === "typing")
    );
    if (hasActiveJob && !jobPollTimer) {
      jobPollTimer = setInterval(async () => {
        try {
          const prevChat = state && activePersonaId
            ? state.chats.find((c) => c.persona_id === activePersonaId)
            : null;
          const prevLast = prevChat ? prevChat.last_time : null;
          const prevJob = prevChat ? prevChat.job_state : null;
          await refreshState();
          const curChat = state && activePersonaId
            ? state.chats.find((c) => c.persona_id === activePersonaId)
            : null;
          if (activePersonaId && curChat && (curChat.last_time !== prevLast || curChat.job_state !== prevJob)) {
            await reloadActiveChatMessages();
          }
          syncComposerTypingUI();
          syncJobPoller();
        } catch {
          // Non-fatal poll hiccup
        }
      }, 2000);
    } else if (!hasActiveJob && jobPollTimer) {
      clearInterval(jobPollTimer);
      jobPollTimer = null;
    }
  }

  async function reloadActiveChatMessages() {
    if (!activePersonaId) return;
    const data = await api(`/api/chats/${activePersonaId}/messages`);
    const list = $("message-list");
    const wasNearBottom = list.scrollHeight - list.scrollTop - list.clientHeight < 140;
    list.innerHTML = "";
    lastRenderedSender = null;
    lastRenderedDateKey = null;
    data.messages.forEach((m) => appendMessage(m));
    if (data.job_state === "typing" || typingPersonas.has(activePersonaId)) {
      appendTypingBubble();
    }
    if (wasNearBottom) scrollToBottom(false);
    syncComposerTypingUI();
  }

  async function refreshState() {
    state = await api("/api/state");
    renderHeader(state);
    renderChatList(state);
    syncJobPoller();
  }

  async function refreshHealth() {
    const dot = $("llm-dot");
    try {
      const h = await api("/api/health");
      const ok = Boolean(h.llm && h.llm.reachable);
      dot.className = `status-dot ${ok ? "online" : "offline"}`;
      dot.title = ok ? `Local LLM online (${h.llm.latency_ms}ms)` : "Local LLM offline — click Settings";
    } catch {
      dot.className = "status-dot offline";
      dot.title = "Local LLM unreachable";
    }
  }

  function populateContactDrawer(p) {
    const meta = getContactMeta(p.persona_id);
    setAvatarEl($("contact-avatar"), p);
    $("contact-name").innerHTML = nameWithBadgeHtml(p);
    $("contact-phone").textContent = meta.phone;
    $("contact-about").textContent = meta.about;
    const muted = (state && state.settings && Array.isArray(state.settings.muted_personas))
      ? state.settings.muted_personas
      : [];
    $("contact-mute").checked = muted.includes(p.persona_id);
  }

  function appendTypingBubble() {
    removeTypingBubble();
    const typingRow = document.createElement("div");
    typingRow.className = "msg-row in";
    typingRow.id = "active-typing-row";
    typingRow.innerHTML = `<div class="bubble in has-tail typing-bubble" aria-label="Typing"><span class="typing-dot"></span><span class="typing-dot"></span><span class="typing-dot"></span></div>`;
    $("message-list").appendChild(typingRow);
    scrollToBottom(true);
  }

  function removeTypingBubble() {
    const el = $("active-typing-row");
    if (el) el.remove();
  }

  function syncComposerTypingUI() {
    const curChat = state && activePersonaId
      ? state.chats.find((c) => c.persona_id === activePersonaId)
      : null;
    const inFlightSync = Boolean(activePersonaId && typingPersonas.has(activePersonaId));
    const isTyping = inFlightSync || Boolean(curChat && curChat.job_state === "typing");
    $("btn-send").disabled = inFlightSync;
    $("peer-status").textContent = isTyping ? "typing…" : activePersonaRole;
    $("peer-status").className = isTyping ? "peer-status typing" : "peer-status";
  }

  async function openChat(personaId) {
    closePopover();
    closeDrawers();
    activePersonaId = personaId;
    $("chat-error").classList.add("hidden");
    const data = await api(`/api/chats/${personaId}/messages`);
    const p = data.persona;
    activePersonaData = p;
    activePersonaRole = (CONTACT_META[p.persona_id] && CONTACT_META[p.persona_id].subtitle) || "online";

    $("wa-shell").classList.add("chat-open");
    $("empty-state").classList.add("hidden");
    $("chat-view").classList.remove("hidden");
    setAvatarEl($("peer-avatar"), p);
    $("peer-name").innerHTML = nameWithBadgeHtml(p);
    populateContactDrawer(p);

    const list = $("message-list");
    list.innerHTML = "";
    lastRenderedSender = null;
    lastRenderedDateKey = null;
    data.messages.forEach((m) => appendMessage(m));

    // Restore in-flight typing indicator & optimistic bubble when switching back
    if (typingPersonas.has(personaId)) {
      const pend = pendingOutgoing.get(personaId);
      if (pend) {
        const lastServer = data.messages[data.messages.length - 1];
        if (!lastServer || lastServer.sender !== "user" || lastServer.text !== pend.text) {
          appendMessage({ sender: "user", text: pend.text, created_at: pend.created_at }, { pending: true });
        }
      }
      appendTypingBubble();
    } else if (data.job_state === "typing") {
      appendTypingBubble();
    }
    syncComposerTypingUI();
    await refreshState();
    $("message-input").focus();
  }

  async function handleSend(evt) {
    evt.preventDefault();
    if (!activePersonaId) return;
    const pid = activePersonaId;
    if (typingPersonas.has(pid)) return;
    closePopover();
    closeDrawers();
    const input = $("message-input");
    const text = input.value.trim();
    if (!text) return;

    const createdAt = new Date().toISOString();
    $("chat-error").classList.add("hidden");
    input.value = "";
    input.style.height = "auto";
    typingPersonas.add(pid);
    pendingOutgoing.set(pid, { text, created_at: createdAt });
    syncComposerTypingUI();
    if (state) renderChatList(state);

    const optimisticRow = appendMessage(
      { sender: "user", text, created_at: createdAt, read_at: null },
      { pending: true }
    );
    const useFast = !(state && state.settings && state.settings.realistic_pace);
    if (pid !== BOT_ID && useFast) appendTypingBubble();

    try {
      const res = await api(`/api/chats/${pid}/messages`, {
        method: "POST",
        body: JSON.stringify({ text }),
      });
      typingPersonas.delete(pid);
      pendingOutgoing.delete(pid);
      state = res.state;

      if (res.queued) {
        // Realistic pace mode: message stays single-tick (✓) until read_at passes
        if (activePersonaId === pid) {
          removeTypingBubble();
          syncComposerTypingUI();
        }
        renderHeader(state);
        renderChatList(state);
        syncJobPoller();
        return;
      }

      if (activePersonaId === pid) {
        removeTypingBubble();
        const ticksEl = optimisticRow.querySelector(".ticks");
        if (ticksEl) {
          ticksEl.classList.remove("pending");
          ticksEl.textContent = " ✓✓";
        }
        if (res.level_up) {
          appendMessage({ sender: "system_event", text: res.level_up.event_text, created_at: res.reply.created_at });
        }
        appendMessage(res.reply);
        syncComposerTypingUI();
      }
      renderHeader(state);
      renderChatList(state);
      syncJobPoller();
    } catch (err) {
      typingPersonas.delete(pid);
      pendingOutgoing.delete(pid);
      if (activePersonaId === pid) {
        removeTypingBubble();
        optimisticRow.remove();
        input.value = text;
        $("chat-error").textContent = err.message;
        $("chat-error").classList.remove("hidden");
        syncComposerTypingUI();
      }
      if (state) renderChatList(state);
    } finally {
      if (activePersonaId === pid) input.focus();
    }
  }

  async function runProactiveTick() {
    try {
      const res = await api("/api/proactive/tick", { method: "POST" });
      if (res.created && res.created.length > 0) {
        state = res.state;
        renderChatList(state);
        const forActive = res.created.filter((m) => m.persona_id === activePersonaId);
        if (forActive.length > 0) {
          forActive.forEach((m) => appendMessage(m));
          await api(`/api/chats/${activePersonaId}/messages`);
          await refreshState();
        }
      }
    } catch {
      // Quietly ignore when LLM is offline
    }
  }

  function syncPresetHighlight(url) {
    const clean = (url || "").trim().replace(/\/+$/, "");
    document.querySelectorAll(".preset-btn").forEach((btn) => {
      btn.classList.toggle("active", btn.dataset.url === clean);
    });
  }

  async function refreshSettingsStatus(url, key) {
    const line = $("settings-status-line");
    line.className = "settings-status-line";
    line.textContent = "Checking connection…";
    try {
      const res = await api("/api/settings/test-llm", {
        method: "POST",
        body: JSON.stringify({ llm_base_url: url, llm_api_key: key }),
      });
      if (res.reachable) {
        const model = $("set-model").value.trim() || (res.models && res.models[0]) || "ready";
        line.className = "settings-status-line online";
        line.textContent = `● Connected · ${model}`;
      } else {
        line.className = "settings-status-line offline";
        line.textContent = "● Offline — make sure your app is running";
      }
    } catch {
      line.className = "settings-status-line offline";
      line.textContent = "● Offline";
    }
  }

  function syncGenderPills(target, gender) {
    const clean = (gender || "male").toLowerCase() === "female" ? "female" : "male";
    $(`${target}-gender`).value = clean;
    document.querySelectorAll(`.gender-pill[data-target="${target}"]`).forEach((btn) => {
      btn.classList.toggle("active", btn.dataset.gender === clean);
    });
    if (target === "onb") {
      const box = $("onb-preview");
      if (box) {
        box.textContent = clean === "female"
          ? "Your cast: Алина (roommate), Дарья (lab coworker), Сергей Петрович (supervisor), Максим (close friend)."
          : "Your cast: Артём (roommate), Дмитрий (lab coworker), Елена Сергеевна (supervisor), Мария (close friend).";
      }
    }
  }

  function showOnboardingStep(step) {
    $("onb-step-1").classList.toggle("hidden", step !== 1);
    $("onb-step-2").classList.toggle("hidden", step !== 2);
    $("onb-dot-1").classList.toggle("active", step === 1);
    $("onb-dot-2").classList.toggle("active", step === 2);
  }

  function openOnboarding() {
    const u = (state && state.user) || {};
    const s = (state && state.settings) || {};
    $("onb-name").value = u.name && u.name !== "Hambam" ? u.name : "";
    $("onb-age").value = u.age || 26;
    $("onb-role").value = u.role || "visiting PhD researcher at St. Petersburg University";
    syncGenderPills("onb", u.gender || "male");
    $("onb-url").value = s.llm_base_url || "http://127.0.0.1:1234";
    $("onb-model").value = s.llm_model || "nvidia/nemotron-3-nano-4b";
    $("onb-key").value = s.llm_api_key || "local";
    $("onb-llm-status").textContent = "";
    $("onb-error").classList.add("hidden");
    showOnboardingStep(1);
    $("onboarding-modal").classList.remove("hidden");
  }

  async function openProfile() {
    if (!state) await refreshState();
    const u = (state && state.user) || {};
    $("prof-name").value = u.name || "Hambam";
    $("prof-age").value = u.age || 26;
    syncGenderPills("prof", u.gender || "male");
    $("prof-about").value = u.about || "";
    $("prof-role").value = u.role || "";
    $("profile-error").classList.add("hidden");
    $("profile-modal").classList.remove("hidden");
    try {
      const s = await api("/api/profile/stats");
      $("ps-learned").textContent = String(s.words_learned || 0);
      $("ps-seen").textContent = String(s.words_seen || 0);
      $("ps-msgs").textContent = String(s.messages_sent || 0);
      $("ps-days").textContent = String(s.days_active || 0);
      const wrap = $("ps-recent-wrap");
      const box = $("ps-recent");
      const recent = Array.isArray(s.recent_words) ? s.recent_words : [];
      if (recent.length > 0) {
        box.innerHTML = recent
          .map((w) => `<span class="recent-chip" title="${escapeHtml(w.english)}">${escapeHtml(w.translit)}</span>`)
          .join("");
        wrap.classList.remove("hidden");
      } else {
        wrap.classList.add("hidden");
      }
    } catch {
      // Quietly keep defaults if stats endpoint unavailable before restart
    }
  }

  async function saveProfile(evt) {
    evt.preventDefault();
    const errBox = $("profile-error");
    errBox.classList.add("hidden");
    try {
      const res = await api("/api/profile", {
        method: "PUT",
        body: JSON.stringify({
          name: $("prof-name").value.trim(),
          age: parseInt($("prof-age").value, 10) || 26,
          gender: $("prof-gender").value || "male",
          about: $("prof-about").value.trim(),
          role: $("prof-role").value.trim(),
        }),
      });
      state = res.state;
      renderHeader(state);
      renderChatList(state);
      if (activePersonaId) {
        const updated = (state.chats || []).find((c) => c.persona_id === activePersonaId);
        if (updated) {
          activePersonaData = updated;
          setAvatarEl($("peer-avatar"), updated);
          $("peer-name").innerHTML = nameWithBadgeHtml(updated);
          populateContactDrawer(updated);
        }
      }
      $("profile-modal").classList.add("hidden");
    } catch (err) {
      errBox.textContent = `Could not save profile: ${err.message}. (Restart the Pingling server to load the latest update.)`;
      errBox.classList.remove("hidden");
    }
  }

  function syncModelHighlight(model) {
    const clean = (model || "").trim().toLowerCase();
    document.querySelectorAll(".model-pill").forEach((btn) => {
      btn.classList.toggle("active", btn.dataset.model.toLowerCase() === clean);
    });
  }

  function syncCloudHighlight(url) {
    const clean = (url || "").trim().replace(/\/+$/, "").toLowerCase();
    document.querySelectorAll(".cloud-btn").forEach((btn) => {
      const target = btn.dataset.url.replace(/\/+$/, "").toLowerCase();
      btn.classList.toggle("active", target === clean || target.replace(/\/v1$/, "") === clean);
    });
  }

  function stopPerfPolling() {
    if (perfTimer) {
      clearInterval(perfTimer);
      perfTimer = null;
    }
  }

  async function refreshPerf() {
    try {
      const p = await api("/api/system/perf");
      const pingEl = $("perf-ping");
      const barsEl = $("perf-ping-bars");
      if (p.llm_reachable && p.ping_ms != null) {
        const ms = Math.round(p.ping_ms);
        pingEl.textContent = `${ms}ms`;
        if (ms < 60) { pingEl.className = "perf-good"; barsEl.className = "signal-bars b4"; }
        else if (ms < 180) { pingEl.className = "perf-good"; barsEl.className = "signal-bars b3"; }
        else if (ms < 400) { pingEl.className = "perf-warn"; barsEl.className = "signal-bars b2"; }
        else { pingEl.className = "perf-bad"; barsEl.className = "signal-bars b1"; }
      } else {
        pingEl.textContent = "off";
        pingEl.className = "perf-bad";
        barsEl.className = "signal-bars";
      }

      if (p.gpu_util_pct != null) {
        $("perf-gpu").textContent = `${Math.round(p.gpu_util_pct)}%`;
        $("perf-gpu").className = p.gpu_util_pct > 90 ? "perf-warn" : "perf-good";
        $("perf-gpu-sub").textContent = `${p.gpu_vram_used_gb}/${p.gpu_vram_total_gb}G`;
      } else {
        $("perf-gpu").textContent = "n/a";
        $("perf-gpu").className = "";
        $("perf-gpu-sub").textContent = "no GPU";
      }

      if (p.cpu_pct != null) {
        $("perf-cpu").textContent = `${Math.round(p.cpu_pct)}%`;
        $("perf-cpu").className = p.cpu_pct > 85 ? "perf-warn" : "perf-good";
      }
      if (p.ram_used_pct != null) {
        $("perf-ram").textContent = `${Math.round(p.ram_used_pct)}%`;
        $("perf-ram").className = p.ram_used_pct > 88 ? "perf-warn" : "perf-good";
        $("perf-ram-sub").textContent = `${p.ram_used_gb}/${p.ram_total_gb}G`;
      }
    } catch {
      // Quietly ignore if server unavailable
    }
  }

  async function openSettings() {
    const s = await api("/api/settings");
    $("set-url").value = s.llm_base_url;
    $("set-model").value = s.llm_model;
    $("set-key").value = s.llm_api_key || "local";
    $("set-proactive").checked = Boolean(s.proactive_enabled);
    $("set-realistic-pace").checked = s.realistic_pace !== false;
    $("probe-box").classList.add("hidden");
    syncPresetHighlight(s.llm_base_url);
    syncModelHighlight(s.llm_model);
    syncCloudHighlight(s.llm_base_url);
    $("set-key").type = "password";
    $("btn-toggle-key").textContent = "Show";
    $("settings-modal").classList.remove("hidden");
    refreshSettingsStatus(s.llm_base_url, s.llm_api_key || "local");
    refreshPerf();
    stopPerfPolling();
    perfTimer = setInterval(refreshPerf, 3000);
  }

  async function testLLM() {
    const box = $("probe-box");
    box.classList.remove("hidden");
    box.textContent = "Checking…";
    const res = await api("/api/settings/test-llm", {
      method: "POST",
      body: JSON.stringify({
        llm_base_url: $("set-url").value.trim(),
        llm_api_key: $("set-key").value.trim(),
      }),
    });
    if (res.reachable) {
      box.textContent = `Connected (${res.latency_ms}ms). Models: ${res.models.join(", ") || "none"}`;
      if (res.models.length > 0 && !$("set-model").value.trim()) {
        $("set-model").value = res.models[0];
      }
    } else {
      box.textContent = `Offline: ${res.error || "unreachable"}`;
    }
  }

  async function saveSettings(evt) {
    evt.preventDefault();
    await api("/api/settings", {
      method: "PUT",
      body: JSON.stringify({
        llm_base_url: $("set-url").value.trim(),
        llm_model: $("set-model").value.trim(),
        llm_api_key: $("set-key").value.trim() || "local",
        proactive_enabled: $("set-proactive").checked,
        realistic_pace: $("set-realistic-pace").checked,
      }),
    });
    stopPerfPolling();
    $("settings-modal").classList.add("hidden");
    await refreshHealth();
  }

  async function resetChats() {
    if (!confirm("Reset all chats, memories, and learned words back to A0?")) return;
    closePopover();
    closeDrawers();
    await api("/api/reset", { method: "POST" });
    activePersonaId = null;
    $("wa-shell").classList.remove("chat-open");
    $("contact-drawer").classList.add("hidden");
    $("chat-view").classList.add("hidden");
    $("empty-state").classList.remove("hidden");
    $("settings-modal").classList.add("hidden");
    await refreshState();
  }

  function insertAtCursor(str) {
    const ta = $("message-input");
    const start = ta.selectionStart ?? ta.value.length;
    const end = ta.selectionEnd ?? ta.value.length;
    ta.value = ta.value.slice(0, start) + str + ta.value.slice(end);
    ta.focus();
    ta.setSelectionRange(start + str.length, start + str.length);
  }

  function buildKeyDrawer(drawerId, items) {
    const drawer = $(drawerId);
    drawer.innerHTML = "";
    items.forEach((ch) => {
      const b = document.createElement("button");
      b.type = "button";
      b.className = "cyr-key";
      b.textContent = ch;
      b.addEventListener("click", (e) => {
        e.stopPropagation();
        insertAtCursor(ch);
      });
      drawer.appendChild(b);
    });
  }

  function init() {
    buildKeyDrawer("cyrillic-drawer", CYRILLIC);
    buildKeyDrawer("emoji-drawer", EMOJIS);
    document.addEventListener("click", closePopover);
    document.addEventListener("keydown", (e) => {
      if (e.key === "Escape") {
        closePopover();
        closeDrawers();
        $("contact-drawer").classList.add("hidden");
      }
    });
    $("btn-theme").addEventListener("click", () => {
      const html = document.documentElement;
      html.setAttribute("data-theme", html.getAttribute("data-theme") === "dark" ? "light" : "dark");
    });
    $("btn-profile").addEventListener("click", openProfile);
    $("btn-close-profile").addEventListener("click", () => $("profile-modal").classList.add("hidden"));
    $("profile-form").addEventListener("submit", saveProfile);
    $("prof-avatar-input").addEventListener("change", (e) => {
      const file = e.target.files && e.target.files[0];
      if (!file) return;
      const errBox = $("profile-error");
      errBox.classList.add("hidden");
      if (file.size > 5 * 1024 * 1024) {
        errBox.textContent = "Image must be 5 MB or smaller.";
        errBox.classList.remove("hidden");
        return;
      }
      const reader = new FileReader();
      reader.onload = async () => {
        try {
          const res = await api("/api/profile/avatar", {
            method: "POST",
            body: JSON.stringify({ data_url: reader.result }),
          });
          state = res.state;
          applyUserAvatar(res.avatar_url);
        } catch (err) {
          errBox.textContent = `Could not upload photo: ${err.message}`;
          errBox.classList.remove("hidden");
        }
      };
      reader.readAsDataURL(file);
    });
    $("btn-settings").addEventListener("click", openSettings);
    $("btn-close-settings").addEventListener("click", () => {
      stopPerfPolling();
      $("settings-modal").classList.add("hidden");
    });
    $("btn-test").addEventListener("click", testLLM);
    $("btn-reset").addEventListener("click", resetChats);
    $("settings-form").addEventListener("submit", saveSettings);

    $("btn-kb").addEventListener("click", (e) => {
      e.stopPropagation();
      $("emoji-drawer").classList.add("hidden");
      $("cyrillic-drawer").classList.toggle("hidden");
    });
    $("btn-emoji").addEventListener("click", (e) => {
      e.stopPropagation();
      $("cyrillic-drawer").classList.add("hidden");
      $("emoji-drawer").classList.toggle("hidden");
    });

    $("peer-header-trigger").addEventListener("click", () => {
      if (activePersonaData) $("contact-drawer").classList.toggle("hidden");
    });
    $("btn-close-contact").addEventListener("click", () => $("contact-drawer").classList.add("hidden"));
    $("contact-mute").addEventListener("change", async (e) => {
      if (!activePersonaId || !state) return;
      const cur = new Set(state.settings.muted_personas || []);
      if (e.target.checked) cur.add(activePersonaId);
      else cur.delete(activePersonaId);
      const updated = await api("/api/settings", {
        method: "PUT",
        body: JSON.stringify({ muted_personas: Array.from(cur) }),
      });
      state.settings = updated;
    });
    $("btn-clear-chat").addEventListener("click", async () => {
      if (!activePersonaId || !activePersonaData) return;
      if (!confirm(`Clear all messages with ${activePersonaData.name}?`)) return;
      try {
        const res = await api(`/api/chats/${encodeURIComponent(activePersonaId)}/messages`, { method: "DELETE" });
        $("chat-error").classList.add("hidden");
        $("message-list").innerHTML = "";
        lastRenderedSender = null;
        lastRenderedDateKey = null;
        state = res.state;
        renderHeader(state);
        renderChatList(state);
        $("contact-drawer").classList.add("hidden");
      } catch (err) {
        $("chat-error").textContent = `Could not clear chat: ${err.message}. (Restart the Pingling server if you just updated.)`;
        $("chat-error").classList.remove("hidden");
      }
    });
    $("btn-back").addEventListener("click", () => {
      $("wa-shell").classList.remove("chat-open");
      $("contact-drawer").classList.add("hidden");
    });

    $("message-list").addEventListener("scroll", updateScrollButton);
    $("btn-scroll-bottom").addEventListener("click", () => scrollToBottom(true));
    $("message-form").addEventListener("submit", handleSend);

    const ta = $("message-input");
    ta.addEventListener("keydown", (e) => {
      if (e.key === "Enter" && !e.shiftKey) {
        e.preventDefault();
        $("message-form").requestSubmit();
      }
    });
    ta.addEventListener("input", () => {
      ta.style.height = "auto";
      ta.style.height = `${Math.min(120, ta.scrollHeight)}px`;
    });

    document.querySelectorAll(".preset-btn").forEach((btn) => {
      btn.addEventListener("click", () => {
        $("set-url").value = btn.dataset.url;
        syncPresetHighlight(btn.dataset.url);
        syncCloudHighlight(btn.dataset.url);
        refreshSettingsStatus(btn.dataset.url, $("set-key").value.trim() || "local");
        refreshPerf();
      });
    });
    document.querySelectorAll(".cloud-btn").forEach((btn) => {
      btn.addEventListener("click", () => {
        $("set-url").value = btn.dataset.url;
        $("set-model").value = btn.dataset.model;
        syncPresetHighlight(btn.dataset.url);
        syncModelHighlight(btn.dataset.model);
        syncCloudHighlight(btn.dataset.url);
        const adv = $("settings-advanced");
        if (adv) adv.open = true;
        const keyEl = $("set-key");
        if (!keyEl.value.trim() || keyEl.value.trim() === "local") {
          keyEl.value = "";
          keyEl.focus();
        }
        refreshSettingsStatus(btn.dataset.url, keyEl.value.trim());
      });
    });
    $("btn-toggle-key").addEventListener("click", () => {
      const keyEl = $("set-key");
      const show = keyEl.type === "password";
      keyEl.type = show ? "text" : "password";
      $("btn-toggle-key").textContent = show ? "Hide" : "Show";
    });
    $("btn-clear-key").addEventListener("click", () => {
      $("set-key").value = "local";
      $("set-key").type = "password";
      $("btn-toggle-key").textContent = "Show";
    });
    document.querySelectorAll(".model-pill").forEach((btn) => {
      btn.addEventListener("click", () => {
        $("set-model").value = btn.dataset.model;
        syncModelHighlight(btn.dataset.model);
      });
    });
    $("set-model").addEventListener("input", () => syncModelHighlight($("set-model").value));

    document.querySelectorAll(".gender-pill").forEach((btn) => {
      btn.addEventListener("click", () => syncGenderPills(btn.dataset.target, btn.dataset.gender));
    });
    $("btn-open-onboarding").addEventListener("click", () => {
      stopPerfPolling();
      $("settings-modal").classList.add("hidden");
      openOnboarding();
    });
    $("btn-close-onb").addEventListener("click", async () => {
      $("onboarding-modal").classList.add("hidden");
      try {
        const res = await api("/api/profile", { method: "PUT", body: JSON.stringify({ onboarded: true }) });
        state = res.state;
      } catch {
        // Ignore non-fatal skip error
      }
    });
    $("btn-onb-next").addEventListener("click", () => {
      if (!$("onb-name").value.trim()) {
        $("onb-name").focus();
        return;
      }
      showOnboardingStep(2);
    });
    $("btn-onb-back").addEventListener("click", () => showOnboardingStep(1));
    document.querySelectorAll(".onb-preset-btn").forEach((btn) => {
      btn.addEventListener("click", () => {
        $("onb-url").value = btn.dataset.url;
        if (btn.dataset.model) $("onb-model").value = btn.dataset.model;
        document.querySelectorAll(".onb-preset-btn, .onb-cloud-btn").forEach((b) => b.classList.toggle("active", b === btn));
      });
    });
    document.querySelectorAll(".onb-cloud-btn").forEach((btn) => {
      btn.addEventListener("click", () => {
        $("onb-url").value = btn.dataset.url;
        $("onb-model").value = btn.dataset.model;
        document.querySelectorAll(".onb-preset-btn, .onb-cloud-btn").forEach((b) => b.classList.toggle("active", b === btn));
        const keyEl = $("onb-key");
        if (!keyEl.value.trim() || keyEl.value.trim() === "local") {
          keyEl.value = "";
          keyEl.focus();
        }
      });
    });
    $("btn-onb-test").addEventListener("click", async () => {
      const status = $("onb-llm-status");
      status.textContent = "Checking…";
      try {
        const r = await api("/api/settings/test-llm", {
          method: "POST",
          body: JSON.stringify({
            llm_base_url: $("onb-url").value.trim(),
            llm_api_key: $("onb-key").value.trim() || "local",
          }),
        });
        if (r.reachable) {
          status.textContent = `Connected (${r.latency_ms}ms)`;
          if (r.models && r.models.length && !$("onb-model").value.trim()) {
            $("onb-model").value = r.models[0];
          }
        } else {
          status.textContent = "Offline (you can still continue)";
        }
      } catch {
        status.textContent = "Offline (you can still continue)";
      }
    });
    $("onboarding-form").addEventListener("submit", async (evt) => {
      evt.preventDefault();
      const errBox = $("onb-error");
      errBox.classList.add("hidden");
      try {
        await api("/api/settings", {
          method: "PUT",
          body: JSON.stringify({
            llm_base_url: $("onb-url").value.trim(),
            llm_model: $("onb-model").value.trim(),
            llm_api_key: $("onb-key").value.trim() || "local",
          }),
        });
        const res = await api("/api/profile", {
          method: "PUT",
          body: JSON.stringify({
            name: $("onb-name").value.trim(),
            age: parseInt($("onb-age").value, 10) || 26,
            gender: $("onb-gender").value || "male",
            role: $("onb-role").value.trim() || "visiting PhD researcher at St. Petersburg University",
            onboarded: true,
          }),
        });
        state = res.state;
        renderHeader(state);
        renderChatList(state);
        $("onboarding-modal").classList.add("hidden");
        refreshHealth();
      } catch (err) {
        errBox.textContent = `Could not finish setup: ${err.message}`;
        errBox.classList.remove("hidden");
      }
    });

    refreshState().then(() => {
      if (state && state.user && state.user.onboarded === false) {
        openOnboarding();
      }
    });
    refreshHealth();
    setTimeout(runProactiveTick, 3500);
    setInterval(runProactiveTick, 180000);
  }

  init();
})();
