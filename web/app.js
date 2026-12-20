(() => {
  "use strict";

  const $ = (id) => document.getElementById(id);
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
  const openFolderBtn = $("open-folder");
  const openDownloadsBtn = $("open-downloads");
  const resultPath = $("result-path");
  const folderMsg = $("folder-msg");
  const btnHTML = btn.innerHTML;

  let activeToken = 0;
  let pollTimer = null;
  let shownJob = null;
  let viewMode = "vocals";
  let switchToken = 0;

  const modelValue = () => {
    const el = document.querySelector('input[name="model"]:checked');
    return el ? el.value : "gpu_dml";
  };

  const MODEL_LABELS = {
    gpu_dml: "GPU · Kim_Vocal_2",
    gpu_rocm: "GPU · ROCm htdemucs_ft",
    gpu_rocm_fast: "GPU · ROCm htdemucs",
    htdemucs_ft: "CPU · htdemucs_ft",
    htdemucs: "CPU · htdemucs",
  };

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
    folderMsg.hidden = true;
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
    const m = Math.floor(s / 60);
    const r = s % 60;
    return m + ":" + String(r).padStart(2, "0");
  }

  function fmtTiming(seconds) {
    if (!seconds) return "";
    const parts = [];
    for (const [key, label] of [["download", "下载"], ["extract", "提取"], ["separate", "分离"], ["mux", "合成"]]) {
      if (seconds[key] !== undefined && seconds[key] !== null) parts.push(label + " " + Number(seconds[key]).toFixed(1) + "s");
    }
    return parts.length ? "耗时：" + parts.join(" · ") : "";
  }

  function setLink(id, visible, href) {
    const a = $(id);
    if (visible && href) {
      a.hidden = false;
      a.href = href;
    } else {
      a.hidden = true;
      a.removeAttribute("href");
    }
  }

  function modeUrl(jobId, mode) {
    return `/api/jobs/${encodeURIComponent(jobId)}/${mode === "original" ? "original" : "video"}`;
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
    if (!shownJob || (mode === "original" && modeOriginal.disabled) || mode === viewMode) return;
    viewMode = mode;
    updateModeUI();
    const token = ++switchToken;
    const at = Number(player.currentTime) || 0;
    const wasPlaying = !player.paused && !player.ended;
    autoplayTip.hidden = true;
    player.addEventListener("loadedmetadata", () => {
      if (token !== switchToken) return;
      try {
        if (at > 0 && Number.isFinite(player.duration)) {
          player.currentTime = Math.min(at, Math.max(0, player.duration - 0.05));
        }
      } catch (_) { /* ignore seek failure */ }
      if (wasPlaying) {
        const p = player.play();
        if (p && typeof p.catch === "function") {
          p.catch(() => {
            autoplayTip.hidden = false;
            autoplayTip.textContent = "点一下播放按钮继续。";
          });
        }
      }
    }, { once: true });
    player.src = modeUrl(shownJob, mode);
    player.load();
  }

  async function openFolder(target) {
    folderMsg.hidden = true;
    folderMsg.classList.remove("err");
    let url = "/api/open-folder";
    let body = { target: "downloads" };
    if (target === "job") {
      if (!shownJob) return;
      url = `/api/jobs/${encodeURIComponent(shownJob)}/open-folder`;
      body = {};
    }
    try {
      const resp = await fetch(url, {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify(body),
      });
      let data = null;
      try { data = await resp.json(); } catch (_) { /* ignore */ }
      if (!resp.ok) throw new Error((data && data.error) || "打不开文件夹");
    } catch (err) {
      folderMsg.classList.add("err");
      folderMsg.textContent = "打开文件夹失败：" + (err && err.message ? err.message : err);
      folderMsg.hidden = false;
    }
  }

  function showResult(job) {
    if (shownJob === job.id) return;
    shownJob = job.id;
    const files = job.files || {};
    const id = encodeURIComponent(job.id);
    resultTitle.textContent = job.title || "处理完成";
    const bits = [];
    if (job.author) bits.push("@" + job.author);
    if (job.duration) bits.push(fmtDuration(job.duration));
    if (job.model) bits.push(MODEL_LABELS[job.model] || job.model);
    const timing = fmtTiming(job.seconds);
    if (timing) bits.push(timing);
    resultMeta.textContent = bits.join(" · ");
    autoplayTip.hidden = true;
    autoplayTip.textContent = "浏览器没有自动播放，点一下播放按钮即可。";
    folderMsg.hidden = true;
    resultPath.textContent = job.out_dir || "（请查看 out 文件夹）";
    modeOriginal.disabled = !job.has_original;
    modeOriginal.title = job.has_original ? "听原视频自带的声音" : "原视频缓存已被清理或不可用";
    viewMode = "vocals";
    switchToken++;
    updateModeUI();

    setLink("dl-mp4", !!files.video, `/api/jobs/${id}/file?variant=mp4`);
    setLink("dl-mkv", !!files.bypass_mkv, `/api/jobs/${id}/file?variant=mkv`);
    setLink("dl-wav", !!files.vocals_wav, `/api/jobs/${id}/file?variant=wav`);

    player.src = modeUrl(job.id, "vocals");
    player.load();
    resultCard.hidden = false;
    resultCard.scrollIntoView({ behavior: "smooth", block: "start" });
    const p = player.play();
    if (p && typeof p.catch === "function") {
      p.catch(() => { autoplayTip.hidden = false; });
    }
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
    const stage = job.message || (job.state === "queued" ? "排队中…" : "处理中…");
    setProgress(job.progress || 0, stage);
  }

  async function pollJob(token, jobId) {
    if (token !== activeToken) return;
    try {
      const resp = await fetch(`/api/jobs/${encodeURIComponent(jobId)}`, { cache: "no-store" });
      let data = null;
      try { data = await resp.json(); } catch (_) { /* ignore */ }
      if (!resp.ok) throw new Error((data && data.error) || `本地助手返回 HTTP ${resp.status}`);
      if (token !== activeToken) return;
      renderJob(data);
      if (data.state !== "done" && data.state !== "error") {
        pollTimer = setTimeout(() => pollJob(token, jobId), 550);
      }
    } catch (err) {
      if (token === activeToken) {
        showError("连接本地助手失败：" + (err && err.message ? err.message : err)
          + "\n请确认桌面的「抖音纯人声助手」还在运行（系统托盘里有小图标），然后重试。");
      }
    }
  }

  async function startJob(text, model) {
    const cleaned = String(text || "").trim();
    if (!cleaned) {
      showError("请先粘贴抖音链接或分享文本。");
      return;
    }
    const token = ++activeToken;
    clearTimeout(pollTimer);
    errorCard.hidden = true;
    resetResult();
    setBusy(true);
    statusCard.hidden = false;
    setProgress(1, "提交任务…");
    try {
      const resp = await fetch("/api/jobs", {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ text: cleaned, model: model || modelValue() }),
      });
      let data = null;
      try { data = await resp.json(); } catch (_) { /* ignore */ }
      if (!resp.ok) throw new Error((data && data.error) || `请求失败（HTTP ${resp.status}）`);
      if (token !== activeToken) return;
      pollJob(token, data.id);
    } catch (err) {
      if (token === activeToken) {
        showError((err && err.message ? err.message : err)
          + "\n若刚启动助手，请稍等一秒再点「只留人声」。");
      }
    }
  }

  async function loadExistingJob(jobId) {
    try {
      const resp = await fetch(`/api/jobs/${encodeURIComponent(jobId)}`, { cache: "no-store" });
      let data = null;
      try { data = await resp.json(); } catch (_) { /* ignore */ }
      if (!resp.ok) throw new Error((data && data.error) || `HTTP ${resp.status}`);
      if (data.state === "done") {
        statusCard.hidden = true;
        setBusy(false);
        showResult(data);
      } else if (data.state === "error") {
        showError(data.error || data.message || "处理失败");
      } else {
        setBusy(true);
        errorCard.hidden = true;
        statusCard.hidden = false;
        pollJob(++activeToken, jobId);
      }
    } catch (err) {
      showError("找不到这个处理结果（助手可能重启过）：" + (err && err.message ? err.message : err));
    }
  }

  btn.addEventListener("click", () => startJob(input.value, modelValue()));
  input.addEventListener("keydown", (ev) => {
    if (ev.key === "Enter" && (ev.ctrlKey || ev.metaKey)) {
      ev.preventDefault();
      startJob(input.value, modelValue());
    }
  });
  player.addEventListener("playing", () => { autoplayTip.hidden = true; });
  player.addEventListener("error", () => {
    if (!player.getAttribute("src")) return;
    autoplayTip.hidden = false;
    autoplayTip.textContent = "这个视频的编码浏览器无法直接播放；可以点另一个版本试试，或展开「下载 / 另存为」用 mpv 播放。";
  });
  modeVocals.addEventListener("click", () => setMode("vocals"));
  modeOriginal.addEventListener("click", () => setMode("original"));
  openFolderBtn.addEventListener("click", () => openFolder("job"));
  openDownloadsBtn.addEventListener("click", () => openFolder("downloads"));

  // 浏览器扩展会打开 /?url=<当前抖音地址>，这里自动开始。
  const initialParams = new URLSearchParams(location.search);
  const auto = initialParams.get("url");
  if (auto) {
    input.value = auto;
    try { history.replaceState(null, "", location.pathname); } catch (_) { /* ignore */ }
    startJob(auto, modelValue());
  } else if (initialParams.get("job")) {
    const existingJob = initialParams.get("job");
    try { history.replaceState(null, "", location.pathname); } catch (_) { /* ignore */ }
    loadExistingJob(existingJob);
  }
})();
