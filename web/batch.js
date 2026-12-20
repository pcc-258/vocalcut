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

  const params = new URLSearchParams(location.search);
  const ids = (params.get("jobs") || "").split(",").map((s) => s.trim()).filter(Boolean);
  let jobs = ids.map((id) => ({ id, state: "queued", progress: 0, message: "排队中…" }));
  let timer = null;

  function fmtDuration(sec) {
    const s = Math.max(0, Math.round(Number(sec) || 0));
    return Math.floor(s / 60) + ":" + String(s % 60).padStart(2, "0");
  }

  function render() {
    const done = jobs.filter((j) => j.state === "done").length;
    const failed = jobs.filter((j) => j.state === "error").length;
    const total = jobs.length;
    let weighted = 0;
    for (const j of jobs) {
      weighted += j.state === "done" ? 100 : j.state === "error" ? 100 : Number(j.progress) || 0;
    }
    const pct = total ? Math.round(weighted / total) : 0;
    $("batch-bar-fill").style.width = pct + "%";
    document.querySelector(".bar").setAttribute("aria-valuenow", String(pct));

    const allDone = jobs.every((j) => j.state === "done" || j.state === "error");
    $("batch-title").textContent = allDone
      ? (failed ? "批量处理结束（有失败）" : "全部处理完成")
      : "正在处理 " + done + " / " + total;
    $("batch-summary").textContent = done + " 完成" + (failed ? " · " + failed + " 失败" : "");

    const list = $("batch-list");
    list.replaceChildren();
    jobs.forEach((job, idx) => {
      const row = document.createElement("div");
      row.className = "batch-row " + (job.state || "queued");

      const num = document.createElement("span");
      num.className = "batch-num";
      num.textContent = String(idx + 1).padStart(2, "0");

      const main = document.createElement("div");
      main.className = "batch-main";
      const title = document.createElement("div");
      title.className = "batch-title-text";
      title.textContent = job.title || ("视频 " + (idx + 1));
      const meta = document.createElement("div");
      meta.className = "batch-meta";
      if (job.state === "done") {
        const bits = [];
        if (job.duration) bits.push(fmtDuration(job.duration));
        if (job.model) bits.push(MODEL_LABELS[job.model] || job.model);
        bits.push("已保存");
        meta.textContent = bits.join(" · ");
      } else if (job.state === "error") {
        meta.textContent = job.error || "处理失败";
      } else {
        meta.textContent = (job.message || "处理中…");
      }
      main.appendChild(title);
      main.appendChild(meta);

      const right = document.createElement("div");
      right.className = "batch-right";
      if (job.state === "done") {
        const a = document.createElement("a");
        a.className = "btn small";
        a.href = "/?job=" + encodeURIComponent(job.id);
        a.target = "_blank";
        a.rel = "noopener";
        a.textContent = "查看 / 切换音轨";
        right.appendChild(a);
      } else if (job.state === "error") {
        const span = document.createElement("span");
        span.className = "batch-status fail";
        span.textContent = "失败";
        right.appendChild(span);
      } else {
        const span = document.createElement("span");
        span.className = "batch-status";
        span.textContent = (Number(job.progress) || 0) + "%";
        right.appendChild(span);
      }

      row.appendChild(num);
      row.appendChild(main);
      row.appendChild(right);
      list.appendChild(row);
    });
  }

  async function poll() {
    if (!ids.length) return;
    jobs = await Promise.all(ids.map(async (id, i) => {
      try {
        const resp = await fetch("/api/jobs/" + encodeURIComponent(id), { cache: "no-store" });
        let data = null;
        try { data = await resp.json(); } catch (_) { /* ignore */ }
        if (!resp.ok) {
          return { ...jobs[i], id, state: "error", error: (data && data.error) || "HTTP " + resp.status };
        }
        return data;
      } catch (err) {
        return { ...jobs[i], id, state: "error", error: "连接本地助手失败：" + (err.message || err) };
      }
    }));
    render();
    if (jobs.some((j) => j.state !== "done" && j.state !== "error")) {
      timer = setTimeout(poll, 800);
    }
  }

  if (!ids.length) {
    $("batch-title").textContent = "没有任务";
    $("batch-summary").textContent = "0 条";
    const p = document.createElement("p");
    p.className = "items-empty";
    p.textContent = "这个队列是空的。请在抖音里用扩展勾选一批视频，或回到助手页粘贴链接。";
    $("batch-list").appendChild(p);
  } else {
    render();
    poll();
  }
})();
