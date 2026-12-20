/* Service worker: opens the local helper tab for the floating button. */
const HELPER = "http://127.0.0.1:18765/";

async function helperRunning() {
  try {
    const resp = await fetch(HELPER + "api/health", { cache: "no-store" });
    if (!resp.ok) return false;
    const data = await resp.json();
    return data && data.name === "douyin-vocals";
  } catch (_) {
    return false;
  }
}

chrome.runtime.onMessage.addListener((msg, _sender, sendResponse) => {
  if (!msg || msg.type !== "DV_OPEN_PROCESS") return undefined;
  (async () => {
    try {
      const running = await helperRunning();
      if (!running) {
        sendResponse({ ok: false, running: false, error: "helper_down" });
        return;
      }
      const target = typeof msg.target === "string" ? msg.target : "";
      const url = HELPER + (target ? "?url=" + encodeURIComponent(target) : "");
      await chrome.tabs.create({ url });
      sendResponse({ ok: true, running: true });
    } catch (err) {
      sendResponse({ ok: false, running: true, error: String(err && err.message ? err.message : err) });
    }
  })();
  return true; // keep the message channel open for the async response
});
