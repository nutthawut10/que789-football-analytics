(() => {
  const grid = document.getElementById("historyGrid");
  const searchInput = document.getElementById("historySearch");
  const historyCount = document.getElementById("historyCount");
  const historySnaps = document.getElementById("historySnaps");
  const historyShowing = document.getElementById("historyShowing");
  const historyRange = document.getElementById("historyRange");
  const historyMeta = document.getElementById("historyMeta");
  const historyMetaBottom = document.getElementById("historyMetaBottom");
  const pagerTop = document.getElementById("pagerTop");
  const pagerBottom = document.getElementById("pagerBottom");
  const btnBackfill = document.getElementById("btnBackfill");
  const pageSizeEl = document.getElementById("pageSize");

  const state = {
    q: "",
    chart: "all",
    page: 1,
    limit: 24,
    view: localStorage.getItem("pp-history-view") || "list",
    loading: false,
    pages: 1,
    total: 0,
  };
  let lastMatches = [];

  function esc(s) {
    return String(s ?? "")
      .replace(/&/g, "&amp;")
      .replace(/</g, "&lt;")
      .replace(/>/g, "&gt;")
      .replace(/"/g, "&quot;");
  }

  function fmtWhen(m) {
    const raw = m.finished_at || m.last_synced_at || m.kickoff_at;
    if (!raw) return "-";
    if (window.PulsePitch?.formatAppTime) {
      return window.PulsePitch.formatAppTime(raw, {
        day: "2-digit",
        month: "short",
        hour: "2-digit",
        minute: "2-digit",
      });
    }
    const d = new Date(String(raw).replace(" ", "T") + "+07:00");
    if (Number.isNaN(d.getTime())) return raw;
    return d.toLocaleString(
      (window.Que789I18n?.lang || "en") === "th" ? "th-TH" : "en-US",
      {
      timeZone: "Asia/Bangkok",
      day: "2-digit",
      month: "short",
      hour: "2-digit",
      minute: "2-digit",
      hour12: false,
    });
  }

  function dayKey(m) {
    const raw = m.finished_at || m.last_synced_at || m.kickoff_at || "";
    return String(raw).slice(0, 10) || "Unknown";
  }

  function pressure(m) {
    const home = Number(m.stats?.dang_attacks_home) || 0;
    const away = Number(m.stats?.dang_attacks_away) || 0;
    const total = home + away;
    if (total <= 0) return null;
    return Math.round((home / total) * 100);
  }

  function barHTML(homePct, slim) {
    const home = homePct == null ? 0 : homePct;
    const away = homePct == null ? 0 : 100 - homePct;
    const cls = slim ? "pressure-bar slim" : "pressure-bar";
    return `<div class="${cls}"><i style="width:${home}%"></i><i style="width:${away}%"></i></div>`;
  }

  function cardHTML(m) {
    const homePct = pressure(m);
    const hasChart = (m.snapshot_count || 0) >= 2;
    return `
      <a class="match-card history-card" href="/match/${m.id}">
        <div class="league">
          <span>${esc(m.league || "League")}${m.country ? " · " + esc(m.country) : ""}</span>
          <span class="ft-pill">${hasChart ? t("history.tag_chart") : t("history.tag_ft")} · ${esc(m.elapsed || 90)}'</span>
        </div>
        <div class="scoreline">
          <div class="team-name">${esc(m.home_name)}</div>
          <div class="score">${esc(m.home_goals)} - ${esc(m.away_goals)}</div>
          <div class="team-name away">${esc(m.away_name)}</div>
        </div>
        ${barHTML(homePct, false)}
        <div class="mini-stats">
          <div><strong>${m.stats.dang_attacks_home}-${m.stats.dang_attacks_away}</strong><span>${t("history.stat_da")}</span></div>
          <div><strong>${m.stats.corners_home ?? 0}-${m.stats.corners_away ?? 0}</strong><span>${t("history.stat_cor")}</span></div>
          <div><strong>${m.snapshot_count || 0}</strong><span>${t("history.stat_snaps")}</span></div>
          <div><strong>${m.event_count || 0}</strong><span>${t("history.stat_events")}</span></div>
        </div>
        <span class="signal-tag neutral">${esc(fmtWhen(m))}</span>
      </a>
    `;
  }

  function rowHTML(m) {
    const homePct = pressure(m);
    const hasChart = (m.snapshot_count || 0) >= 2;
    return `
      <a class="history-row ${hasChart ? "has-chart" : ""}" href="/match/${m.id}">
        <div class="hr-when">
          <strong>${esc(fmtWhen(m))}</strong>
          <span>${esc(m.league || "League")}</span>
        </div>
        <div class="hr-match">
          <div class="hr-teams">
            <span title="${esc(m.home_name)}">${esc(m.home_name)}</span>
            <b>${esc(m.home_goals)} - ${esc(m.away_goals)}</b>
            <span class="away" title="${esc(m.away_name)}">${esc(m.away_name)}</span>
          </div>
          ${barHTML(homePct, true)}
        </div>
        <div class="hr-stats">
          <span><em>${m.stats.dang_attacks_home}-${m.stats.dang_attacks_away}</em> ${t("history.stat_da")}</span>
          <span><em>${m.stats.corners_home ?? 0}-${m.stats.corners_away ?? 0}</em> ${t("history.stat_cor")}</span>
          <span><em>${m.snapshot_count || 0}</em> ${t("history.stat_snaps")}</span>
        </div>
        <div class="hr-tag">${hasChart ? t("history.tag_chart") : t("history.tag_ft")}</div>
      </a>
    `;
  }

  function renderMatches(matches) {
    grid.dataset.view = state.view;
    grid.className = state.view === "grid" ? "history-grid match-grid" : "history-list";

    if (!matches.length) {
      grid.innerHTML = `<div class="empty-state">${t("history.empty")}</div>`;
      return;
    }

    if (state.view === "grid") {
      grid.innerHTML = matches.map(cardHTML).join("");
      return;
    }

    const groups = {};
    matches.forEach((m) => {
      const key = dayKey(m);
      (groups[key] ||= []).push(m);
    });
    grid.innerHTML = Object.keys(groups)
      .map((day) => {
        const loc = (window.Que789I18n?.lang || "en") === "th" ? "th-TH" : "en-US";
        const label = day === "Unknown"
          ? t("history.unknown_day")
          : new Date(day + "T00:00:00").toLocaleDateString(loc, {
              weekday: "short",
              day: "numeric",
              month: "short",
              year: "numeric",
            });
        return `
          <div class="history-day">
            <div class="history-day-head">
              <strong>${label}</strong>
              <span>${t("history.n_matches", { n: groups[day].length })}</span>
            </div>
            <div class="history-day-rows">
              ${groups[day].map(rowHTML).join("")}
            </div>
          </div>
        `;
      })
      .join("");
  }

  function pageWindow(current, totalPages) {
    const pages = [];
    const push = (p, label = null, disabled = false, active = false) => {
      pages.push({ p, label: label ?? String(p), disabled, active });
    };
    push(current - 1, "‹", current <= 1);
    const start = Math.max(1, current - 2);
    const end = Math.min(totalPages, current + 2);
    if (start > 1) {
      push(1);
      if (start > 2) push(null, "…", true);
    }
    for (let i = start; i <= end; i += 1) push(i, null, false, i === current);
    if (end < totalPages) {
      if (end < totalPages - 1) push(null, "…", true);
      push(totalPages);
    }
    push(current + 1, "›", current >= totalPages);
    return pages;
  }

  function renderPager(el, data) {
    if (!el) return;
    const pages = Math.max(1, data.pages || 1);
    const page = data.page || 1;
    if ((data.total || 0) === 0) {
      el.innerHTML = "";
      return;
    }
    el.innerHTML = pageWindow(page, pages)
      .map((item) => {
        if (item.disabled && item.label === "…") {
          return `<span class="page-ellipsis">…</span>`;
        }
        return `
          <button type="button" class="page-btn ${item.active ? "active" : ""}"
            data-page="${item.p ?? ""}" ${item.disabled ? "disabled" : ""}>
            ${item.label}
          </button>
        `;
      })
      .join("");
  }

  function syncViewButtons() {
    document.querySelectorAll("[data-view]").forEach((btn) => {
      btn.classList.toggle("active", btn.dataset.view === state.view);
    });
  }

  async function load() {
    if (state.loading) return;
    state.loading = true;
    grid.classList.add("is-loading");
    try {
      const url = new URL("/api/matches/history", window.location.origin);
      url.searchParams.set("page", String(state.page));
      url.searchParams.set("limit", String(state.limit));
      url.searchParams.set("chart", state.chart);
      if (state.q) url.searchParams.set("q", state.q);

      const res = await fetch(url);
      const data = await res.json();
      const matches = data.matches || [];
      lastMatches = matches;
      state.pages = data.pages || 1;
      state.total = data.total || 0;
      // Filter/search may shrink total pages — jump back to the last valid page
      if (state.page > state.pages && state.total > 0) {
        state.page = state.pages;
        state.loading = false;
        return load();
      }

      historyCount.textContent = String(data.total_all ?? data.total ?? 0);
      historySnaps.textContent = String(data.with_charts ?? 0);
      historyShowing.textContent = String(matches.length);

      const from = matches.length ? (data.offset || 0) + 1 : 0;
      const to = matches.length ? (data.offset || 0) + matches.length : 0;
      const rangeText = matches.length
        ? t("history.range", {
            from,
            to,
            total: data.total,
            page: data.page,
            pages: data.pages,
          })
        : t("history.none");
      historyRange.textContent = rangeText;
      historyMeta.textContent = rangeText;
      historyMetaBottom.textContent = rangeText;

      renderMatches(matches);
      renderPager(pagerTop, data);
      renderPager(pagerBottom, data);
      syncViewButtons();

      // keep URL shareable
      const nextUrl = new URL(window.location.href);
      nextUrl.searchParams.set("page", String(data.page || 1));
      nextUrl.searchParams.set("limit", String(state.limit));
      nextUrl.searchParams.set("chart", state.chart);
      if (state.q) nextUrl.searchParams.set("q", state.q);
      else nextUrl.searchParams.delete("q");
      history.replaceState({}, "", nextUrl);
    } catch (err) {
      grid.innerHTML = `<div class="empty-state">${t("history.fail")}</div>`;
      console.error(err);
    } finally {
      state.loading = false;
      grid.classList.remove("is-loading");
    }
  }

  function goPage(page) {
    const p = Number(page);
    if (!p || p < 1 || p > state.pages || p === state.page) return;
    state.page = p;
    load();
    window.scrollTo({ top: 0, behavior: "smooth" });
  }

  // init from URL
  const boot = new URL(window.location.href);
  if (boot.searchParams.get("page")) state.page = Math.max(1, Number(boot.searchParams.get("page")) || 1);
  if (boot.searchParams.get("limit")) {
    state.limit = Number(boot.searchParams.get("limit")) || 24;
    if (pageSizeEl) pageSizeEl.value = String(state.limit);
  }
  if (boot.searchParams.get("chart")) state.chart = boot.searchParams.get("chart") || "all";
  if (boot.searchParams.get("q")) {
    state.q = boot.searchParams.get("q") || "";
    if (searchInput) searchInput.value = state.q;
  }
  document.querySelectorAll("#chartFilters [data-chart]").forEach((btn) => {
    btn.classList.toggle("active", btn.dataset.chart === state.chart);
  });
  syncViewButtons();

  let timer;
  searchInput?.addEventListener("input", (e) => {
    state.q = e.target.value.trim();
    state.page = 1;
    clearTimeout(timer);
    timer = setTimeout(load, 280);
  });

  document.getElementById("chartFilters")?.addEventListener("click", (e) => {
    const btn = e.target.closest("[data-chart]");
    if (!btn) return;
    state.chart = btn.dataset.chart;
    state.page = 1;
    document.querySelectorAll("#chartFilters [data-chart]").forEach((b) => {
      b.classList.toggle("active", b === btn);
    });
    load();
  });

  pageSizeEl?.addEventListener("change", () => {
    state.limit = Number(pageSizeEl.value) || 24;
    state.page = 1;
    load();
  });

  document.querySelector(".view-toggle")?.addEventListener("click", (e) => {
    const btn = e.target.closest("[data-view]");
    if (!btn) return;
    state.view = btn.dataset.view;
    try { localStorage.setItem("pp-history-view", state.view); } catch (err) {}
    syncViewButtons();
    if (lastMatches.length) {
      renderMatches(lastMatches);
    } else {
      load();
    }
  });

  [pagerTop, pagerBottom].forEach((pager) => {
    pager?.addEventListener("click", (e) => {
      const btn = e.target.closest("[data-page]");
      if (!btn || btn.disabled) return;
      goPage(btn.dataset.page);
    });
  });

  btnBackfill?.addEventListener("click", async () => {
    btnBackfill.disabled = true;
    btnBackfill.textContent = t("history.backfilling");
    try {
      const res = await fetch("/api/history/backfill", {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ limit: 20 }),
      });
      const data = await res.json();
      btnBackfill.textContent = data.ok
        ? t("history.backfill_done", { n: data.backfilled || 0 })
        : t("history.backfill_fail");
      await load();
    } catch (err) {
      btnBackfill.textContent = t("history.backfill_fail");
      console.error(err);
    } finally {
      setTimeout(() => {
        btnBackfill.disabled = false;
        btnBackfill.textContent = t("history.backfill");
      }, 1200);
    }
  });

  // Don't reload whole history on every live refresh tick — only on demand / filters
  load();
})();
