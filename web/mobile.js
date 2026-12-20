(() => {
  "use strict";

  const $ = (id) => document.getElementById(id);
  const params = new URLSearchParams(location.search);
  let token = params.get("t") || "";
  try {
    if (token) localStorage.setItem("vocalcut_mobile_token", token);
    else token = localStorage.getItem("vocalcut_mobile_token") || "";
    if (params.get("t")) history.replaceState(null, "", location.pathname);
  } catch (_) { /* ignore storage errors */ }

  const input = $("url-input");
  const btn = $("submit-btn");
  const statusCard = $("status-card");
  const stageEl = $("status-stage");
  const pctEl = $("status-pct");
  const bar = document.querySelector(".bar");
  const barFill = $("bar-fill");
  const errorCard = $("error-card");
  const errorText = $("error-text");
  const resultCard = $("result-card");
  const resultTitle = $("result-title");
  const resultMeta = $("result-meta");
  const player = $("player");
  const autoplayTip = $("autoplay-tip");
  const modeVocals = $("mode-vocals");
  const modeOriginal = $("mode-original");
  const modeHint = $("mode-hint");
  const savePath = $("save-path");
  const dlMp4 = $("dl-mp4");
  const btnHTML = btn.innerHTML;

  let activeToken = 0;
  let pollTimer = null;
  let shownJob = null;
  let viewMode = "vocals";
  let switchToken = 0;

  const MODEL_LABELS = {
    gpu_dml: "GPU · Kim_Vocal_2",
    gpu_rocm: "GPU · ROCm htdemucs_ft",
    gpu_rocm_fast: "GPU · ROCm htdemucs",
    htdemucs_ft: "CPU · htdemucs_ft",
    htdemucs: "CPU · htdemucs",
  };

  async function api(path, options) {
    const opt = Object.assign({}, options || {});
    opt.headers = Object.assign({}, opt.headers || {}, { "X-VocalCut-Token": token });
    opt.cache = "no-store";
    const resp = await fetch(path, opt);
    let data = null;
    try { data = await resp.json(); } catch (_) { /* ignore */ }
    if (resp.status === 401) {
      throw new Error("手机配对码无效或过期。请回到电脑的「存储与设置」页，用手机重新扫描「手机局域网访问」的二维码。");
    }
    if (!resp.ok) throw new Error((data && data.error) || ("请求失败 HTTP " + resp.status));
    return data;
  }

  function mediaUrl(jobId, mode) {
    const tail = mode === "original" ? "original" : "video";
    return "/api/jobs/" + encodeURIComponent(jobId) + "/" + tail + "?t=" + encodeURIComponent(token);
  }

  function setBusy(busy) {
    btn.disabled = busy;
    btn.innerHTML = busy ? "处理中…" : btnHTML;
  }

  function setProgress(pct, stage) {
    pct = Math.max(0, Math.min(100, Number(pct) || 0));
    barFill.style.width = pct + "%";
    bar.setAttribute("aria-valuenow", String(pct));
    pctEl.textContent = pct + "%";
    stageEl.textContent = stage || "处理中…";
  }

  function resetResult() {
    switchToken++;
    player.pause();
    player.removeAttribute("src");
    player.load();
    shownJob = null;
    viewMode = "vocals";
    resultCard.hidden = true;
    autoplayTip.hidden = true;
  }

  function showError(message) {
    clearTimeout(pollTimer);
    statusCard.hidden = true;
    resultCard.hidden = true;
    errorText.textContent = String(message || "未知错误");
    errorCard.hidden = false;
    errorCard.scrollIntoView({ behavior: "smooth", block: "nearest" });
    setBusy(false);
  }

  function fmtDuration(seconds) {
    const s = Math.max(0, Math.round(Number(seconds) || 0));
    return Math.floor(s / 60) + ":" + String(s % 60).padStart(2, "0");
  }

  function updateModeUI() {
    const isVocals = viewMode === "vocals";
    modeVocals.classList.toggle("active", isVocals);
    modeVocals.setAttribute("aria-pressed", String(isVocals));
    modeOriginal.classList.toggle("active", !isVocals);
    modeOriginal.setAttribute("aria-pressed", String(!isVocals));
    modeHint.textContent = isVocals ? "当前播放：仅保留人声" : "当前播放：原视频自带声音";
  }

  function setMode(mode) {
    if (!shownJob || mode === viewMode) return;
    if (mode === "original" && modeOriginal.disabled) return;
    viewMode = mode;
    updateModeUI();
    const tokenNow = ++switchToken;
    const at = Number(player.currentTime) || 0;
    const wasPlaying = !player.paused && !player.ended;
    autoplayTip.hidden = true;
    player.addEventListener("loadedmetadata", () => {
      if (tokenNow !== switchToken) return;
      try {
        if (at > 0 && Number.isFinite(player.duration)) {
          player.currentTime = Math.min(at, Math.max(0, player.duration - 0.05));
        }
      } catch (_) { /* ignore */ }
      if (wasPlaying) {
        const p = player.play();
        if (p && typeof p.catch === "function") p.catch(() => { autoplayTip.hidden = false; autoplayTip.textContent = "点一下播放按钮继续。"; });
      }
    }, { once: true });
    player.src = mediaUrl(shownJob, mode);
    player.load();
  }

  function showResult(job) {
    if (shownJob === job.id) return;
    shownJob = job.id;
    const bits = [];
    if (job.author) bits.push("@" + job.author);
    if (job.duration) bits.push(fmtDuration(job.duration));
    if (job.model) bits.push(MODEL_LABELS[job.model] || job.model);
    resultTitle.textContent = job.title || "处理完成";
    resultMeta.textContent = bits.join(" · ");
    autoplayTip.hidden = true;
    autoplayTip.textContent = "浏览器没有自动播放，点一下播放按钮即可。";
    savePath.textContent = "out\\" + (job.out_dir || "").split(/[\\/]/).pop() || "out\\";
    modeOriginal.disabled = !job.has_original;
    modeOriginal.title = job.has_original ? "听原视频自带的声音" : "原视频缓存已被清理或不可用";
    viewMode = "vocals";
    switchToken++;
    updateModeUI();
    if (job.files && job.files.video) {
      dlMp4.hidden = false;
      dlMp4.href = "/api/jobs/" + encodeURIComponent(job.id) + "/file?variant=mp4&t=" + encodeURIComponent(token);
    } else {
      dlMp4.hidden = true;
    }
    player.src = mediaUrl(job.id, "vocals");
    player.load();
    resultCard.hidden = false;
    resultCard.scrollIntoView({ behavior: "smooth", block: "start" });
    const p = player.play();
    if (p && typeof p.catch === "function") p.catch(() => { autoplayTip.hidden = false; });
  }

  function renderJob(job) {
    if (job.state === "error") {
      showError(job.error || job.message || "处理失败");
      return;
    }
    if (job.state === "done") {
      statusCard.hidden = true;
      setBusy(false);
      showResult(job);
      return;
    }
    statusCard.hidden = false;
    errorCard.hidden = true;
    setProgress(job.progress || 0, job.message || (job.state === "queued" ? "排队中…" : "处理中…"));
  }

  async function pollJob(tokenNow, jobId) {
    if (tokenNow !== activeToken) return;
    try {
      const job = await api("/api/jobs/" + encodeURIComponent(jobId));
      if (tokenNow !== activeToken) return;
      renderJob(job);
      if (job.state !== "done" && job.state !== "error") {
        pollTimer = setTimeout(() => pollJob(tokenNow, jobId), 700);
      }
    } catch (err) {
      if (tokenNow === activeToken) {
        showError((err && err.message ? err.message : err) + "\n请确认电脑上的 VocalCut 助手还在运行、手机与电脑在同一个 Wi-Fi。");
      }
    }
  }

  async function startJob() {
    const cleaned = String(input.value || "").trim();
    if (!cleaned) {
      showError("请先粘贴抖音分享链接或分享文本。");
      return;
    }
    if (!token) {
      showError("缺少手机配对访问码。请在电脑的「存储与设置」页找到「手机局域网访问」，用手机重新扫描二维码。");
      return;
    }
    const tokenNow = ++activeToken;
    clearTimeout(pollTimer);
    errorCard.hidden = true;
    resetResult();
    setBusy(true);
    statusCard.hidden = false;
    setProgress(1, "提交任务…");
    try {
      const data = await api("/api/jobs", {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ text: cleaned, model: "gpu_dml" }),
      });
      if (tokenNow !== activeToken) return;
      pollJob(tokenNow, data.id);
    } catch (err) {
      if (tokenNow === activeToken) showError(err && err.message ? err.message : err);
    }
  }

  btn.addEventListener("click", startJob);
  input.addEventListener("keydown", (ev) => {
    if (ev.key === "Enter" && (ev.ctrlKey || ev.metaKey)) {
      ev.preventDefault();
      startJob();
    }
  });
  player.addEventListener("playing", () => { autoplayTip.hidden = true; });
  player.addEventListener("error", () => {
    if (!player.getAttribute("src")) return;
    autoplayTip.hidden = false;
    autoplayTip.textContent = "这个视频的编码手机浏览器无法直接播放；可以在电脑上查看成品，或用电脑「下载 / 另存为」后用外部播放器。";
  });
  modeVocals.addEventListener("click", () => setMode("vocals"));
  modeOriginal.addEventListener("click", () => setMode("original"));
})();
