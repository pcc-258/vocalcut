/* Popup: a clear two-step guide plus "process current video". */
const HELPER = "http://127.0.0.1:18765/";
const $ = (id) => document.getElementById(id);

let activeTab = null;
let helperOk = false;
let target = "";
let pageVideos = [];
const selected = new Set();

function hasVideoId(text) {
  return /(?<!\d)\d{19}(?!\d)/.test(String(text || ""));
}

function isDouyin(url) {
  return /^https:\/\/([a-z0-9-]+\.)*douyin\.com\//i.test(String(url || ""));
}

function showMessage(text, kind) {
  const el = $("message");
  el.textContent = text;
  el.className = "message" + (kind === "ok" ? " ok" : "");
  el.hidden = false;
}

function hideMessage() {
  $("message").hidden = true;
}

async function checkHelper() {
  try {
    const resp = await fetch(HELPER + "api/health", { cache: "no-store" });
    if (!resp.ok) return false;
    const data = await resp.json();
    return !!data && data.name === "douyin-vocals";
  } catch (_) {
    return false;
  }
}

function askContentForTarget(tabId) {
  return new Promise((resolve) => {
    try {
      chrome.tabs.sendMessage(tabId, { type: "DV_GET_TARGET" }, (resp) => {
        if (chrome.runtime.lastError || !resp) resolve("");
        else resolve(typeof resp.target === "string" ? resp.target : "");
      });
    } catch (_) {
      resolve("");
    }
  });
}

function askContentForList(tabId) {
  return new Promise((resolve) => {
    try {
      chrome.tabs.sendMessage(tabId, { type: "DV_GET_LIST" }, (resp) => {
        if (chrome.runtime.lastError || !resp || !Array.isArray(resp.videos)) resolve([]);
        else resolve(resp.videos);
      });
    } catch (_) {
      resolve([]);
    }
  });
}

function updateBatchButton() {
  const n = selected.size;
  $("btn-batch-go").textContent = "处理选中的 " + n + " 条";
  $("btn-batch-go").disabled = n === 0;
  $("btn-batch-all").textContent = n === pageVideos.length && n > 0 ? "取消全选" : "全选";
}

function renderBatch(videos) {
  pageVideos = (Array.isArray(videos) ? videos : []).slice(0, 100);
  selected.clear();
  const show = helperOk && pageVideos.length >= 2;
  $("sec-batch").hidden = !show;
  if (!show) return;
  $("batch-count").textContent = String(pageVideos.length);
  const list = $("batch-list");
  list.replaceChildren();
  for (const v of pageVideos) {
    const label = document.createElement("label");
    label.className = "batch-item";
    const cb = document.createElement("input");
    cb.type = "checkbox";
    cb.addEventListener("change", () => {
      if (cb.checked) selected.add(v.id); else selected.delete(v.id);
      updateBatchButton();
    });
    const text = document.createElement("span");
    text.className = "batch-item-text";
    text.textContent = v.title || ("视频 " + v.id.slice(-6));
    const sub = document.createElement("span");
    sub.className = "batch-item-sub";
    sub.textContent = "ID " + v.id;
    text.appendChild(sub);
    label.appendChild(cb);
    label.appendChild(text);
    list.appendChild(label);
  }
  updateBatchButton();
}

function startBatch() {
  if (selected.size === 0) return;
  hideMessage();
  const targets = pageVideos.filter((v) => selected.has(v.id)).map((v) => v.url).slice(0, 100);
  chrome.runtime.sendMessage({ type: "DV_BATCH_START", targets }, (resp) => {
    if (chrome.runtime.lastError || !resp || !resp.ok) {
      const err = chrome.runtime.lastError ? chrome.runtime.lastError.message : (resp && resp.error);
      if (err === "helper_down") {
        showMessage("本地助手还没启动：先双击桌面图标，再回来点这个按钮。");
      } else {
        showMessage("批量任务启动失败：" + (err || "请刷新抖音页面后重试。"));
      }
      return;
    }
    window.close();
  });
}

function startInlineInTab(text) {
  if (!activeTab || !text) return;
  hideMessage();
  try {
    chrome.tabs.sendMessage(activeTab.id, { type: "DV_START_INLINE", target: text }, (resp) => {
      if (chrome.runtime.lastError || !resp || !resp.ok) {
        showMessage("没能在当前页面启动内嵌处理：请刷新抖音页面（F5）后再点这个扩展图标。");
        return;
      }
      window.close();
    });
  } catch (_) {
    showMessage("没能在当前页面启动内嵌处理：请刷新抖音页面（F5）后再试。");
  }
}

async function startWith(text) {
  const clean = String(text || "").trim();
  if (!clean) {
    showMessage("请先粘贴抖音视频链接或分享文本。");
    return;
  }
  if (!isDouyin(clean) && !clean.includes("douyin.com") && !hasVideoId(clean)) {
    showMessage("这看起来不是抖音链接。请粘贴抖音分享链接或整段分享文本。");
    return;
  }
  if (!helperOk) {
    render();
    showMessage("本地助手还没启动：先双击桌面图标，再回来点这个按钮。");
    return;
  }
  await chrome.tabs.create({ url: HELPER + "?url=" + encodeURIComponent(clean) });
  window.close();
}

async function render() {
  if (!activeTab) activeTab = (await chrome.tabs.query({ active: true, currentWindow: true }))[0] || null;
  const url = activeTab && activeTab.url ? activeTab.url : "";
  const statusEl = $("helper-status");
  const textEl = $("helper-text");
  statusEl.className = "status " + (helperOk ? "ok" : "down");
  textEl.textContent = helperOk ? "本地助手已启动" : "本地助手还没启动";
  $("sec-start").hidden = helperOk;
  $("sec-go").hidden = true;
  $("sec-manual").hidden = !helperOk;
  $("sec-batch").hidden = true;
  $("message").hidden = true;

  if (helperOk) {
    target = "";
    if (isDouyin(url)) {
      target = await askContentForTarget(activeTab.id);
      if (!target && hasVideoId(url)) target = url;
    }
    if (target) {
      $("sec-go").hidden = false;
      $("go-desc").textContent = "已识别当前抖音视频。点下面的按钮会在当前页面内处理：抖音播放器画面/控制不变，完成后在右下角面板切换纯人声版 / 原声版。";
      $("manual-kicker").textContent = "也可以";
      $("manual-title").textContent = "粘贴另一条抖音链接";
      $("manual-desc").textContent = "想处理别的视频？把分享链接或整段分享文本贴在这里也行。";
    } else {
      $("manual-kicker").textContent = "第 2 步";
      $("manual-title").textContent = "粘贴一条抖音视频链接";
      if (isDouyin(url)) {
        $("manual-desc").textContent = "当前页面地址里没有视频 ID。请先点开想看的视频（地址栏出现 /video/ 或 modal_id=）再点扩展图标；也可以直接粘贴这条视频的分享链接。";
      } else {
        $("manual-desc").textContent = "当前不是抖音视频页。打开抖音、点开想看的视频后再点扩展图标；也可以直接粘贴抖音分享链接。";
      }
      $("manual-input").value = "";
    }
    renderBatch(await askContentForList(activeTab.id));
  }
}

async function refresh() {
  hideMessage();
  $("helper-status").className = "status checking";
  $("helper-text").textContent = "正在检查本地助手…";
  helperOk = await checkHelper();
  await render();
}

function loadFabSetting() {
  try {
    chrome.storage.local.get(["dvFabHidden"], (data) => {
      if (chrome.runtime.lastError) return;
      $("fab-toggle").checked = data.dvFabHidden === false;
    });
  } catch (_) { /* ignore */ }
}

$("btn-recheck").addEventListener("click", refresh);
$("btn-go").addEventListener("click", () => startInlineInTab(target));
$("btn-go-helper").addEventListener("click", () => startWith(target));
$("btn-batch-all").addEventListener("click", () => {
  const list = $("batch-list");
  const checkAll = selected.size !== pageVideos.length;
  for (const cb of list.querySelectorAll('input[type="checkbox"]')) cb.checked = checkAll;
  selected.clear();
  if (checkAll) for (const v of pageVideos) selected.add(v.id);
  updateBatchButton();
});
$("btn-batch-go").addEventListener("click", startBatch);
$("btn-manual").addEventListener("click", () => startWith($("manual-input").value));
$("fab-toggle").addEventListener("change", (ev) => {
  try { chrome.storage.local.set({ dvFabHidden: !ev.target.checked }); } catch (_) { /* ignore */ }
});
$("manual-input").addEventListener("keydown", (ev) => {
  if (ev.key === "Enter" && (ev.ctrlKey || ev.metaKey)) startWith($("manual-input").value);
});

(async () => {
  activeTab = (await chrome.tabs.query({ active: true, currentWindow: true }))[0] || null;
  helperOk = await checkHelper();
  loadFabSetting();
  await render();
})();
