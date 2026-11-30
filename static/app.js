"use strict";

(function () {
  const $ = (id) => document.getElementById(id);
  const els = {
    link: $("link"), video: $("btn-video"), audio: $("btn-audio"), version: $("version"),
    bar: $("bar"), fill: $("bar-fill"), status: $("status"), result: $("result"),
    recentBtn: $("btn-recent"), dialog: $("recent"), list: $("recent-list"),
    empty: $("recent-empty"), close: $("recent-close"), theme: $("theme"),
  };

  const LANG_KEY = "lan_downloader_lang";
  const THEME_KEY = "lan_downloader_theme";
  const strings = {};
  let lang = "en";
  let ytdlpVersion = "…";
  let current = null;      // last job snapshot shown on this page
  let source = null;       // EventSource for the running job
  let lastError = null;    // error key shown (so it re-translates)
  let clockOffset = 0;     // server time - local time, in seconds
  let recentItems = [];
  let recentTimer = null;
  let recentRefresh = null;

  function t(key, vars) {
    let s = (strings[lang] && strings[lang][key]) || (strings.en && strings.en[key]) || key;
    if (vars) for (const k in vars) s = s.split("{" + k + "}").join(String(vars[k]));
    return s;
  }

  function storageGet() { try { return localStorage.getItem(LANG_KEY); } catch (e) { return null; } }
  function storageSet(v) { try { localStorage.setItem(LANG_KEY, v); } catch (e) { /* ignore */ } }

  function applyLanguage() {
    document.documentElement.lang = lang;
    document.title = t("page_title");
    document.querySelectorAll("[data-i18n]").forEach((el) => { el.textContent = t(el.dataset.i18n); });
    document.querySelectorAll("[data-i18n-placeholder]").forEach((el) => {
      el.placeholder = t(el.dataset.i18nPlaceholder);
    });
    document.querySelectorAll(".flag").forEach((b) => {
      b.setAttribute("aria-pressed", b.dataset.lang === lang ? "true" : "false");
    });
    els.version.textContent = t("version", { version: ytdlpVersion });
    labelTheme();
    if (lastError) showError(lastError);
    else if (current) render(current);
    if (els.dialog.open) renderRecent();
  }

  function setLanguage(l) {
    lang = l === "es" ? "es" : "en";
    storageSet(lang);
    applyLanguage();
  }

  // ---------- theme ----------

  const darkQuery = window.matchMedia("(prefers-color-scheme: dark)");

  function savedTheme() {
    try {
      const v = localStorage.getItem(THEME_KEY);
      return v === "light" || v === "dark" ? v : null;
    } catch (e) { return null; }
  }

  function labelTheme() {
    const dark = document.documentElement.dataset.theme === "dark";
    const text = t(dark ? "theme_to_light" : "theme_to_dark");
    els.theme.setAttribute("aria-label", text);
    els.theme.title = text;
  }

  function setTheme(theme) {
    document.documentElement.dataset.theme = theme;
    labelTheme();
  }

  els.theme.addEventListener("click", () => {
    const next = document.documentElement.dataset.theme === "dark" ? "light" : "dark";
    try { localStorage.setItem(THEME_KEY, next); } catch (e) { /* ignore */ }
    setTheme(next);
  });

  // Follow the device until someone picks a theme here.
  darkQuery.addEventListener("change", (e) => {
    if (!savedTheme()) setTheme(e.matches ? "dark" : "light");
  });

  // ---------- progress display ----------

  function setBusy(busy) {
    els.video.disabled = busy;
    els.audio.disabled = busy;
  }

  function showBar(mode, pct) {
    els.bar.hidden = mode === "none";
    els.bar.classList.toggle("indeterminate", mode === "indeterminate");
    els.fill.style.width = mode === "determinate" ? Math.max(0, Math.min(100, pct)) + "%" : "";
  }

  function showError(key) {
    lastError = key;
    showBar("none");
    els.status.className = "status error";
    els.status.textContent = t(key);
    els.result.textContent = "";
  }

  function render(job) {
    current = job;
    lastError = null;
    els.status.className = "status";
    els.result.textContent = "";
    const pct = Math.floor(job.progress || 0);
    switch (job.status) {
      case "queued":
        showBar("indeterminate");
        els.status.textContent = t("step_queued");
        break;
      case "info":
        showBar("indeterminate");
        els.status.textContent = t("step_info");
        break;
      case "downloading":
        showBar("determinate", job.progress);
        els.status.textContent = job.playlist && job.items
          ? t("step_downloading_item", { percent: pct, index: job.index, total: job.items })
          : t("step_downloading", { percent: pct });
        break;
      case "packaging":
        showBar("indeterminate");
        els.status.textContent = t("step_packaging");
        break;
      case "ready":
        showBar("determinate", 100);
        els.status.className = "status ok";
        els.status.textContent = t("step_ready");
        if (job.playlist) els.result.textContent = t("playlist_result", { ok: job.ok, total: job.total });
        break;
      case "error":
        showError(job.error_key || "err_unknown");
        break;
    }
  }

  function download(jobId) {
    const a = document.createElement("a");
    a.href = "/api/files/" + encodeURIComponent(jobId);
    a.rel = "noopener";
    document.body.appendChild(a);
    a.click();
    a.remove();
  }

  function follow(job) {
    if (source) source.close();
    source = new EventSource("/api/jobs/" + encodeURIComponent(job.id) + "/events");
    source.onmessage = (ev) => {
      let data;
      try { data = JSON.parse(ev.data); } catch (e) { return; }
      render(data);
      if (data.status === "ready" || data.status === "error") {
        source.close();
        source = null;
        setBusy(false);
        if (data.status === "ready") download(data.id);
      }
    };
    source.onerror = () => {
      // EventSource reconnects on its own; if the job is gone (404), stop.
      if (!source || source.readyState !== EventSource.CLOSED) return;
      source = null;
      fetch("/api/jobs/" + encodeURIComponent(job.id)).then((r) => {
        if (r.ok) return r.json().then((j) => { follow(j); render(j); });
        setBusy(false);
        showError("err_unknown");
      }).catch(() => { setBusy(false); showError("err_network"); });
    };
  }

  async function start(kind) {
    const url = els.link.value.trim();
    if (!url) { showError("err_invalid_link"); els.link.focus(); return; }
    setBusy(true);
    current = null;
    try {
      const r = await fetch("/api/jobs", {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ url, kind, lang }),
      });
      const data = await r.json().catch(() => ({}));
      if (!r.ok) {
        setBusy(false);
        showError(data.error_key || "err_unknown");
        return;
      }
      render(data);
      follow(data);
    } catch (e) {
      setBusy(false);
      showError("err_network");
    }
  }

  // ---------- recent downloads ----------

  function minutesLeft(item) {
    const now = Date.now() / 1000 + clockOffset;
    return Math.ceil(((item.expires_at || 0) - now) / 60);
  }

  function renderRecent() {
    recentItems = recentItems.filter((it) => minutesLeft(it) > 0);
    els.list.textContent = "";
    els.empty.hidden = recentItems.length > 0;
    for (const it of recentItems) {
      const li = document.createElement("li");
      const btn = document.createElement("button");
      btn.type = "button";
      btn.className = "recent-row";
      btn.addEventListener("click", () => {
        fetch("/api/files/" + encodeURIComponent(it.id), { method: "HEAD" }).then((r) => {
          if (r.ok) download(it.id);
          else { loadRecent(); alert(t("err_expired")); }
        }).catch(() => download(it.id));
      });

      let img;
      if (it.has_thumb) {
        img = document.createElement("img");
        img.src = "/api/files/" + encodeURIComponent(it.id) + "/thumb";
        img.alt = "";
        img.loading = "lazy";
      } else {
        img = document.createElement("span");
        img.className = "noimg";
      }
      const mid = document.createElement("span");
      const title = document.createElement("span");
      title.className = "recent-title";
      title.textContent = it.title || it.file_name || "";
      const type = document.createElement("span");
      type.className = "recent-type";
      type.textContent = t(it.kind === "audio" ? "type_audio" : "type_video") +
        (it.playlist ? " · ZIP · " + t("playlist_result", { ok: it.ok, total: it.total }) : "");
      mid.append(title, document.createElement("br"), type);
      const left = document.createElement("span");
      left.className = "recent-left";
      left.textContent = t("remaining", { minutes: minutesLeft(it) });
      btn.append(img, mid, left);
      li.append(btn);
      els.list.append(li);
    }
  }

  async function loadRecent() {
    try {
      const r = await fetch("/api/recent", { cache: "no-store" });
      const data = await r.json();
      clockOffset = (data.now || Date.now() / 1000) - Date.now() / 1000;
      recentItems = data.items || [];
    } catch (e) { /* keep what we have */ }
    renderRecent();
  }

  function openRecent() {
    loadRecent();
    if (typeof els.dialog.showModal === "function") els.dialog.showModal();
    else els.dialog.setAttribute("open", "");
    clearInterval(recentTimer);
    clearInterval(recentRefresh);
    recentTimer = setInterval(renderRecent, 1000);
    recentRefresh = setInterval(loadRecent, 15000);
  }

  function closeRecent() {
    clearInterval(recentTimer);
    clearInterval(recentRefresh);
    if (els.dialog.open) els.dialog.close();
  }

  // ---------- wiring ----------

  els.video.addEventListener("click", () => start("video"));
  els.audio.addEventListener("click", () => start("audio"));
  els.link.addEventListener("keydown", (e) => { if (e.key === "Enter") e.preventDefault(); });
  document.querySelectorAll(".flag").forEach((b) =>
    b.addEventListener("click", () => setLanguage(b.dataset.lang)));
  els.recentBtn.addEventListener("click", openRecent);
  els.close.addEventListener("click", closeRecent);
  els.dialog.addEventListener("close", closeRecent);
  els.dialog.addEventListener("click", (e) => { if (e.target === els.dialog) closeRecent(); });

  async function init() {
    const [en, es, cfg] = await Promise.all([
      fetch("/static/i18n/en.json").then((r) => r.json()),
      fetch("/static/i18n/es.json").then((r) => r.json()),
      fetch("/api/config", { cache: "no-store" }).then((r) => r.json()).catch(() => ({})),
    ]);
    strings.en = en;
    strings.es = es;
    ytdlpVersion = cfg.version || "?";
    const saved = storageGet();
    lang = saved === "en" || saved === "es" ? saved : (cfg.default_language === "es" ? "es" : "en");
    applyLanguage();
  }

  init();
})();
