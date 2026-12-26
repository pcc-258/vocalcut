(() => {
  "use strict";

  const HELPER = "http://127.0.0.1:18765/";
  const BTN_ID = "dvocal-helper-btn";
  const TOAST_ID = "dvocal-helper-toast";
  const PANEL_ID = "dvocal-inline-panel";

  const state = {
    phase: "idle", // idle | processing | vocals | original
    mode: "vocals",
    jobId: null,
    expectedId: "",
    target: "",
    job: null,
    audio: null,
    video: null,
    audioCtx: null,
    graph: null,
    vocalGain: null,
    vocalSource: null,
    extraGraphs: new Set(),
    handlers: [],
    pollTimer: null,
    syncTimer: null,
    idTimer: null,
    blocked: false,
  };

  // ---------- generic helpers ----------
  function sendRuntime(msg) {
    return new Promise((resolve) => {
      try {
        chrome.runtime.sendMessage(msg, (resp) => {
          if (chrome.runtime.lastError) resolve(null);
          else resolve(resp);
        });
      } catch (_) {
        resolve(null);
      }
    });
  }

  function extractVideoId(text) {
    const m = String(text || "").match(/(?<!\d)(\d{19})(?!\d)/);
    return m ? m[1] : "";
  }

  function isVisible(el) {
    if (!el || !el.isConnected) return false;
    const r = el.getBoundingClientRect();
    return r.width > 0 && r.height > 0 && r.right > 0 && r.bottom > 0
      && r.left < innerWidth && r.top < innerHeight;
  }

  // Douyin's recommendation / following feeds expose the active slide with
  // [data-e2e="feed-active-video"] and its aweme id in data-e2e-vid.
  function activeFeedElement() {
    const els = [...document.querySelectorAll('[data-e2e="feed-active-video"]')].filter(isVisible);
    if (!els.length) return null;
    return els.find((el) => el.closest('[data-e2e="modal-video-container"]')) || els[0];
  }

  function activeFeedId() {
    const el = activeFeedElement();
    if (!el) return "";
    const id = el.getAttribute("data-e2e-vid") || "";
    return /^\d{19}$/.test(id) ? id : "";
  }

  function currentVideoId() {
    return activeFeedId() || extractVideoId(location.href) || "";
  }

  function getTarget() {
    const id = currentVideoId();
    return id ? "https://www.douyin.com/video/" + id : "";
  }

  function collectPageVideos() {
    const out = [];
    const seen = new Set();
    const add = (id, title) => {
      if (!/^\d{19}$/.test(id) || seen.has(id) || out.length >= 200) return;
      seen.add(id);
      out.push({
        id,
        url: "https://www.douyin.com/video/" + id,
        title: String(title || "").replace(/\s+/g, " ").trim().slice(0, 120),
      });
    };

    // Current feed slide first, then any preloaded feed slides.
    const active = activeFeedElement();
    if (active) add(active.getAttribute("data-e2e-vid") || "", (active.innerText || "").slice(0, 120));
    for (const el of document.querySelectorAll("[data-e2e-vid]")) {
      if (isVisible(el)) add(el.getAttribute("data-e2e-vid") || "", (el.innerText || "").slice(0, 120));
    }

    // List pages (collections, search results, profiles, playlists, sidebar).
    for (const a of document.querySelectorAll('a[href*="/video/"], a[href*="modal_id="]')) {
      const href = a.href || "";
      const id = extractVideoId(href);
      if (!id) continue;
      let title = (a.getAttribute("title") || a.getAttribute("aria-label") || a.innerText || "").trim();
      if (!title && a.parentElement) title = (a.parentElement.innerText || "").trim();
      const img = a.querySelector("img[alt]");
      if (!title && img) title = img.getAttribute("alt") || "";
      add(id, title);
    }
    return out;
  }

  function findActiveVideo() {
    let best = null;
    let bestScore = -1;
    for (const v of document.querySelectorAll("video")) {
      if (!isVisible(v)) continue;
      const r = v.getBoundingClientRect();
      const score = r.width * r.height
        + (v.paused ? 0 : 1e9) + (v.readyState >= 2 ? 1e8 : 0);
      if (score > bestScore) { bestScore = score; best = v; }
    }
    return best;
  }

  // ---------- page-level UI ----------
  function showToast(message, ms = 5200) {
    let el = document.getElementById(TOAST_ID);
    if (!el) {
      el = document.createElement("div");
      el.id = TOAST_ID;
      document.documentElement.appendChild(el);
    }
    el.textContent = message;
    el.classList.add("dv-show");
    clearTimeout(el._dvTimer);
    el._dvTimer = setTimeout(() => el.classList.remove("dv-show"), ms);
  }

  function hideToast() {
    const el = document.getElementById(TOAST_ID);
    if (el) el.classList.remove("dv-show");
  }

  function ensurePanel() {
    let panel = document.getElementById(PANEL_ID);
    if (panel) return panel;
    panel = document.createElement("div");
    panel.id = PANEL_ID;
    panel.className = "dv-inline-panel";
    panel.innerHTML = [
      '<div class="dv-inline-head">',
      '  <span class="dv-spin" aria-hidden="true"></span>',
      '  <span class="dv-inline-text">正在准备…</span>',
      '  <span class="dv-inline-pct"></span>',
      '</div>',
      '<div class="dv-inline-bar"><i></i></div>',
      '<div class="dv-inline-modes" hidden>',
      '  <button type="button" data-dv-mode="vocals">纯人声版</button>',
      '  <button type="button" data-dv-mode="original">原声版</button>',
      '  <button type="button" class="dv-inline-close" data-dv-action="close" title="退出并恢复原声">✕</button>',
      '</div>'
    ].join("");
    panel.querySelectorAll("[data-dv-mode]").forEach((b) => {
      b.addEventListener("click", () => {
        setInlineMode(b.getAttribute("data-dv-mode"));
      });
    });
    const closeBtn = panel.querySelector('[data-dv-action="close"]');
    if (closeBtn) closeBtn.addEventListener("click", () => {
      endInline();
      showToast("已退出内嵌人声模式，恢复抖音原声。", 3600);
    });
    document.documentElement.appendChild(panel);
    return panel;
  }

  function setProcessingPanel(msg, pct) {
    const panel = ensurePanel();
    panel.hidden = false;
    panel.classList.remove("dv-active");
    panel.querySelector(".dv-inline-text").textContent = msg || "处理中…";
    const p = Math.max(0, Math.min(100, Number(pct) || 0));
    panel.querySelector(".dv-inline-pct").textContent = p + "%";
    panel.querySelector(".dv-inline-bar i").style.width = p + "%";
    const modes = panel.querySelector(".dv-inline-modes");
    if (modes) modes.hidden = true;
    const bar = panel.querySelector(".dv-inline-bar");
    if (bar) bar.hidden = false;
    const spin = panel.querySelector(".dv-spin");
    if (spin) spin.hidden = false;
    hideToast();
  }

  function updateActivePanel() {
    const panel = document.getElementById(PANEL_ID);
    if (!panel) return;
    panel.hidden = false;
    panel.classList.add("dv-active");
    panel.querySelector(".dv-inline-text").textContent =
      state.mode === "vocals" ? "内嵌人声模式 · 纯人声版" : "内嵌人声模式 · 原声版";
    panel.querySelector(".dv-inline-pct").textContent = "";
    const bar = panel.querySelector(".dv-inline-bar");
    if (bar) bar.hidden = true;
    const spin = panel.querySelector(".dv-spin");
    if (spin) spin.hidden = true;
    const modes = panel.querySelector(".dv-inline-modes");
    if (modes) modes.hidden = false;
    panel.querySelectorAll("[data-dv-mode]").forEach((b) => {
      const active = b.getAttribute("data-dv-mode") === state.mode;
      b.classList.toggle("dv-active", active);
      b.setAttribute("aria-pressed", String(active));
    });
  }

  function hidePanel() {
    const panel = document.getElementById(PANEL_ID);
    if (panel) panel.hidden = true;
  }

  function clearInlineTimers() {
    clearTimeout(state.pollTimer);
    clearInterval(state.syncTimer);
    clearInterval(state.idTimer);
    state.pollTimer = null;
    state.syncTimer = null;
    state.idTimer = null;
  }

  // ---------- audio sync (Web Audio routing; never writes video.muted) ----------
  // The original <video> is routed through a shared Web Audio graph. Vocal
  // mode zeroes the original gain and plays the separated vocal WAV through a
  // second Web Audio node. Thus we do not mute the video element, so Douyin's
  // own mute state is not changed or carried over to the next feed video.
  const videoGraphs = new WeakMap();

  function ensureAudioContext() {
    if (!state.audioCtx) {
      const Ctx = window.AudioContext || window.webkitAudioContext;
      if (!Ctx) throw new Error("浏览器不支持 Web Audio");
      state.audioCtx = new Ctx();
    }
    if (state.audioCtx.state === "suspended") state.audioCtx.resume().catch(() => {});
    return state.audioCtx;
  }

  function ensureVideoGraph(video) {
    let graph = videoGraphs.get(video);
    if (graph) return graph;
    const ctx = ensureAudioContext();
    let source;
    try { source = ctx.createMediaElementSource(video); } catch (_) { return null; }
    const originalGain = ctx.createGain();
    originalGain.gain.value = 1;
    source.connect(originalGain);
    originalGain.connect(ctx.destination);
    graph = { video, source, originalGain };
    videoGraphs.set(video, graph);
    return graph;
  }

  function applyAudioGains() {
    const active = state.phase === "vocals" || state.phase === "original";
    const vocalsOn = active && state.mode === "vocals";
    if (state.graph) {
      try { state.graph.originalGain.gain.value = vocalsOn ? 0 : 1; } catch (_) { /* ignore */ }
    }
    if (state.vocalGain) {
      // Respect a mute the user clicked in Douyin's own player; we never set it.
      const audible = vocalsOn && !!state.video && !state.video.muted;
      try { state.vocalGain.gain.value = audible ? 1 : 0; } catch (_) { /* ignore */ }
    }
    gateOtherPlayingVideos(active);
    const panel = document.getElementById(PANEL_ID);
    if (panel) {
      const dbg = active ? {
        mode: state.mode,
        ctx: state.audioCtx ? state.audioCtx.state : "",
        muted: state.video ? !!state.video.muted : null,
        orig: state.graph ? Number(state.graph.originalGain.gain.value) : null,
        vocal: state.vocalGain ? Number(state.vocalGain.gain.value) : null,
      } : null;
      try { panel.dataset.audio = dbg ? JSON.stringify(dbg) : ""; } catch (_) { /* ignore */ }
    }
  }

  // Recommendation feeds can keep a second <video> (preload / blurred layer)
  // playing in the page. Intercept every playing video so only our chosen
  // video's routed audio is audible; restore their gain when exiting.
  function gateOtherPlayingVideos(active) {
    if (!active) return;
    for (const v of document.querySelectorAll("video")) {
      if (v === state.video || v.paused || v.ended) continue;
      let g = videoGraphs.get(v);
      if (!g) {
        try { g = ensureVideoGraph(v); } catch (_) { g = null; }
      }
      if (g) state.extraGraphs.add(g);
    }
    for (const g of state.extraGraphs) {
      if (g.video === state.video) continue;
      try { g.originalGain.gain.value = 0; } catch (_) { /* ignore */ }
    }
  }

  function unbindVideo() {
    if (state.graph) {
      try { state.graph.originalGain.gain.value = 1; } catch (_) { /* ignore */ }
      state.graph = null;
    }
    if (state.video) {
      for (const [type, fn] of state.handlers) {
        try { state.video.removeEventListener(type, fn); } catch (_) { /* ignore */ }
      }
    }
    state.handlers = [];
    state.video = null;
  }

  function onAudioRejected() {
    if (state.blocked) return;
    state.blocked = true;
    showToast("浏览器阻止了自动播放：点一下抖音播放器的播放按钮，或点面板里的「纯人声版」重试。", 6500);
  }

  function alignAudio() {
    const a = state.audio;
    const v = state.video;
    if (!a || !v) return;
    try { a.currentTime = v.currentTime || 0; } catch (_) { /* ignore */ }
    try {
      a.volume = v.volume;
      a.playbackRate = v.playbackRate || 1;
    } catch (_) { /* ignore */ }
  }

  function attachVideoHandlers(video) {
    const add = (type, fn) => {
      video.addEventListener(type, fn);
      state.handlers.push([type, fn]);
    };
    add("play", () => {
      if (state.mode === "vocals" && state.audio) {
        state.blocked = false;
        alignAudio();
        applyAudioGains();
        const p = state.audio.play();
        if (p && p.catch) p.catch(onAudioRejected);
      }
    });
    add("pause", () => { if (state.audio && !state.audio.paused) state.audio.pause(); });
    add("seeking", alignAudio);
    add("seeked", alignAudio);
    add("ratechange", () => { if (state.audio) state.audio.playbackRate = video.playbackRate || 1; });
    add("volumechange", () => {
      if (state.mode === "vocals" && state.audio) state.audio.volume = video.volume;
      applyAudioGains();
    });
    add("ended", () => { if (state.audio && !state.audio.paused) state.audio.pause(); });
  }

  function bindInstanceToVideo(video) {
    unbindVideo();
    state.video = video;
    attachVideoHandlers(video);
    let graph = null;
    try { graph = ensureVideoGraph(video); } catch (_) { graph = null; }
    if (!graph) {
      state.video = null;
      state.handlers = [];
      showToast("无法接管这条视频的音频（浏览器不支持 Web Audio，或视频跨域受限）。已保持原声。", 6000);
      return false;
    }
    state.graph = graph;
    applyAudioGains();
    alignAudio();
    if (state.mode === "vocals" && !video.paused && state.audio) {
      const p = state.audio.play();
      if (p && p.catch) p.catch(onAudioRejected);
    }
    return true;
  }

  function syncTick() {
    const a = state.audio;
    const v = state.video;
    if (!a || !v || state.phase === "idle") return;
    if (state.mode !== "vocals") return;
    if (!v.isConnected) return;
    try { a.volume = v.volume; a.playbackRate = v.playbackRate || 1; } catch (_) { /* ignore */ }
    if (v.paused) {
      if (!a.paused) a.pause();
    } else {
      const drift = Math.abs((a.currentTime || 0) - (v.currentTime || 0));
      if (drift > 0.35) alignAudio();
      if (a.paused && !state.blocked) {
        const p = a.play();
        if (p && p.catch) p.catch(onAudioRejected);
      }
    }
    applyAudioGains();
  }

  function idTick() {
    if (state.phase !== "vocals" && state.phase !== "original") return;
    const cur = currentVideoId();
    if (state.expectedId && cur !== state.expectedId) {
      endInline();
      showToast(
        cur
          ? "已切换到另一条视频，恢复原声。再点「♪ 纯人声」可处理这条。"
          : "已切换到直播或非视频内容，已退出人声模式并恢复原声。",
        5800,
      );
      return;
    }
    const v = findActiveVideo();
    if (v && v !== state.video && state.audio) {
      // The same video was re-rendered by Douyin's SPA: rebind and keep the mode.
      if (bindInstanceToVideo(v)) {
        updateActivePanel();
      } else {
        endInline();
      }
    } else if (state.video && !state.video.isConnected) {
      endInline();
      showToast("视频播放器已重新加载，已退出人声模式。", 4800);
    }
  }

  function setInlineMode(mode) {
    if (mode !== "vocals" && mode !== "original") return;
    if (!state.video || !state.audio) return;
    state.blocked = false;
    if (mode === "original") {
      state.mode = "original";
      state.audio.pause();
    } else {
      state.mode = "vocals";
      alignAudio();
      if (!state.video.paused) {
        const p = state.audio.play();
        if (p && p.catch) p.catch(onAudioRejected);
      }
    }
    applyAudioGains();
    updateActivePanel();
  }

  function endInline() {
    clearInlineTimers();
    for (const g of state.extraGraphs) {
      try { g.originalGain.gain.value = 1; } catch (_) { /* ignore */ }
    }
    state.extraGraphs.clear();
    if (state.vocalGain) {
      try { state.vocalGain.gain.value = 0; } catch (_) { /* ignore */ }
    }
    if (state.audio) {
      try { state.audio.pause(); } catch (_) { /* ignore */ }
      try {
        state.audio.removeAttribute("src");
        state.audio.load();
      } catch (_) { /* ignore */ }
    }
    try { if (state.vocalSource) state.vocalSource.disconnect(); } catch (_) { /* ignore */ }
    try { if (state.vocalGain) state.vocalGain.disconnect(); } catch (_) { /* ignore */ }
    if (state.graph) {
      try { state.graph.originalGain.gain.value = 1; } catch (_) { /* ignore */ }
    }
    unbindVideo();
    state.audio = null;
    state.vocalGain = null;
    state.vocalSource = null;
    state.phase = "idle";
    state.mode = "vocals";
    state.jobId = null;
    state.expectedId = "";
    state.target = "";
    state.job = null;
    state.blocked = false;
    hidePanel();
  }

  function activateInline(jobId) {
    const video = findActiveVideo();
    if (!video) {
      endInline();
      showToast("找不到正在播放的视频，无法切换人声版。结果已保存在助手成品目录。", 6000);
      return;
    }
    let audio;
    let source;
    let gain;
    try {
      const ctx = ensureAudioContext();
      audio = new Audio();
      audio.crossOrigin = "anonymous";
      audio.preload = "auto";
      audio.src = HELPER + "api/jobs/" + encodeURIComponent(jobId) + "/audio";
      source = ctx.createMediaElementSource(audio);
      gain = ctx.createGain();
      gain.gain.value = 0;
      source.connect(gain);
      gain.connect(ctx.destination);
    } catch (err) {
      endInline();
      showToast("无法建立人声音轨（浏览器不支持 Web Audio，或当前页面音频路由受限）。请刷新页面后再试。", 6500);
      return;
    }
    audio.volume = video.volume;
    audio.playbackRate = video.playbackRate || 1;
    audio.addEventListener("error", () => {
      if (state.audio === audio) showToast("人声音轨加载失败：可点「原声版」恢复，或稍后重试。", 6000);
    });
    state.audio = audio;
    state.vocalSource = source;
    state.vocalGain = gain;
    state.mode = "vocals";
    state.phase = "vocals";
    state.blocked = false;
    // User explicitly asked for vocal audio: if Douyin was muted, turn sound
    // ON once. We never set muted=true, so this one-way change cannot make the
    // next feed video silent the way the old implementation did.
    if (video.muted) {
      try { video.muted = false; } catch (_) { /* ignore */ }
    }
    if (!bindInstanceToVideo(video)) {
      endInline();
      return;
    }
    const kick = () => {
      if (state.audio !== audio) return;
      alignAudio();
      if (!video.paused) {
        const p = audio.play();
        if (p && p.catch) p.catch(onAudioRejected);
      }
    };
    if (audio.readyState >= 1) kick();
    else audio.addEventListener("loadedmetadata", kick, { once: true });
    state.syncTimer = setInterval(syncTick, 450);
    state.idTimer = setInterval(idTick, 1100);
    updateActivePanel();
  }

  // ---------- separation job for the in-page experience ----------
  function handleStartError(err) {
    endInline();
    if (err === "helper_down") {
      showToast("本地助手还没启动：先双击桌面上的「抖音纯人声助手」图标，看到任务栏右下角的小麦克风后，再点一次。", 7000);
    } else if (err === "no_target") {
      showToast("没有检测到当前视频。请先点开一条视频再试。", 5200);
    } else {
      showToast("处理失败：" + (err || "未知错误"), 7000);
    }
  }

  function pollInline() {
    if (state.phase !== "processing") return;
    sendRuntime({ type: "DV_INLINE_POLL", jobId: state.jobId }).then((resp) => {
      if (state.phase !== "processing") return;
      if (!resp || !resp.ok) {
        handleStartError(resp && resp.error);
        return;
      }
      const job = resp.job || {};
      if (job.state === "error") {
        handleStartError(job.error || job.message || "处理失败");
        return;
      }
      if (job.state === "done") {
        state.job = job;
        const nowId = currentVideoId();
        if (nowId && state.expectedId && nowId !== state.expectedId) {
          endInline();
          showToast("原视频已不在播放，结果已自动保存到成品目录。需要时对当前视频再点一次「♪ 纯人声」。", 6000);
          return;
        }
        activateInline(job.id);
        return;
      }
      const pct = Math.max(0, Math.min(100, Number(job.progress) || 0));
      setProcessingPanel(job.message || "正在分离人声…", pct);
      state.pollTimer = setTimeout(pollInline, 700);
    });
  }

  function startInline(target) {
    if (state.phase === "processing") {
      showToast("正在处理上一条视频，请稍候…", 3000);
      return;
    }
    if (state.phase === "vocals" || state.phase === "original") {
      showToast("当前视频已在页内人声模式中。可用面板切换原声/人声或退出。", 3600);
      return;
    }
    let id = extractVideoId(target);
    const pageId = currentVideoId();
    if (!id) id = pageId;
    if (!id) {
      showToast("当前页面没有检测到视频 ID。请先点开一条视频（让地址栏出现 modal_id），或使用扩展弹窗粘贴分享链接。", 6000);
      return;
    }
    state.expectedId = id;
    state.target = "https://www.douyin.com/video/" + id;
    state.jobId = null;
    state.job = null;
    state.mode = "vocals";
    state.phase = "processing";
    state.blocked = false;
    setProcessingPanel("正在提交…", 1);
    sendRuntime({ type: "DV_INLINE_START", target: state.target, model: "gpu_rocm_fast" }).then((resp) => {
      if (state.phase !== "processing") return;
      if (!resp || !resp.ok) {
        handleStartError(resp && resp.error);
        return;
      }
      state.jobId = resp.jobId;
      setProcessingPanel("正在解析并下载视频…", 3);
      state.pollTimer = setTimeout(pollInline, 500);
    });
  }

  // ---------- floating button ----------
  function openHelper() {
    if (!chrome.runtime || !chrome.runtime.sendMessage) {
      showToast("扩展刚更新过：请先刷新这个抖音页面，再点「♪ 纯人声」。");
      return;
    }
    const target = getTarget();
    if (target) {
      startInline(target);
      return;
    }
    // No video id (e.g. a non-video page): open the normal helper page.
    sendRuntime({ type: "DV_OPEN_HELPER", target: "" }).then((resp) => {
      if (!resp || !resp.ok) {
        if (resp && resp.error === "helper_down") {
          showToast("本地助手还没启动：先双击桌面上的「抖音纯人声助手」图标，看到托盘小麦克风后再试。", 6500);
        } else {
          showToast("打开本地助手失败：" + ((resp && resp.error) || "请刷新页面后重试"));
        }
      }
    });
  }

  // The floating button is hidden by default (it used to cover Douyin's own
  // volume/controls). The popup toggle writes chrome.storage.local and can
  // bring it back; when shown it can be dragged anywhere and hidden with ×.
  const FAB_HIDDEN_KEY = "dvFabHidden";
  const FAB_POS_KEY = "dvFabPos";
  let fabEnabled = false;
  let fabPrefsLoaded = false;
  let fabPos = null;

  function clampFabPos(x, y, btn) {
    const w = btn.offsetWidth || 100;
    const h = btn.offsetHeight || 40;
    return {
      x: Math.round(Math.max(4, Math.min(Number(x) || 0, Math.max(4, innerWidth - w - 4)))),
      y: Math.round(Math.max(4, Math.min(Number(y) || 0, Math.max(4, innerHeight - h - 4)))),
    };
  }

  function applyFabPos(btn, pos) {
    if (!pos || !Number.isFinite(pos.x) || !Number.isFinite(pos.y)) return;
    const p = clampFabPos(pos.x, pos.y, btn);
    btn.style.left = p.x + "px";
    btn.style.top = p.y + "px";
    btn.style.right = "auto";
    btn.style.bottom = "auto";
  }

  function saveFabPos(pos) {
    try { chrome.storage.local.set({ [FAB_POS_KEY]: pos }); } catch (_) { /* ignore */ }
  }

  function hideFabByUser() {
    try { chrome.storage.local.set({ [FAB_HIDDEN_KEY]: true }); } catch (_) { /* ignore */ }
    fabEnabled = false;
    const el = document.getElementById(BTN_ID);
    if (el) el.remove();
    showToast("已隐藏悬浮按钮。想再显示：点扩展图标 → 勾选「在抖音页面显示悬浮按钮」。", 6000);
  }

  function makeButton() {
    const btn = document.createElement("button");
    btn.id = BTN_ID;
    btn.type = "button";
    btn.title = "点一下：把当前视频发给本机助手，去掉背景音乐只保留人声。可拖动；点右上角 × 隐藏（扩展弹窗里可重新开启）。";
    btn.innerHTML = '<span class="dv-note">♪</span><span class="dv-text">纯人声</span>'
      + '<span class="dv-x" role="button" aria-label="隐藏悬浮按钮" title="隐藏悬浮按钮">×</span>';

    let drag = null;
    let justDragged = false;
    const endDrag = (ev) => {
      if (!drag) return;
      const moved = drag.moved;
      drag = null;
      btn.classList.remove("dv-dragging");
      try { btn.releasePointerCapture(ev.pointerId); } catch (_) { /* ignore */ }
      if (moved) {
        saveFabPos(fabPos);
        justDragged = true;
        setTimeout(() => { justDragged = false; }, 0);
      }
    };

    btn.addEventListener("pointerdown", (ev) => {
      ev.stopPropagation();
      if (ev.button !== 0 || ev.target.closest(".dv-x")) return;
      const r = btn.getBoundingClientRect();
      drag = {
        id: ev.pointerId, startX: ev.clientX, startY: ev.clientY,
        left: r.left, top: r.top, moved: false,
      };
      try { btn.setPointerCapture(ev.pointerId); } catch (_) { /* ignore */ }
    });
    btn.addEventListener("pointermove", (ev) => {
      if (!drag || drag.id !== ev.pointerId) return;
      const dx = ev.clientX - drag.startX;
      const dy = ev.clientY - drag.startY;
      if (!drag.moved && Math.hypot(dx, dy) < 5) return;
      drag.moved = true;
      btn.classList.add("dv-dragging");
      fabPos = clampFabPos(drag.left + dx, drag.top + dy, btn);
      applyFabPos(btn, fabPos);
      ev.preventDefault();
    });
    btn.addEventListener("pointerup", endDrag);
    btn.addEventListener("pointercancel", endDrag);
    btn.addEventListener("mousedown", (ev) => ev.stopPropagation());
    btn.addEventListener("click", (ev) => {
      ev.preventDefault();
      ev.stopPropagation();
      if (justDragged) {
        justDragged = false;
        return;
      }
      if (ev.target.closest(".dv-x")) {
        hideFabByUser();
        return;
      }
      openHelper();
    });
    return btn;
  }

  function ensureButton() {
    if (!fabPrefsLoaded || !fabEnabled) return;
    if (document.getElementById(BTN_ID)) return;
    const host = document.body || document.documentElement;
    if (!host) return;
    const btn = makeButton();
    host.appendChild(btn);
    applyFabPos(btn, fabPos);
  }

  function loadFabPrefs() {
    try {
      chrome.storage.local.get([FAB_HIDDEN_KEY, FAB_POS_KEY], (data) => {
        if (chrome.runtime.lastError) {
          fabPrefsLoaded = true;
          return;
        }
        // undefined = fresh install: hidden by default.
        fabEnabled = data[FAB_HIDDEN_KEY] === false;
        const p = data[FAB_POS_KEY];
        fabPos = p && Number.isFinite(p.x) && Number.isFinite(p.y) ? p : null;
        fabPrefsLoaded = true;
        ensureButton();
      });
    } catch (_) {
      fabPrefsLoaded = true;
    }
  }

  try {
    chrome.storage.onChanged.addListener((changes, area) => {
      if (area !== "local") return;
      if (changes[FAB_HIDDEN_KEY]) {
        fabEnabled = changes[FAB_HIDDEN_KEY].newValue === false;
        if (fabEnabled) {
          ensureButton();
        } else {
          const el = document.getElementById(BTN_ID);
          if (el) el.remove();
        }
      }
      if (changes[FAB_POS_KEY]) {
        const p = changes[FAB_POS_KEY].newValue;
        fabPos = p && Number.isFinite(p.x) && Number.isFinite(p.y) ? p : null;
        const btn = document.getElementById(BTN_ID);
        if (btn && fabPos) applyFabPos(btn, fabPos);
      }
    });
  } catch (_) { /* extension context may have been invalidated by a reload */ }

  window.addEventListener("resize", () => {
    const btn = document.getElementById(BTN_ID);
    if (btn && fabPos) applyFabPos(btn, fabPos);
  });

  // ---------- messages from the extension popup ----------
  try {
    chrome.runtime.onMessage.addListener((msg, _sender, sendResponse) => {
      if (!msg) return;
      if (msg.type === "DV_GET_TARGET") {
        sendResponse({ target: getTarget(), pageTitle: document.title || "" });
        return;
      }
      if (msg.type === "DV_GET_LIST") {
        sendResponse({ videos: collectPageVideos() });
        return;
      }
      if (msg.type === "DV_START_INLINE") {
        startInline(typeof msg.target === "string" ? msg.target : "");
        sendResponse({ ok: true });
      }
    });
  } catch (_) { /* extension context may have been invalidated by a reload */ }

  // 抖音是 SPA，页面切换时会重绘 DOM；定时补回按钮（仅在用户开启时）。
  const timer = setInterval(ensureButton, 1200);
  window.addEventListener("pagehide", () => { clearInterval(timer); endInline(); }, { once: true });
  if (document.readyState === "loading") {
    document.addEventListener("DOMContentLoaded", loadFabPrefs, { once: true });
  } else {
    loadFabPrefs();
  }
})();
