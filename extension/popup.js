/* Popup: a clear two-step guide plus "process current video". */
const HELPER = "http://127.0.0.1:18765/";
const $ = (id) => document.getElementById(id);

let activeTab = null;
let helperOk = false;
let target = "";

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

function openInHelper(text) {
  window.close();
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
  }
}

async function refresh() {
  hideMessage();
  $("helper-status").className = "status checking";
  $("helper-text").textContent = "正在检查本地助手…";
  helperOk = await checkHelper();
  await render();
}

$("btn-recheck").addEventListener("click", refresh);
$("btn-go").addEventListener("click", () => startInlineInTab(target));
$("btn-go-helper").addEventListener("click", () => startWith(target));
$("btn-manual").addEventListener("click", () => startWith($("manual-input").value));
$("manual-input").addEventListener("keydown", (ev) => {
  if (ev.key === "Enter" && (ev.ctrlKey || ev.metaKey)) startWith($("manual-input").value);
});

(async () => {
  activeTab = (await chrome.tabs.query({ active: true, currentWindow: true }))[0] || null;
  helperOk = await checkHelper();
  await render();
})();
