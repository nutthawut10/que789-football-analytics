(() => {
  function esc(s) {
    return String(s ?? "")
      .replace(/&/g, "&amp;")
      .replace(/</g, "&lt;")
      .replace(/>/g, "&gt;")
      .replace(/"/g, "&quot;");
  }

  const clock = document.getElementById("clockLabel");
  const btnSync = document.getElementById("btnSync");
  const syncPill = document.getElementById("syncPill");
  const modePill = document.getElementById("modePill");
  const root = document.documentElement;

  const alertsModal = document.getElementById("alertsModal");
  const alertsList = document.getElementById("alertsModalList");
  const alertsMeta = document.getElementById("alertsModalMeta");
  const alertsSub = document.getElementById("alertsModalSub");
  const noticeModal = document.getElementById("noticeModal");
  const noticeTitle = document.getElementById("noticeModalTitle");
  const noticeMessage = document.getElementById("noticeModalMessage");
  const alertToast = document.getElementById("alertToast");
  const alertToastTitle = document.getElementById("alertToastTitle");
  const alertToastText = document.getElementById("alertToastText");
  const badge = document.getElementById("alertBadge");

  let alertFilter = "all";
  let alertCache = [];
  let unreadCount = 0;
  let lastUnread = -1;
  let toastTimer = null;
  let alertsLoading = false;

  function currentTheme() {
    return root.getAttribute("data-theme") === "light" ? "light" : "dark";
  }

  function syncThemeButtons(theme) {
    document.querySelectorAll("[data-set-theme]").forEach((btn) => {
      const active = (btn.getAttribute("data-set-theme") || "") === theme;
      btn.classList.toggle("is-active", active);
      btn.setAttribute("aria-pressed", active ? "true" : "false");
    });
    const sheetTheme = document.getElementById("sheetThemeLabel");
    if (sheetTheme) {
      sheetTheme.textContent =
        theme === "dark" ? t("sheet.theme_now_dark") : t("sheet.theme_now_light");
    }
  }

  function applyTheme(theme) {
    const next = theme === "light" ? "light" : "dark";
    root.setAttribute("data-theme", next);
    try { localStorage.setItem("pp-theme", next); } catch (e) {}
    syncThemeButtons(next);
    window.dispatchEvent(new CustomEvent("theme:change", { detail: { theme: next } }));
  }

  applyTheme(currentTheme());
  document.querySelectorAll("[data-set-theme]").forEach((btn) => {
    btn.addEventListener("click", () => {
      applyTheme(btn.getAttribute("data-set-theme"));
    });
  });

  const topbar = document.querySelector(".topbar");
  const btnNavToggle = document.getElementById("btnNavToggle");
  const closeNavPanel = () => {
    if (!topbar || !btnNavToggle) return;
    topbar.classList.remove("is-open");
    btnNavToggle.setAttribute("aria-expanded", "false");
  };
  btnNavToggle?.addEventListener("click", () => {
    if (!topbar) return;
    const open = !topbar.classList.contains("is-open");
    topbar.classList.toggle("is-open", open);
    btnNavToggle.setAttribute("aria-expanded", open ? "true" : "false");
  });
  topbar?.querySelectorAll(".nav-item, #btnOpenAlerts").forEach((el) => {
    el.addEventListener("click", () => {
      if (window.innerWidth <= 1360) closeNavPanel();
    });
  });
  window.addEventListener("resize", () => {
    if (window.innerWidth > 1360) closeNavPanel();
  });
  document.addEventListener("keydown", (e) => {
    if (e.key === "Escape") closeNavPanel();
  });

  const APP_TZ = window.APP_CONFIG?.timezone || "Asia/Bangkok";

  function parseAppDate(raw) {
    if (!raw) return null;
    const text = String(raw).trim();
    // Already has timezone / Z
    if (/[zZ]$|[+-]\d{2}:?\d{2}$/.test(text)) {
      const d = new Date(text);
      return Number.isNaN(d.getTime()) ? null : d;
    }
    // Naive DB/local wall clock → treat as Asia/Bangkok
    const d = new Date(text.replace(" ", "T") + "+07:00");
    return Number.isNaN(d.getTime()) ? null : d;
  }

  function appLocale() {
    return (window.Que789I18n?.lang || window.I18N_LANG || "en") === "th"
      ? "th-TH"
      : "en-US";
  }

  function formatAppTime(raw, opts = {}) {
    const d = raw instanceof Date ? raw : parseAppDate(raw);
    if (!d) return raw || "-";
    return d.toLocaleString(appLocale(), {
      timeZone: APP_TZ,
      hour12: false,
      ...opts,
    });
  }

  function tickClock() {
    if (!clock) return;
    clock.textContent = formatAppTime(new Date(), {
      day: "2-digit",
      month: "short",
      year: "numeric",
      hour: "2-digit",
      minute: "2-digit",
      second: "2-digit",
    }) + " ICT";
  }
  tickClock();
  setInterval(tickClock, 1000);

  function updateSyncMeta(sync, mode) {
    if (mode && modePill) modePill.textContent = String(mode).toUpperCase();
    if (!syncPill) return;
    if (!sync) {
      syncPill.textContent = t("sync.auto", {
        n: Math.round((window.APP_CONFIG?.uiRefresh || 12000) / 1000),
      });
      return;
    }
    if (sync.skipped) {
      syncPill.textContent = t("sync.live_cache");
      return;
    }
    const n = sync.matches ?? "-";
    syncPill.textContent = t("sync.updated", { n });
  }

  async function syncNow(force = true) {
    document.body.classList.add("refreshing");
    if (btnSync) {
      btnSync.disabled = true;
      btnSync.textContent = t("common.syncing");
    }
    try {
      const res = await fetch("/api/sync", {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ force }),
      });
      const data = await res.json();
      if (!data.ok) throw new Error(data.error || "sync failed");
      updateSyncMeta(data, data.mode);
      if (btnSync) btnSync.textContent = t("common.sync_ok", { n: data.matches });
      window.dispatchEvent(new CustomEvent("matches:refresh"));
      return data;
    } catch (err) {
      if (btnSync) btnSync.textContent = t("common.sync_failed");
      console.error(err);
      return null;
    } finally {
      document.body.classList.remove("refreshing");
      setTimeout(() => {
        if (!btnSync) return;
        btnSync.disabled = false;
        btnSync.textContent = t("common.sync_now");
      }, 900);
    }
  }

  btnSync?.addEventListener("click", () => syncNow(true));

  const refreshMs = window.APP_CONFIG?.uiRefresh || 12000;
  setInterval(() => {
    window.dispatchEvent(new CustomEvent("matches:refresh"));
  }, refreshMs);

  /* ---------- Notice modal (replace window.alert) ---------- */
  function anyOverlayOpen() {
    return (
      (alertsModal && !alertsModal.hidden) ||
      (noticeModal && !noticeModal.hidden) ||
      (searchModal && !searchModal.hidden) ||
      (document.getElementById("moreSheet") && !document.getElementById("moreSheet").hidden)
    );
  }

  let modalScrollY = 0;

  function lockBodyScroll() {
    if (!document.body.classList.contains("modal-open")) {
      modalScrollY = window.scrollY || document.documentElement.scrollTop || 0;
      document.body.style.top = `-${modalScrollY}px`;
    }
    document.body.classList.add("modal-open");
  }

  function unlockBodyScroll() {
    if (anyOverlayOpen()) return;
    document.body.classList.remove("modal-open");
    document.body.style.top = "";
    window.scrollTo(0, modalScrollY);
  }

  function closeNotice() {
    if (!noticeModal) return;
    noticeModal.hidden = true;
    noticeModal.setAttribute("aria-hidden", "true");
    unlockBodyScroll();
  }

  let noticeResolve = null;
  function notify(message, title) {
    if (title == null) title = t("common.notice");
    if (!noticeModal) {
      window.alert(message);
      return Promise.resolve();
    }
    if (noticeResolve) {
      const prev = noticeResolve;
      noticeResolve = null;
      prev();
    }
    noticeTitle.textContent = title;
    noticeMessage.textContent = message;
    noticeModal.hidden = false;
    noticeModal.setAttribute("aria-hidden", "false");
    lockBodyScroll();
    document.getElementById("btnNoticeOk")?.focus();
    return new Promise((resolve) => {
      noticeResolve = resolve;
      const done = () => {
        closeNotice();
        const r = noticeResolve;
        noticeResolve = null;
        if (r) r();
      };
      noticeModal.querySelectorAll("[data-close-notice]").forEach((el) => {
        el.onclick = done;
      });
    });
  }

  /* ---------- Alerts modal ---------- */
  function setBadge(n) {
    unreadCount = Number(n) || 0;
    const has = unreadCount > 0;
    const label = has && unreadCount > 99 ? "99+" : String(unreadCount);
    const badges = [
      badge,
      document.getElementById("alertBadgeMobile"),
    ].filter(Boolean);
    badges.forEach((el) => {
      el.textContent = label;
      el.classList.toggle("has-alerts", has);
      el.hidden = !has;
    });
    document.getElementById("btnOpenAlerts")?.classList.toggle("has-alerts", has);
    document.getElementById("btnOpenAlertsMobile")?.classList.toggle("has-alerts", has);
    const livePill = document.getElementById("alertsLivePill");
    const liveCount = document.getElementById("alertsLiveCount");
    if (liveCount) liveCount.textContent = label;
    if (livePill) livePill.hidden = !has;
    const tabDot = document.getElementById("tabAlertDot");
    if (tabDot) tabDot.hidden = !has;
    const kpi = document.getElementById("kpiUnread");
    if (kpi) kpi.textContent = String(unreadCount);
    document.getElementById("kpiUnreadCard")?.classList.toggle("has-unread", has);
    const condUnread = document.getElementById("alertUnread");
    if (condUnread) condUnread.textContent = String(unreadCount);
    window.dispatchEvent(
      new CustomEvent("alerts:updated", { detail: { unread: unreadCount } })
    );
  }

  function fmtWhen(raw) {
    return formatAppTime(raw, {
      day: "2-digit",
      month: "short",
      hour: "2-digit",
      minute: "2-digit",
    });
  }

  function alertRowHTML(a) {
    const side = (a.side || "").toLowerCase();
    const sideLabel = side === "home"
      ? t("common.home")
      : side === "away"
        ? t("common.away")
        : "—";
    const minute = a.minute != null && a.minute !== "" ? `${a.minute}'` : "—";
    const score = `${a.home_goals ?? 0}-${a.away_goals ?? 0}`;
    return `
      <a class="alert-modal-item ${a.is_read ? "is-read" : "unread"}" href="/match/${esc(a.match_id)}" data-alert-id="${esc(a.id)}">
        <span class="ami-minute" title="${esc(t("common.minute"))}">${esc(minute)}</span>
        <div class="ami-main">
          <div class="ami-title">
            <strong>${esc(a.title || "Alert")}</strong>
            ${a.is_read ? "" : `<em class="ami-new">${esc(t("alerts.badge_new"))}</em>`}
            <span class="ami-side ${esc(side)}">${esc(sideLabel)}</span>
          </div>
          <div class="ami-match">
            <span class="ami-team">${esc(a.home_name || "—")}</span>
            <span class="ami-score">${esc(score)}</span>
            <span class="ami-team">${esc(a.away_name || "—")}</span>
          </div>
          <div class="ami-msg">${esc(a.message || "")}</div>
        </div>
        <div class="ami-meta">
          <span class="ami-when">${esc(fmtWhen(a.created_at))}</span>
          <span class="ami-go" aria-hidden="true">→</span>
        </div>
      </a>
    `;
  }

  function renderAlertsList() {
    if (!alertsList) return;
    let rows = alertCache.slice();
    if (alertFilter === "unread") rows = rows.filter((a) => !a.is_read);
    if (!rows.length) {
      const emptyMsg =
        alertFilter === "unread" ? t("alerts.empty_unread") : t("alerts.empty");
      alertsList.innerHTML = `
        <div class="alerts-empty">
          <span class="alerts-empty-icon" aria-hidden="true">
            <svg viewBox="0 0 24 24" width="28" height="28" fill="none" stroke="currentColor" stroke-width="1.8" stroke-linecap="round" stroke-linejoin="round">
              <path d="M15 17H9a4 4 0 0 1-4-4V10a7 7 0 0 1 14 0v3a4 4 0 0 1-4 4z"/>
              <path d="M10 17a2 2 0 0 0 4 0"/>
            </svg>
          </span>
          <p>${esc(emptyMsg)}</p>
        </div>`;
    } else {
      alertsList.innerHTML = rows.map(alertRowHTML).join("");
    }
    if (alertsMeta) {
      alertsMeta.textContent = t("alerts.count_meta", { n: rows.length, u: unreadCount });
    }
    if (alertsSub) {
      alertsSub.textContent =
        unreadCount > 0
          ? t("alerts.unread_meta", { n: unreadCount })
          : t("alerts.modal_sub");
    }
  }

  async function loadAlerts({ silent = false } = {}) {
    if (alertsLoading) return;
    alertsLoading = true;
    try {
      const res = await fetch("/api/alerts?limit=60");
      if (!res.ok) throw new Error("HTTP " + res.status);
      const data = await res.json();
      alertCache = data.alerts || [];
      const nextUnread = Number(data.unread || 0);
      const grew = lastUnread >= 0 && nextUnread > lastUnread;
      setBadge(nextUnread);

      if (alertsModal && !alertsModal.hidden) renderAlertsList();

      if (grew) {
        const newest = alertCache.find((a) => !a.is_read);
        showToast(
          newest?.title || t("common.new_alert"),
          newest
            ? `${newest.home_name} ${newest.home_goals}-${newest.away_goals} ${newest.away_name}`
            : t("alerts.unread_meta", { n: nextUnread })
        );
      }
      lastUnread = nextUnread;
    } catch (e) {
      if (!silent && alertsList && !alertsModal?.hidden) {
        alertsList.innerHTML = `<div class="empty-state">${t("alerts.load_fail")}</div>`;
      }
    } finally {
      alertsLoading = false;
    }
  }

  function showToast(title, text) {
    if (!alertToast) return;
    alertToastTitle.textContent = title;
    alertToastText.textContent = text || "";
    alertToast.hidden = false;
    clearTimeout(toastTimer);
    toastTimer = setTimeout(() => {
      alertToast.hidden = true;
    }, 6000);
  }

  function openAlertsModal() {
    if (!alertsModal) return;
    const sheet = document.getElementById("moreSheet");
    if (sheet && !sheet.hidden) {
      sheet.hidden = true;
      sheet.setAttribute("aria-hidden", "true");
      document.getElementById("btnTabMore")?.classList.remove("is-active");
      document.getElementById("btnTabMore")?.setAttribute("aria-expanded", "false");
    }
    alertsModal.hidden = false;
    alertsModal.setAttribute("aria-hidden", "false");
    lockBodyScroll();
    renderAlertsList();
    loadAlerts({ silent: true });
  }

  function closeAlertsModal() {
    if (!alertsModal) return;
    alertsModal.hidden = true;
    alertsModal.setAttribute("aria-hidden", "true");
    unlockBodyScroll();
  }

  async function markAllRead() {
    await fetch("/api/alerts/read", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({}),
    });
    await loadAlerts({ silent: true });
    renderAlertsList();
  }

  async function markOneRead(id) {
    if (!id) return;
    await fetch("/api/alerts/read", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ ids: [Number(id)] }),
      keepalive: true,
    });
  }

  document.getElementById("btnOpenAlerts")?.addEventListener("click", openAlertsModal);
  document.getElementById("btnToastOpen")?.addEventListener("click", () => {
    if (alertToast) alertToast.hidden = true;
    openAlertsModal();
  });

  alertsModal?.querySelectorAll("[data-close-alerts]").forEach((el) => {
    el.addEventListener("click", closeAlertsModal);
  });

  document.getElementById("alertsFilterGroup")?.addEventListener("click", (e) => {
    const btn = e.target.closest("[data-alert-filter]");
    if (!btn) return;
    alertFilter = btn.dataset.alertFilter;
    document.querySelectorAll("#alertsFilterGroup [data-alert-filter]").forEach((b) => {
      b.classList.toggle("active", b === btn);
    });
    renderAlertsList();
  });

  document.getElementById("btnAlertsMarkRead")?.addEventListener("click", markAllRead);

  document.getElementById("btnAlertsEvaluate")?.addEventListener("click", async () => {
    const btn = document.getElementById("btnAlertsEvaluate");
    if (btn) {
      btn.disabled = true;
      btn.textContent = "...";
    }
    try {
      const res = await fetch("/api/conditions/evaluate", { method: "POST" });
      const data = await res.json().catch(() => ({}));
      if (!res.ok || data.ok === false) throw new Error(data.error || "evaluate failed");
      await loadAlerts({ silent: true });
      renderAlertsList();
      await notify(t("alerts.eval_done", { n: data.hits || 0 }), t("common.evaluate"));
    } catch (e) {
      await notify(t("alerts.eval_fail"), t("common.error"));
    } finally {
      if (btn) {
        btn.disabled = false;
        btn.textContent = t("common.evaluate");
      }
    }
  });

  alertsList?.addEventListener("click", (e) => {
    const item = e.target.closest("[data-alert-id]");
    if (!item) return;
    // mark read before navigation
    markOneRead(item.dataset.alertId);
  });

  const searchModal = document.getElementById("searchModal");
  const globalSearchInput = document.getElementById("globalSearchInput");
  const globalSearchResults = document.getElementById("globalSearchResults");
  const budgetPill = document.getElementById("budgetPill");
  let searchTimer = null;

  function openSearchModal() {
    if (!searchModal) return;
    searchModal.hidden = false;
    searchModal.setAttribute("aria-hidden", "false");
    lockBodyScroll();
    setTimeout(() => globalSearchInput?.focus(), 50);
  }

  function closeSearchModal() {
    if (!searchModal) return;
    searchModal.hidden = true;
    searchModal.setAttribute("aria-hidden", "true");
    unlockBodyScroll();
  }

  async function runGlobalSearch(q) {
    if (!globalSearchResults) return;
    if (!q || q.length < 2) {
      globalSearchResults.innerHTML = `<div class="empty-state compact-empty">${t("search.min_chars")}</div>`;
      return;
    }
    globalSearchResults.innerHTML = `<div class="loading-state">${t("search.searching")}</div>`;
    try {
      const res = await fetch(`/api/matches/search?q=${encodeURIComponent(q)}&limit=24`);
      if (!res.ok) throw new Error("HTTP " + res.status);
      const data = await res.json();
      if (data.ok === false) throw new Error(data.error || "search failed");
      const rows = data.matches || [];
      if (!rows.length) {
        globalSearchResults.innerHTML = `<div class="empty-state compact-empty">${t("search.none")}</div>`;
        return;
      }
      globalSearchResults.innerHTML = rows
        .map((m) => {
          const live = ["LIVE", "1H", "2H", "HT", "ET", "BT", "P", "INT"].includes(m.status);
          return `
          <a class="search-result-row" href="/match/${esc(m.id)}">
            <div>
              <strong>${esc(m.home_name)} ${esc(m.home_goals)}-${esc(m.away_goals)} ${esc(m.away_name)}</strong>
              <span class="muted">${esc(m.league || "")}${m.country ? " · " + esc(m.country) : ""}</span>
            </div>
            <span class="search-result-tag ${live ? "live" : ""}">${esc(live ? m.elapsed + "'" : m.status)}</span>
          </a>`;
        })
        .join("");
    } catch (err) {
      globalSearchResults.innerHTML = `<div class="empty-state">${t("search.fail")}</div>`;
    }
  }

  function refreshBudget(budget) {
    const pills = [budgetPill, document.getElementById("sheetBudgetPill")].filter(Boolean);
    if (!pills.length) return;
    const apply = (b) => {
      if (!b) return;
      pills.forEach((el) => {
        if (b.limit != null) {
          el.textContent = `API ${b.used}/${b.limit}`;
          const soft = b.soft_remaining;
          const pct = b.percent_used;
          el.title =
            soft != null
              ? `soft left ${soft} · hard ${b.hard_remaining ?? "—"} · ${pct ?? "—"}%`
              : `used ${b.used}`;
          el.classList.toggle("is-low", soft != null && soft < 400);
          el.classList.toggle("is-empty", soft != null && soft <= 0);
        } else {
          el.textContent = `API ${b.used ?? 0}`;
        }
      });
    };
    if (budget) {
      apply(budget);
      return;
    }
    fetch("/api/status")
      .then((r) => r.json())
      .then((d) => apply(d.budget))
      .catch(() => {});
  }

  /* ---------- Mobile More sheet ---------- */
  const moreSheet = document.getElementById("moreSheet");
  const btnTabMore = document.getElementById("btnTabMore");

  function openMoreSheet() {
    if (!moreSheet) return;
    moreSheet.hidden = false;
    moreSheet.setAttribute("aria-hidden", "false");
    lockBodyScroll();
    btnTabMore?.setAttribute("aria-expanded", "true");
    btnTabMore?.classList.add("is-active");
    syncThemeButtons(currentTheme());
    const sheetMode = document.getElementById("sheetModePill");
    if (sheetMode && modePill) sheetMode.textContent = modePill.textContent;
    const sheetClock = document.getElementById("sheetClock");
    if (sheetClock && clock) sheetClock.textContent = clock.textContent;
  }

  function closeMoreSheet() {
    if (!moreSheet) return;
    moreSheet.hidden = true;
    moreSheet.setAttribute("aria-hidden", "true");
    btnTabMore?.setAttribute("aria-expanded", "false");
    btnTabMore?.classList.remove("is-active");
    unlockBodyScroll();
  }

  btnTabMore?.addEventListener("click", () => {
    if (moreSheet && !moreSheet.hidden) closeMoreSheet();
    else openMoreSheet();
  });
  moreSheet?.querySelectorAll("[data-close-more]").forEach((el) => {
    el.addEventListener("click", closeMoreSheet);
  });
  document.getElementById("btnSheetSearch")?.addEventListener("click", () => {
    closeMoreSheet();
    openSearchModal();
  });
  document.getElementById("btnSheetSync")?.addEventListener("click", async () => {
    closeMoreSheet();
    await syncNow(true);
  });

  document.getElementById("btnOpenSearch")?.addEventListener("click", openSearchModal);
  document.getElementById("btnOpenSearchMobile")?.addEventListener("click", openSearchModal);
  document.getElementById("btnOpenAlertsMobile")?.addEventListener("click", openAlertsModal);
  searchModal?.querySelectorAll("[data-close-search]").forEach((el) => {
    el.addEventListener("click", closeSearchModal);
  });
  globalSearchInput?.addEventListener("input", () => {
    clearTimeout(searchTimer);
    const q = globalSearchInput.value.trim();
    searchTimer = setTimeout(() => runGlobalSearch(q), 250);
  });

  document.addEventListener("keydown", (e) => {
    if (e.key !== "Escape") return;
    if (moreSheet && !moreSheet.hidden) closeMoreSheet();
    else if (searchModal && !searchModal.hidden) closeSearchModal();
    else if (noticeModal && !noticeModal.hidden) closeNotice();
    else if (alertsModal && !alertsModal.hidden) closeAlertsModal();
  });

  // Delegate open buttons anywhere on page
  document.addEventListener("click", (e) => {
    const btn = e.target.closest(
      "#btnOpenAlertsLab, #kpiUnreadCard, [data-open-alerts]"
    );
    if (btn) openAlertsModal();
  });
  document.addEventListener("keydown", (e) => {
    if (e.key !== "Enter" && e.key !== " ") return;
    const kpi = e.target.closest("#kpiUnreadCard");
    if (!kpi) return;
    e.preventDefault();
    openAlertsModal();
  });

  // Sync theme-color meta with current theme (app status bar feel)
  function syncThemeColor(theme) {
    const dark = theme !== "light";
    document.querySelectorAll('meta[name="theme-color"]').forEach((m) => m.remove());
    const meta = document.createElement("meta");
    meta.name = "theme-color";
    meta.content = dark ? "#071018" : "#e7f0ea";
    document.head.appendChild(meta);
  }
  syncThemeColor(currentTheme());
  window.addEventListener("theme:change", (e) => syncThemeColor(e.detail?.theme));

  // Throttle background polling: alerts every 2 ticks, budget every 4
  let bgTick = 0;
  window.addEventListener("matches:refresh", () => {
    bgTick += 1;
    const modalOpen = alertsModal && !alertsModal.hidden;
    if (modalOpen || bgTick % 2 === 0) loadAlerts({ silent: true });
    if (bgTick % 4 === 0) refreshBudget();
  });
  loadAlerts({ silent: true });
  refreshBudget();

  // Scroll to top
  const btnScrollTop = document.getElementById("btnScrollTop");
  function syncScrollTopBtn() {
    if (!btnScrollTop) return;
    const y = window.scrollY || document.documentElement.scrollTop || 0;
    btnScrollTop.hidden = y < 320;
    btnScrollTop.classList.toggle("is-visible", y >= 320);
  }
  btnScrollTop?.addEventListener("click", () => {
    window.scrollTo({ top: 0, behavior: "smooth" });
  });
  window.addEventListener("scroll", syncScrollTopBtn, { passive: true });
  syncScrollTopBtn();

  window.Que789 = window.PulsePitch = {
    syncNow,
    updateSyncMeta,
    currentTheme,
    refreshAlertBadge: () => loadAlerts({ silent: true }),
    refreshBudget,
    openAlerts: openAlertsModal,
    closeAlerts: closeAlertsModal,
    openSearch: openSearchModal,
    openMore: openMoreSheet,
    closeMore: closeMoreSheet,
    notify,
    formatAppTime,
    parseAppDate,
    appLocale,
    timezone: APP_TZ,
  };
})();
