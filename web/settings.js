(() => {
  "use strict";

  const $ = (id) => document.getElementById(id);
  const MODEL_LABELS = {
    gpu_dml: "GPU · Kim_Vocal_2",
    gpu_rocm: "GPU · ROCm htdemucs_ft",
    gpu_rocm_fast: "GPU · ROCm htdemucs",
    htdemucs_ft: "CPU · htdemucs_ft",
    htdemucs: "CPU · htdemucs",
  };
  let busy = false;

  function fmtBytes(n) {
    const value = Number(n) || 0;
    if (value >= 1024 * 1024 * 1024) return (value / 1024 / 1024 / 1024).toFixed(2) + " GB";
    if (value >= 1024 * 1024) return (value / 1024 / 1024).toFixed(1) + " MB";
    if (value >= 1024) return Math.round(value / 1024) + " KB";
    return value + " B";
  }

  function fmtDate(sec) {
    try {
      return new Intl.DateTimeFormat("zh-CN", {
        month: "2-digit", day: "2-digit", hour: "2-digit", minute: "2-digit",
      }).format(new Date(Number(sec) * 1000));
    } catch (_) {
      return "";
    }
  }

  function showMsg(text, ok) {
    const el = $("form-msg");
    el.textContent = text;
    el.className = "settings-msg " + (ok ? "ok" : "err");
    el.hidden = false;
  }

  function hideMsg() {
    $("form-msg").hidden = true;
  }

  function renderStats(stats) {
    $("usage-total").textContent = "共 " + fmtBytes(stats.total_bytes);
    $("stat-items").textContent = stats.item_count + " 个";
    $("stat-outputs").textContent = fmtBytes(stats.outputs_bytes);
    $("stat-downloads").textContent = fmtBytes(stats.downloads_bytes);
    $("stat-downloads-count").textContent = stats.downloads_count + " 个原视频文件";
    $("stat-pending").textContent = stats.pending_bytes ? fmtBytes(stats.pending_bytes) : "没有";
    $("path-out").textContent = stats.out_dir;
    $("path-dl").textContent = stats.downloads_dir;
    $("items-count").textContent = stats.item_count ? "共 " + stats.item_count + " 个" : "";

    const list = $("items-list");
    list.replaceChildren();
    if (!stats.items || !stats.items.length) {
      const p = document.createElement("p");
      p.className = "items-empty";
      p.textContent = "还没有处理好的视频。回到助手页贴一条抖音链接试试。";
      list.appendChild(p);
      return;
    }
    for (const item of stats.items) {
      const row = document.createElement("div");
      row.className = "item-row";
      const main = document.createElement("div");
      main.className = "item-main";
      const title = document.createElement("div");
      title.className = "item-title";
      title.textContent = item.title || item.name;
      const meta = document.createElement("div");
      meta.className = "item-meta";
      const parts = [fmtDate(item.created)];
      if (item.model) parts.push(MODEL_LABELS[item.model] || item.model);
      if (item.duration) parts.push(Math.round(item.duration) + " 秒");
      meta.textContent = parts.filter(Boolean).join(" · ");
      main.appendChild(title);
      main.appendChild(meta);
      const size = document.createElement("div");
      size.className = "item-size";
      size.textContent = fmtBytes(item.total_bytes);
      size.title = "成品 " + fmtBytes(item.bytes) + (item.download_bytes ? " + 原视频 " + fmtBytes(item.download_bytes) : "");
      row.appendChild(main);
      row.appendChild(size);
      list.appendChild(row);
    }
  }

  function renderSettings(settings) {
    $("max-items").value = settings.max_items;
    $("max-total").value = settings.max_total_mb;
  }

  function cleanupMessage(cleanup) {
    if (!cleanup) return "";
    const n = Number(cleanup.removed_items_count) || 0;
    const d = Number(cleanup.removed_downloads_count) || 0;
    const freed = fmtBytes(cleanup.freed_bytes || 0);
    if (!n && !d) return "当前占用在限制内，没有需要清理的旧视频。";
    let text = "删除了 " + n + " 个旧视频";
    if (d) text += "、清掉 " + d + " 个不再需要的原视频缓存";
    text += "，释放 " + freed + "。";
    if (cleanup.failures && cleanup.failures.length) {
      text += " 有 " + cleanup.failures.length + " 个文件被占用，暂时没能删除（稍后会再试）。";
    }
    return text;
  }

  function setBusy(value) {
    busy = value;
    $("btn-save").disabled = value;
    $("btn-clean").disabled = value;
  }

  async function load() {
    try {
      const resp = await fetch("/api/settings", { cache: "no-store" });
      const data = await resp.json();
      if (!resp.ok) throw new Error(data.error || "读取设置失败");
      renderSettings(data.settings);
      renderStats(data.stats);
    } catch (err) {
      showMsg("读取设置失败：" + (err.message || err) + "。请确认助手的托盘图标还在运行。", false);
    }
  }

  function readForm() {
    const maxItems = Number($("max-items").value);
    const maxTotal = Number($("max-total").value);
    if (!Number.isFinite(maxItems) || !Number.isInteger(maxItems) || maxItems < 0 || maxItems > 500) {
      throw new Error("「保留视频数量」请填 0–500 的整数（0 = 不限）。");
    }
    if (!Number.isFinite(maxTotal) || !Number.isInteger(maxTotal) || maxTotal < 0 || maxTotal > 1048576) {
      throw new Error("「总大小上限」请填 0–1048576 的整数 MB（0 = 不限）。");
    }
    return { max_items: maxItems, max_total_mb: maxTotal };
  }

  async function postSettings(url, payload, successPrefix) {
    if (busy) return;
    hideMsg();
    $("deferred-note").hidden = true;
    setBusy(true);
    try {
      const resp = await fetch(url, {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify(payload || {}),
      });
      let data = null;
      try { data = await resp.json(); } catch (_) { /* ignore */ }
      if (!resp.ok) throw new Error((data && data.error) || "保存失败（HTTP " + resp.status + "）");
      renderSettings(data.settings);
      renderStats(data.stats);
      if (data.deferred) {
        $("deferred-note").hidden = false;
        showMsg(successPrefix + " 当前有视频正在处理，完成后再自动清理超出的旧缓存。", true);
      } else {
        showMsg(successPrefix + " " + cleanupMessage(data.cleanup), true);
      }
    } catch (err) {
      showMsg((err && err.message ? err.message : String(err)), false);
    } finally {
      setBusy(false);
    }
  }

  $("settings-form").addEventListener("submit", (ev) => {
    ev.preventDefault();
    let payload;
    try { payload = readForm(); } catch (err) { showMsg(err.message, false); return; }
    postSettings("/api/settings", payload, "设置已保存。");
  });

  $("btn-clean").addEventListener("click", () => {
    postSettings("/api/cleanup", {}, "已按当前设置清理。");
  });

  async function openFolder(target) {
    hideMsg();
    try {
      const resp = await fetch("/api/open-folder", {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ target }),
      });
      let data = null;
      try { data = await resp.json(); } catch (_) { /* ignore */ }
      if (!resp.ok) throw new Error((data && data.error) || "打不开文件夹");
    } catch (err) {
      showMsg("打开文件夹失败：" + (err && err.message ? err.message : err), false);
    }
  }

  $("open-out-folder").addEventListener("click", () => openFolder("out"));
  $("open-downloads-folder").addEventListener("click", () => openFolder("downloads"));

  async function loadMobile() {
    try {
      const resp = await fetch("/api/mobile", { cache: "no-store" });
      const data = await resp.json();
      const urls = Array.isArray(data.urls) ? data.urls : [];
      const urlsEl = $("mobile-urls");
      urlsEl.replaceChildren();
      if (!urls.length) {
        $("mobile-note").textContent = "没有检测到可用的局域网 IP 地址。请确认电脑连上了 Wi-Fi / 有线局域网。";
        return;
      }
      for (const url of urls) {
        const a = document.createElement("a");
        a.className = "mobile-url";
        a.href = url;
        a.target = "_blank";
        a.rel = "noopener";
        a.textContent = url;
        urlsEl.appendChild(a);
      }
      const qr = $("mobile-qr");
      qr.src = "/api/mobile/qr.png?v=" + Date.now();
      qr.hidden = false;
      $("mobile-note").textContent = "手机扫二维码，或用浏览器打开上面的地址。地址里的配对码只对本机有效。";
    } catch (err) {
      $("mobile-note").textContent = "读取手机访问地址失败：" + (err && err.message ? err.message : err);
    }
  }

  loadMobile();
  load();
})();
