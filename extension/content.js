(() => {
  "use strict";

  const BTN_ID = "dvocal-helper-btn";
  const TOAST_ID = "dvocal-helper-toast";

  function hasVideoId(text) {
    return /(?<!\d)\d{19}(?!\d)/.test(String(text || ""));
  }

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

  // Only use a real video ID from the address. If there is none (e.g. the
  // recommendation feed), the helper page accepts a pasted share link instead.
  function getTarget() {
    return hasVideoId(location.href) ? location.href : "";
  }

  function openHelper() {
    if (!chrome.runtime || !chrome.runtime.sendMessage) {
      showToast("扩展刚更新过：请先刷新这个抖音页面，再点「♪ 纯人声」。");
      return;
    }
    const target = getTarget();
    try {
      chrome.runtime.sendMessage({ type: "DV_OPEN_PROCESS", target }, (resp) => {
        const lastError = chrome.runtime.lastError;
        if (lastError || !resp) {
          showToast("扩展刚更新过：请先刷新这个抖音页面（F5），再点「♪ 纯人声」。");
          return;
        }
        if (!resp.ok) {
          if (resp.error === "helper_down") {
            showToast("本地助手还没启动：先双击桌面上的「抖音纯人声助手」图标，看到任务栏右下角的小麦克风后，再点一次这个按钮。", 7000);
          } else {
            showToast("打开本地助手失败：" + (resp.error || "请重试"));
          }
          return;
        }
        showToast(
          target
            ? "已发给本地助手，新标签页会自动处理并播放。"
            : "当前地址里没有视频 ID：已打开助手页，把这条视频的分享链接贴进去即可。",
          5600
        );
      });
    } catch (_) {
      showToast("扩展刚更新过：请刷新这个抖音页面（F5）后再试。");
    }
  }

  function makeButton() {
    const btn = document.createElement("button");
    btn.id = BTN_ID;
    btn.type = "button";
    btn.title = "把当前视频发给本机助手：去掉背景音乐，只保留人声";
    btn.innerHTML = '<span class="dv-note">♪</span><span class="dv-text">纯人声</span>';
    btn.addEventListener("click", (ev) => {
      ev.preventDefault();
      ev.stopPropagation();
      openHelper();
    });
    btn.addEventListener("pointerdown", (ev) => ev.stopPropagation());
    btn.addEventListener("mousedown", (ev) => ev.stopPropagation());
    return btn;
  }

  function ensureButton() {
    if (document.getElementById(BTN_ID)) return;
    const host = document.body || document.documentElement;
    if (!host) return;
    host.appendChild(makeButton());
  }

  // The popup asks us whether this page has a video ID.
  try {
    chrome.runtime.onMessage.addListener((msg, _sender, sendResponse) => {
      if (msg && msg.type === "DV_GET_TARGET") {
        sendResponse({ target: getTarget(), pageTitle: document.title || "" });
      }
    });
  } catch (_) { /* extension context may have been invalidated by a reload */ }

  // 抖音是 SPA，页面切换时会重绘 DOM；定时补回按钮即可。
  const timer = setInterval(ensureButton, 1200);
  window.addEventListener("pagehide", () => clearInterval(timer), { once: true });
  if (document.readyState === "loading") {
    document.addEventListener("DOMContentLoaded", ensureButton, { once: true });
  } else {
    ensureButton();
  }
})();
