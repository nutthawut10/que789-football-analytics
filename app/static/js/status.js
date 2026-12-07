(() => {
  const stUsed = document.getElementById("stUsed");
  const stUsedSub = document.getElementById("stUsedSub");
  const stSoft = document.getElementById("stSoft");
  const stSoftSub = document.getElementById("stSoftSub");
  const stHard = document.getElementById("stHard");
  const stHardSub = document.getElementById("stHardSub");
  const stPace = document.getElementById("stPace");
  const stPaceSub = document.getElementById("stPaceSub");
  const stPct = document.getElementById("stPct");
  const stReset = document.getElementById("stReset");
  const stPlanLine = document.getElementById("stPlanLine");
  const stSyncAge = document.getElementById("stSyncAge");
  const statusMeter = document.getElementById("statusMeter");
  const statusMeterFill = document.getElementById("statusMeterFill");
  const statusPaths = document.getElementById("statusPaths");
  const statusPathSum = document.getElementById("statusPathSum");
  const statusKnobs = document.getElementById("statusKnobs");
  const statusSyncMeta = document.getElementById("statusSyncMeta");

  function fmtNum(n) {
    if (n == null || Number.isNaN(Number(n))) return "—";
    return Number(n).toLocaleString("en-US");
  }

  function fmtReset(sec) {
    if (sec == null) return t("status.reset_in");
    const s = Math.max(0, Number(sec) || 0);
    const h = Math.floor(s / 3600);
    const m = Math.floor((s % 3600) / 60);
    return t("status.reset_utc", { h, m });
  }

  function esc(s) {
    return String(s ?? "")
      .replace(/&/g, "&amp;")
      .replace(/</g, "&lt;")
      .replace(/>/g, "&gt;")
      .replace(/"/g, "&quot;");
  }

  function fmtAge(sec) {
    if (sec == null) return t("status.sync_age_none");
    const s = Number(sec);
    if (s < 60) return t("status.sync_age_s", { n: s });
    if (s < 3600) return t("status.sync_age_m", { n: Math.floor(s / 60) });
    return t("status.sync_age_h", { n: Math.floor(s / 3600) });
  }

  function knobLabel(key) {
    const map = {
      sync_interval: "status.knob.sync_interval",
      ui_refresh: "status.knob.ui_refresh",
      stats_per_sync: "status.knob.stats_per_sync",
      stats_gap: "status.knob.stats_gap",
      archive_per_sync: "status.knob.archive_per_sync",
      daily_budget: "status.knob.daily_budget",
      budget_reserve: "status.knob.budget_reserve",
      odds_live_cache: "status.knob.odds_live_cache",
      odds_enabled: "status.knob.odds_enabled",
    };
    const k = map[key];
    return k ? t(k) : key;
  }

  let loading = false;

  async function load() {
    if (loading) return;
    loading = true;
    try {
      const res = await fetch("/api/status");
      if (!res.ok) throw new Error(`status ${res.status}`);
      const data = await res.json();
      const b = data.budget || {};
      const sync = data.sync || {};
      const knobs = data.knobs || {};
      const local = b.local || {};
      const provider = b.provider || {};

      const used = b.used;
      const limit = b.limit;
      stUsed.textContent =
        limit != null ? `${fmtNum(used)} / ${fmtNum(limit)}` : fmtNum(used);
      if (provider.source === "headers") {
        stUsedSub.textContent = `provider · local process ${fmtNum(local.used)}`;
      } else {
        stUsedSub.textContent = t("status.used_local_only");
      }

      stSoft.textContent = b.soft_remaining != null ? fmtNum(b.soft_remaining) : "∞";
      stSoftSub.textContent =
        b.reserve != null
          ? `hard − reserve(${fmtNum(b.reserve)})`
          : t("status.soft_after_reserve");

      stHard.textContent = b.hard_remaining != null ? fmtNum(b.hard_remaining) : "∞";
      stHardSub.textContent =
        provider.remaining != null
          ? `x-ratelimit-requests-remaining`
          : t("status.hard_from_soft");

      stPace.textContent =
        b.pace_per_hour != null ? `${fmtNum(b.pace_per_hour)}/h` : "—";
      const proj = b.projected_eod;
      const over =
        limit != null && proj != null && proj > limit ? t("status.over_cap") : "";
      stPaceSub.textContent =
        proj != null ? `projected EOD ${fmtNum(proj)}${over}` : "projected EOD —";

      if (statusMeter && b.percent_used != null && limit) {
        statusMeter.hidden = false;
        const pct = Math.min(100, Math.max(0, Number(b.percent_used) || 0));
        statusMeterFill.style.width = `${pct}%`;
        statusMeterFill.classList.toggle("is-warn", pct >= 70);
        statusMeterFill.classList.toggle("is-danger", pct >= 90);
        stPct.textContent = `${pct}% used`;
      } else if (statusMeter) {
        statusMeter.hidden = true;
      }
      stReset.textContent = fmtReset(b.reset_in_seconds);
      stPlanLine.textContent = `${String(data.api_plan || "—").toUpperCase()} · ${
        data.mode || "—"
      } · day ${b.day || "—"} ${b.day_tz || "UTC"}`;

      stSyncAge.textContent = fmtAge(sync.age_seconds);

      const by = b.by_path || {};
      const entries = Object.entries(by).filter(
        ([k]) => !String(k).startsWith("blocked:")
      );
      const pathTotal = Number(b.path_total != null ? b.path_total : local.path_total) || 0;
      const denom = pathTotal || entries.reduce((a, [, v]) => a + Number(v || 0), 0) || 1;
      statusPathSum.textContent = t("status.path_sum", {
        total: fmtNum(pathTotal),
        used: fmtNum(local.used),
      });
      statusPaths.innerHTML = entries.length
        ? `<ul class="status-path-list">${entries
            .map(([k, v]) => {
              const n = Number(v) || 0;
              const pct = Math.round((n / denom) * 1000) / 10;
              return `<li>
                <span>${k}</span>
                <em class="path-pct">${pct}%</em>
                <strong>${fmtNum(n)}</strong>
              </li>`;
            })
            .join("")}</ul>`
        : `<div class="empty-state compact-empty">${t("status.no_calls")}</div>`;

      statusKnobs.innerHTML = Object.entries(knobs)
        .map(
          ([k, v]) =>
            `<div><dt>${knobLabel(k)}</dt><dd>${
              typeof v === "boolean" ? (v ? t("common.on") : t("common.off")) : v
            }</dd></div>`
        )
        .join("");

      const sources = sync.sources || {};
      const srcText = Object.keys(sources).length
        ? Object.entries(sources)
            .map(([k, v]) => `${k}:${v}`)
            .join(" · ")
        : "—";
      if (statusSyncMeta) {
        statusSyncMeta.innerHTML = `
          <div class="status-sync-line"><span>${esc(t("status.meta.mode"))}</span><strong>${
            esc(sync.mode || "—")
          }</strong></div>
          <div class="status-sync-line"><span>${esc(t("status.meta.matches"))}</span><strong>${
            esc(sync.matches ?? "—")
          }</strong></div>
          <div class="status-sync-line"><span>${esc(t("status.meta.stats"))}</span><strong>${
            esc(sync.stats_fetched ?? "—")
          }</strong></div>
          <div class="status-sync-line"><span>${esc(t("status.meta.sources"))}</span><strong>${esc(srcText)}</strong></div>
          <div class="status-sync-line"><span>${esc(t("status.meta.alerts"))}</span><strong>${esc(
            t("status.meta.alerts_val", {
              h: sync.alerts?.hits ?? 0,
              c: sync.alerts?.checked ?? 0,
            })
          )}</strong></div>
        `;
      }

      window.PulsePitch?.refreshBudget?.(b);
    } catch (err) {
      statusPaths.innerHTML = `<div class="empty-state">${t("status.fail")}</div>`;
      console.error(err);
    } finally {
      loading = false;
    }
  }

  document.getElementById("btnStatusRefresh")?.addEventListener("click", load);
  load();
  setInterval(load, 15000);
})();
