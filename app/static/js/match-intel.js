(() => {
  const radar = document.getElementById("intelRadar");
  const strips = document.getElementById("intelStrips");
  const secondary = document.getElementById("intelSecondary");
  const pressureBody = document.getElementById("pressureBody");
  const pressureTabs = document.getElementById("pressureTabs");
  const checklistBody = document.getElementById("checklistBody");
  const checklistScore = document.getElementById("checklistScore");
  const proximityBody = document.getElementById("proximityBody");
  const proximityCount = document.getElementById("proximityCount");
  const shotQualityBody = document.getElementById("shotQualityBody");
  const possessionBody = document.getElementById("possessionBody");
  const goalContextBody = document.getElementById("goalContextBody");
  const similarBody = document.getElementById("similarBody");
  const notesBody = document.getElementById("notesBody");
  const noteForm = document.getElementById("noteForm");
  const cornerPanel = document.getElementById("cornerPanel");
  const cornerMeta = document.getElementById("cornerMeta");
  const oddsMove = document.getElementById("oddsMove");

  let intel = null;
  let matchMeta = null;
  let activeWindow = "8";
  let userPickedWindow = false;
  let cornerChart = null;

  function esc(s) {
    return String(s ?? "")
      .replace(/&/g, "&amp;")
      .replace(/</g, "&lt;")
      .replace(/>/g, "&gt;")
      .replace(/"/g, "&quot;");
  }

  function notesKey() {
    return `q789-notes-${window.MATCH_ID || 0}`;
  }

  function loadNotes() {
    try {
      return JSON.parse(localStorage.getItem(notesKey()) || "[]");
    } catch {
      return [];
    }
  }

  function saveNotes(rows) {
    try {
      localStorage.setItem(notesKey(), JSON.stringify(rows.slice(0, 40)));
    } catch (e) {}
  }

  function oddsKey(fixtureId) {
    return `q789-odds-base-${fixtureId || window.MATCH_ID || 0}`;
  }

  function renderPressure() {
    if (!intel?.pressure || !pressureBody) return;
    const w = intel.pressure.windows?.[activeWindow] || intel.pressure.active || {};
    if (!w.ready) {
      pressureBody.innerHTML = `<div class="empty-state compact-empty">${t("intel.pressure_empty")}</div>`;
      return;
    }
    const side = w.side || "neutral";
    const homeFinish =
      w.shots_known === false
        ? t("intel.corner_n", { n: esc(w.home_corners) })
        : t("intel.shot_n", { s: esc(w.home_shots), o: esc(w.home_on) });
    const awayFinish =
      w.shots_known === false
        ? t("intel.corner_n", { n: esc(w.away_corners) })
        : t("intel.shot_n", { s: esc(w.away_shots), o: esc(w.away_on) });
    const tone =
      w.pressing ? "hot" : side === "neutral" ? "calm" : "warm";
    pressureBody.innerHTML = `
      <div class="pressure-meter ${tone}">
        <div class="pressure-side">
          <span>${t("common.home")}</span>
          <strong>+${esc(w.home_da)}</strong>
          <small>DA · ${homeFinish}</small>
        </div>
        <div class="pressure-mid">
          <em>${esc(w.label)}</em>
          <strong>${
            side === "away" ? t("common.away") : side === "home" ? t("common.home") : t("intel.even")
          }</strong>
          <small>${t("intel.lead", { n: esc(w.da_lead), w: esc(w.window) })}</small>
        </div>
        <div class="pressure-side away">
          <span>${t("common.away")}</span>
          <strong>+${esc(w.away_da)}</strong>
          <small>DA · ${awayFinish}</small>
        </div>
      </div>
      <div class="pressure-bars">
        <div><i style="width:${Math.min(100, (w.home_da || 0) * 8)}%"></i><b>${t("common.home")}</b></div>
        <div class="away"><i style="width:${Math.min(100, (w.away_da || 0) * 8)}%"></i><b>${t("common.away")}</b></div>
      </div>
    `;
  }

  function renderChecklist() {
    const c = intel?.checklist;
    if (!checklistBody) return;
    if (!c?.ready) {
      checklistBody.innerHTML = `<div class="empty-state compact-empty">${t("intel.checklist_empty")}</div>`;
      return;
    }
    if (checklistScore) {
      checklistScore.textContent = `${c.score}/${c.total} · ${c.verdict}`;
      checklistScore.className = `status-chip ${c.pass ? "ok" : "soft"}`;
    }
    checklistBody.innerHTML = `
      <ul class="check-list">
        ${c.items
          .map(
            (it) => `
          <li class="${it.neutral ? "note" : it.ok ? "ok" : "no"}">
            <span class="mark">${it.neutral ? "–" : it.ok ? "✓" : "·"}</span>
            <span>${esc(it.label)}</span>
          </li>`
          )
          .join("")}
      </ul>
    `;
  }

  function renderProximity() {
    const rows = intel?.proximity || [];
    if (proximityCount) proximityCount.textContent = t("intel.proximity_active", { n: rows.length });
    if (!proximityBody) return;
    if (!rows.length) {
      proximityBody.innerHTML = `<div class="empty-state compact-empty">${t("intel.proximity_empty")}</div>`;
      return;
    }
    proximityBody.innerHTML = rows
      .map((p) => {
        const hit = p.status === "hit";
        const prog = Math.max(4, Math.min(100, Number(p.progress) || (hit ? 100 : 0)));
        const sideName = p.side === "away" ? t("common.away") : p.side === "home" ? t("common.home") : "";
        return `
        <button type="button" class="prox-row ${hit ? "hit" : "near"}" data-focus-minute="${esc(p.minute)}">
          <span class="prox-code">${esc(p.code || "—")}</span>
          <span class="prox-main">
            <strong>${hit ? t("dash.zone.hit") : t("dash.zone.near")} · ${esc(p.name || "")}</strong>
            <small>${esc(sideName)} @${esc(p.minute)}' · DA+${esc(p.dang_lead ?? 0)}</small>
            <i class="prox-bar"><b style="width:${prog}%"></b></i>
          </span>
          <span class="prox-pct">${hit ? "100" : prog}%</span>
        </button>`;
      })
      .join("");
  }

  function renderShotQuality() {
    const q = intel?.shot_quality;
    if (!shotQualityBody) return;
    if (!q?.ready) {
      shotQualityBody.innerHTML = `<div class="empty-state compact-empty">—</div>`;
      return;
    }
    if (q.shots_known === false) {
      shotQualityBody.innerHTML = `<p class="q-false">${esc(q.false_pressure?.label || "")}</p>`;
      return;
    }
    const side = (s, name) => `
      <div class="q-side">
        <span>${name}</span>
        <strong>${esc(s.on_ratio)}% on</strong>
        <small>${esc(s.on)}/${esc(s.total)} · ${esc(s.per_da)} / DA</small>
        <i><b style="width:${Math.min(100, s.on_ratio)}%"></b></i>
      </div>`;
    shotQualityBody.innerHTML = `
      <div class="q-grid">
        ${side(q.home, "Home")}
        ${side(q.away, "Away")}
      </div>
      <p class="q-false ${q.false_pressure.home || q.false_pressure.away ? "warn" : ""}">${esc(
        q.false_pressure.label
      )}</p>
    `;
  }

  function renderPossession() {
    const p = intel?.possession;
    if (!possessionBody) return;
    if (!p?.ready) {
      possessionBody.innerHTML = `<div class="empty-state compact-empty">—</div>`;
      return;
    }
    possessionBody.innerHTML = `
      <div class="poss-meters">
        <div>
          <span>Possession</span>
          <strong>${esc(p.possession.home)}% – ${esc(p.possession.away)}%</strong>
          <i><b style="width:${esc(p.possession.home)}%"></b></i>
        </div>
        <div>
          <span>Attacks</span>
          <strong>${esc(p.attacks.home)} – ${esc(p.attacks.away)}</strong>
        </div>
        <div>
          <span>Dangerous</span>
          <strong>${esc(p.dangerous.home)} – ${esc(p.dangerous.away)}</strong>
          <small>DA share Home ${esc(p.da_share_home)}%</small>
        </div>
      </div>
      <p class="poss-note">${esc(p.note)}</p>
    `;
  }

  function renderGoalContext() {
    const rows = intel?.goal_context || [];
    if (!goalContextBody) return;
    if (!rows.length) {
      goalContextBody.innerHTML = `<div class="empty-state compact-empty">${t("intel.goal_empty")}</div>`;
      return;
    }
    goalContextBody.innerHTML = rows
      .map(
        (g) => `
      <button type="button" class="goal-ctx ${esc(g.mood)}" data-focus-minute="${esc(g.minute)}">
        <strong>${esc(g.minute)}' · ${(g.side || "").toUpperCase()}</strong>
        <span>${esc(g.label)}</span>
        <small>DA ${esc(g.scorer_da)}/${esc(g.other_da)} · Sh ${esc(g.scorer_shots)} · ${esc(
          g.player || g.detail || ""
        )}</small>
      </button>`
      )
      .join("");
  }

  function renderSimilar() {
    const rows = intel?.similar || [];
    if (!similarBody) return;
    if (!rows.length) {
      similarBody.innerHTML = `<div class="empty-state compact-empty">${t("intel.similar_empty")}</div>`;
      return;
    }
    similarBody.innerHTML = rows
      .map(
        (m) => `
      <a class="similar-row" href="${esc(m.compare_url)}">
        <strong>${esc(m.home_name)} ${esc(m.score)} ${esc(m.away_name)}</strong>
        <small>${esc(m.elapsed)}' · ${esc(m.league || "")}</small>
      </a>`
      )
      .join("");
  }

  function renderNotes() {
    const rows = loadNotes();
    if (!notesBody) return;
    if (!rows.length) {
      notesBody.innerHTML = `<div class="empty-state compact-empty">${t("intel.notes_empty")}</div>`;
      return;
    }
    notesBody.innerHTML = rows
      .map(
        (n, idx) => `
      <div class="note-row">
        <button type="button" data-focus-minute="${esc(n.minute)}"><strong>${esc(
          n.minute
        )}'</strong> ${esc(n.text || "pin")}</button>
        <button type="button" class="note-del" data-del-note="${idx}" aria-label="${t("common.delete")}">×</button>
      </div>`
      )
      .join("");
  }

  function sliceCorners(c) {
    const range = window.Que789ChartRange || "all";
    if (!c?.labels?.length || range === "all") return c;
    const labels = c.labels;
    const maxMin = Number(labels[labels.length - 1] || 0);
    const status = String(matchMeta?.status || "").toUpperCase();
    const preSecond = status === "1H" || status === "HT";
    const keep = [];
    labels.forEach((lab, i) => {
      const minute = Number(lab || 0);
      if (range === "1h" && !preSecond && minute > 45) return;
      if (range === "2h" && (preSecond || minute < 45)) return;
      if (range === "15m" && minute < Math.max(0, maxMin - 15)) return;
      keep.push(i);
    });
    const pick = (arr) => keep.map((i) => arr?.[i] ?? 0);
    return {
      ...c,
      labels: pick(labels),
      cumulative: {
        home: pick(c.cumulative?.home),
        away: pick(c.cumulative?.away),
      },
      delta: {
        home: pick(c.delta?.home),
        away: pick(c.delta?.away),
      },
    };
  }

  function renderCorners() {
    const full = intel?.corners;
    const c = sliceCorners(full);
    if (!cornerPanel || !window.Chart) return;
    if (!full?.labels?.length) {
      cornerPanel.hidden = true;
      return;
    }
    cornerPanel.hidden = false;
    if (cornerMeta) {
      cornerMeta.textContent = `${t("history.stat_cor")} ${c.latest.home}-${c.latest.away}`;
    }
    const canvas = document.getElementById("cornerChart");
    if (!canvas) return;
    const theme = {
      home: getComputedStyle(document.documentElement).getPropertyValue("--home").trim() || "#2dd4bf",
      away: getComputedStyle(document.documentElement).getPropertyValue("--away").trim() || "#38bdf8",
      tick: getComputedStyle(document.documentElement).getPropertyValue("--muted").trim() || "#8aa",
      grid: getComputedStyle(document.documentElement).getPropertyValue("--chart-grid").trim() || "rgba(140,190,210,0.12)",
    };
    if (cornerChart) {
      cornerChart.data.labels = c.labels;
      cornerChart.data.datasets[0].data = c.cumulative.home;
      cornerChart.data.datasets[1].data = c.cumulative.away;
      cornerChart.data.datasets[2].data = c.delta.home;
      cornerChart.data.datasets[3].data = c.delta.away;
      cornerChart.data.datasets[0].borderColor = theme.home;
      cornerChart.data.datasets[1].borderColor = theme.away;
      cornerChart.data.datasets[2].backgroundColor = theme.home;
      cornerChart.data.datasets[3].backgroundColor = theme.away;
      cornerChart.options.animation.duration = c.labels.length > 36 ? 0 : 350;
      cornerChart.update("none");
      return;
    }
    cornerChart = new Chart(canvas.getContext("2d"), {
      type: "bar",
      data: {
        labels: c.labels,
        datasets: [
          {
            type: "line",
            label: t("common.home"),
            data: c.cumulative.home,
            borderColor: theme.home,
            backgroundColor: "rgba(48, 209, 88, 0.12)",
            fill: true,
            tension: 0.32,
            pointRadius: 0,
            pointHoverRadius: 5,
            borderWidth: 2.25,
            yAxisID: "y",
          },
          {
            type: "line",
            label: t("common.away"),
            data: c.cumulative.away,
            borderColor: theme.away,
            backgroundColor: "rgba(10, 132, 255, 0.12)",
            fill: true,
            tension: 0.32,
            pointRadius: 0,
            pointHoverRadius: 5,
            borderWidth: 2.25,
            yAxisID: "y",
          },
          {
            type: "bar",
            label: `${t("common.home")} +`,
            data: c.delta.home,
            backgroundColor: theme.home,
            borderRadius: 5,
            borderSkipped: false,
            yAxisID: "y1",
            barPercentage: 0.8,
          },
          {
            type: "bar",
            label: `${t("common.away")} +`,
            data: c.delta.away,
            backgroundColor: theme.away,
            borderRadius: 5,
            borderSkipped: false,
            yAxisID: "y1",
            barPercentage: 0.8,
          },
        ],
      },
      options: {
        responsive: true,
        maintainAspectRatio: false,
        animation: { duration: c.labels.length > 36 ? 0 : 350, easing: "easeOutQuart" },
        interaction: { mode: "index", intersect: false },
        plugins: {
          legend: { display: false },
          tooltip: {
            cornerRadius: 12,
            padding: 10,
            boxPadding: 5,
            usePointStyle: true,
            callbacks: {
              label(ctx) {
                const shown = Math.abs(ctx.parsed.y);
                return ` ${ctx.dataset.label}: ${shown}`;
              },
            },
          },
        },
        scales: {
          x: {
            ticks: { color: theme.tick, maxTicksLimit: 12, font: { size: 10 } },
            grid: { color: theme.grid },
          },
          y: {
            position: "left",
            ticks: {
              color: theme.tick,
              font: { size: 10 },
              stepSize: 1,
              callback: (v) => Math.abs(v),
            },
            grid: { color: theme.grid },
          },
          y1: {
            position: "right",
            grid: { drawOnChartArea: false },
            ticks: {
              color: theme.tick,
              font: { size: 10 },
              stepSize: 1,
              callback: (v) => Math.abs(v),
            },
          },
        },
      },
    });
  }

  function renderOddsMove(odds, match) {
    if (!oddsMove) return;
    if (!odds?.markets) {
      oddsMove.hidden = true;
      return;
    }
    const fid = match?.api_fixture_id || match?.id;
    const key = oddsKey(fid);
    const current = {
      mode: odds.mode,
      "1x2": odds.markets["1x2"] || null,
      ou: odds.markets.ou || null,
      at: Date.now(),
    };
    let base = null;
    try {
      base = JSON.parse(localStorage.getItem(key) || "null");
    } catch {
      base = null;
    }
    if (!base || base.mode !== current.mode) {
      try {
        localStorage.setItem(key, JSON.stringify(current));
      } catch (e) {}
      oddsMove.hidden = false;
      oddsMove.innerHTML = `<span class="odds-move-pill">${esc(
        odds.mode === "live" ? t("match.odds_live") : t("match.odds_pre")
      )}</span><span>${t("intel.odds_base")}</span>`;
      return;
    }
    const parts = [];
    const cur1 = current["1x2"];
    const base1 = base["1x2"];
    if (cur1 && base1) {
      ["home", "draw", "away"].forEach((k) => {
        const a = Number(base1[k]);
        const b = Number(cur1[k]);
        if (!a || !b) return;
        const d = b - a;
        if (Math.abs(d) < 0.01) return;
        parts.push(`${k.toUpperCase()} ${d > 0 ? "+" : ""}${d.toFixed(2)}`);
      });
    }
    oddsMove.hidden = false;
    oddsMove.innerHTML = parts.length
      ? `<span class="odds-move-pill">${t("intel.vs_session")}</span><span>${esc(parts.join(" · "))}</span>`
      : `<span class="odds-move-pill">${esc(odds.mode === "live" ? t("match.odds_live") : t("match.odds_pre"))}</span><span>${t("intel.odds_flat")}</span>`;
    // refresh baseline lightly every ~2 min
    if (Date.now() - (base.at || 0) > 120000) {
      try {
        localStorage.setItem(key, JSON.stringify(current));
      } catch (e) {}
    }
  }

  function buildExportText() {
    const ex = intel?.export || {};
    const notes = loadNotes()
      .map((n) => `· ${n.minute}' ${n.text || ""}`)
      .join("\n");
    return [
      `Que789 · ${ex.title || ""}`,
      `${ex.league || ""} · ${ex.minute || 0}'`,
      t("match.export_shape", { v: ex.analysis || "—" }),
      `Pressure: ${ex.pressure || "—"}`,
      `HIT: ${(ex.hits || []).join(", ") || "—"}`,
      `NEAR: ${(ex.nears || []).join(", ") || "—"}`,
      notes ? `Pins:\n${notes}` : "",
      typeof location !== "undefined" ? location.href : "",
    ]
      .filter(Boolean)
      .join("\n");
  }

  async function exportBrief() {
    const text = buildExportText();
    try {
      if (navigator.share) {
        await navigator.share({ title: "Que789 Match", text });
        return;
      }
    } catch (e) {}
    try {
      await navigator.clipboard.writeText(text);
      window.Que789?.notify?.(t("match.export_copied"), t("common.export"));
    } catch (e) {
      window.alert(text);
    }
  }

  function focusMinute(minute) {
    if (window.Que789MatchCharts?.focusMinute) {
      window.Que789MatchCharts.focusMinute(Number(minute));
    }
  }

  function renderAll(data) {
    intel = data?.intel || null;
    matchMeta = data || null;
    if (!intel || !Object.keys(intel).length) {
      if (radar) radar.hidden = true;
      if (strips) strips.hidden = true;
      if (secondary) secondary.hidden = true;
      return;
    }
    if (radar) radar.hidden = false;
    if (strips) strips.hidden = false;
    if (secondary) secondary.hidden = false;
    if (!userPickedWindow && intel.pressure?.default_window) {
      activeWindow = String(intel.pressure.default_window);
      pressureTabs?.querySelectorAll("[data-window]").forEach((c) => {
        c.classList.toggle("active", c.dataset.window === activeWindow);
      });
    }
    renderPressure();
    renderChecklist();
    renderProximity();
    renderShotQuality();
    renderPossession();
    renderGoalContext();
    renderSimilar();
    renderNotes();
    renderCorners();
    renderOddsMove(data.odds, data);
  }

  window.addEventListener("que789:chart-range", () => {
    if (intel) renderCorners();
  });

  window.addEventListener("theme:change", () => {
    // corner chart caches theme colors — force recreate with new CSS vars
    if (cornerChart) {
      try {
        cornerChart.destroy();
      } catch (e) {}
      cornerChart = null;
    }
    if (intel) renderCorners();
  });

  pressureTabs?.addEventListener("click", (e) => {
    const btn = e.target.closest("[data-window]");
    if (!btn) return;
    userPickedWindow = true;
    activeWindow = btn.dataset.window || "8";
    pressureTabs.querySelectorAll(".chip").forEach((c) => c.classList.remove("active"));
    btn.classList.add("active");
    renderPressure();
  });

  document.addEventListener("click", (e) => {
    const focus = e.target.closest("[data-focus-minute]");
    if (focus) {
      focusMinute(focus.dataset.focusMinute);
      return;
    }
    const del = e.target.closest("[data-del-note]");
    if (del) {
      const rows = loadNotes();
      rows.splice(Number(del.dataset.delNote), 1);
      saveNotes(rows);
      renderNotes();
    }
  });

  noteForm?.addEventListener("submit", (e) => {
    e.preventDefault();
    const minute = Number(document.getElementById("noteMinute")?.value);
    const text = (document.getElementById("noteText")?.value || "").trim();
    if (Number.isNaN(minute)) return;
    const rows = loadNotes();
    rows.unshift({ minute, text, at: Date.now() });
    saveNotes(rows);
    noteForm.reset();
    renderNotes();
    focusMinute(minute);
  });

  document.getElementById("btnExportBrief")?.addEventListener("click", exportBrief);

  window.Que789MatchIntel = {
    render: renderAll,
    exportBrief,
    pinMinute(minute, text = "") {
      const rows = loadNotes();
      rows.unshift({ minute: Number(minute), text, at: Date.now() });
      saveNotes(rows);
      renderNotes();
    },
  };
})();
