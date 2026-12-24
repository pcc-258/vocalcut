/* VocalCut extension service worker.
 * - starts separation jobs against the local helper and polls them for the
 *   in-page vocal playback feature;
 * - provides a fallback that opens the standalone helper page.
 */
const HELPER = "http://127.0.0.1:18765/";

async function helperRunning() {
  try {
    const resp = await fetch(HELPER + "api/health", { cache: "no-store" });
    if (!resp.ok) return false;
    const data = await resp.json();
    return !!data && data.name === "douyin-vocals";
  } catch (_) {
    return false;
  }
}

async function jsonFetch(url, options) {
  const resp = await fetch(url, options || {});
  let data = null;
  try { data = await resp.json(); } catch (_) { /* ignore */ }
  if (!resp.ok) {
    throw new Error((data && data.error) || ("local helper HTTP " + resp.status));
  }
  return data;
}

chrome.runtime.onMessage.addListener((msg, _sender, sendResponse) => {
  if (!msg || !msg.type) return undefined;

  if (msg.type === "DV_INLINE_START") {
    (async () => {
      try {
        if (!(await helperRunning())) {
          sendResponse({ ok: false, error: "helper_down" });
          return;
        }
        const text = String(msg.target || "").trim();
        if (!text) {
          sendResponse({ ok: false, error: "no_target" });
          return;
        }
        const data = await jsonFetch(HELPER + "api/jobs", {
          method: "POST",
          headers: { "Content-Type": "application/json" },
          body: JSON.stringify({ text, model: msg.model || "gpu_rocm_fast" }),
        });
        sendResponse({ ok: true, jobId: data.id });
      } catch (err) {
        sendResponse({ ok: false, error: String((err && err.message) || err) });
      }
    })();
    return true;
  }

  if (msg.type === "DV_INLINE_POLL") {
    (async () => {
      try {
        const id = encodeURIComponent(String(msg.jobId || ""));
        if (!id) {
          sendResponse({ ok: false, error: "missing job id" });
          return;
        }
        const data = await jsonFetch(HELPER + "api/jobs/" + id, { cache: "no-store" });
        sendResponse({ ok: true, job: data });
      } catch (err) {
        sendResponse({ ok: false, error: String((err && err.message) || err) });
      }
    })();
    return true;
  }

  if (msg.type === "DV_OPEN_HELPER") {
    (async () => {
      try {
        if (!(await helperRunning())) {
          sendResponse({ ok: false, error: "helper_down" });
          return;
        }
        const target = typeof msg.target === "string" ? msg.target : "";
        const url = HELPER + (target ? "?url=" + encodeURIComponent(target) : "");
        await chrome.tabs.create({ url });
        sendResponse({ ok: true, helperRunning: true });
      } catch (err) {
        sendResponse({ ok: false, error: String((err && err.message) || err) });
      }
    })();
    return true;
  }

  if (msg.type === "DV_BATCH_START") {
    (async () => {
      try {
        if (!(await helperRunning())) {
          sendResponse({ ok: false, error: "helper_down" });
          return;
        }
        const targets = Array.isArray(msg.targets)
          ? msg.targets.map((x) => String(x || "").trim()).filter(Boolean).slice(0, 100)
          : [];
        if (!targets.length) {
          sendResponse({ ok: false, error: "empty_batch" });
          return;
        }
        const ids = [];
        for (const text of targets) {
          const data = await jsonFetch(HELPER + "api/jobs", {
            method: "POST",
            headers: { "Content-Type": "application/json" },
            body: JSON.stringify({ text, model: msg.model || "gpu_rocm_fast" }),
          });
          ids.push(data.id);
        }
        await chrome.tabs.create({
          url: HELPER + "batch?jobs=" + ids.join(","),
        });
        sendResponse({ ok: true, count: ids.length });
      } catch (err) {
        sendResponse({ ok: false, error: String((err && err.message) || err) });
      }
    })();
    return true;
  }

  return undefined;
});
