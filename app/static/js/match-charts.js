(() => {
  const matchId = window.MATCH_ID;
  const hero = document.getElementById("matchHero");
  const oddsPanel = document.getElementById("oddsPanel");
  const oddsGrid = document.getElementById("oddsGrid");
  const oddsMeta = document.getElementById("oddsMeta");
  const oddsBadge = document.getElementById("oddsBadge");
  const statCard = document.getElementById("statCard");
  const analysisCard = document.getElementById("analysisCard");
  const eventCard = document.getElementById("eventCard");
  const matchToolbar = document.getElementById("matchToolbar");
  const qualityBadge = document.getElementById("qualityBadge");
  const periodsGrid = document.getElementById("periodsGrid");
  const period1H = document.getElementById("period1H");
  const period2H = document.getElementById("period2H");
  const signalList = document.getElementById("signalList");
  const btnWatchMatch = document.getElementById("btnWatchMatch");
  const btnShareMatch = document.getElementById("btnShareMatch");
  const btnCompareMatch = document.getElementById("btnCompareMatch");

  let attackChart;
  let shotChart;
  let loading = false;
  let lastData = null;
  let finished = false;

  function esc(s) {
    return String(s ?? "")
      .replace(/&/g, "&amp;")
      .replace(/</g, "&lt;")
      .replace(/>/g, "&gt;")
      .replace(/"/g, "&quot;");
  }

  function cssVar(name, fallback) {
    return (
      getComputedStyle(document.documentElement).getPropertyValue(name).trim() ||
      fallback
    );
  }

  function themeColors() {
    return {
      home: cssVar("--home", "#3dcf7a"),
      away: cssVar("--away", "#3ec3ff"),
      diff: cssVar("--diff", "#d4a017"),
      warn: cssVar("--warn", "#d4a017"),
      accent: cssVar("--accent", "#1ec8a5"),
      grid: cssVar("--chart-grid", "rgba(140,190,210,0.12)"),
      tick: cssVar("--muted", "#8aa3b5"),
      text: cssVar("--text", "#e7f2f7"),
      panel: cssVar("--bg1", "#0d1a24"),
      shotOn: cssVar("--shot-on", "#4aa3ff"),
      shotOff: cssVar("--shot-off", "#2a3440"),
      shotOffBorder: cssVar("--shot-off-border", "#667788"),
      line: cssVar("--line", "rgba(140,190,210,0.16)"),
    };
  }

  function isGoalEvent(ev) {
    const type = String(ev?.event_type || "").toLowerCase();
    const detail = String(ev?.detail || "").toLowerCase();
    if (!type.includes("goal")) return false;
    if (detail.includes("cancelled") || detail.includes("disallowed")) return false;
    return true;
  }

  function extractGoals(events) {
    return (events || [])
      .filter(isGoalEvent)
      .map((ev) => ({
        minute: Number(ev.minute) || 0,
        side: String(ev.team_side || "home").toLowerCase() === "away" ? "away" : "home",
        player: ev.player_name || "",
        detail: ev.detail || "",
        ownGoal: String(ev.detail || "").toLowerCase().includes("own"),
      }))
      .sort((a, b) => a.minute - b.minute);
  }

  function findMinuteIndex(labels, minute) {
    const mins = (labels || []).map((v) => Number(v));
    if (!mins.length) return -1;
    let best = 0;
    let bestDist = Math.abs(mins[0] - minute);
    for (let i = 1; i < mins.length; i += 1) {
      const d = Math.abs(mins[i] - minute);
      if (d < bestDist) {
        best = i;
        bestDist = d;
      }
    }
    return best;
  }

  function roundRectPath(ctx, x, y, w, h, r) {
    const rr = Math.min(r, w / 2, h / 2);
    ctx.beginPath();
    ctx.moveTo(x + rr, y);
    ctx.arcTo(x + w, y, x + w, y + h, rr);
    ctx.arcTo(x + w, y + h, x, y + h, rr);
    ctx.arcTo(x, y + h, x, y, rr);
    ctx.arcTo(x, y, x + w, y, rr);
    ctx.closePath();
  }

  /** Vertical markers where goals were scored. */
  const goalMarkerPlugin = {
    id: "ppGoalMarkers",
    afterDatasetsDraw(chart) {
      const goals = chart.options?.plugins?.ppGoalMarkers?.goals || [];
      if (!goals.length) return;

      const { ctx, chartArea, scales } = chart;
      const xScale = scales.x;
      const yScale = scales.y;
      if (!chartArea || !xScale || !yScale) return;

      const colors = themeColors();
      const labels = chart.data.labels || [];
      const byMinute = new Map();
      goals.forEach((g) => {
        const key = g.minute;
        if (!byMinute.has(key)) byMinute.set(key, []);
        byMinute.get(key).push(g);
      });

      ctx.save();
      byMinute.forEach((group, minute) => {
        const idx = findMinuteIndex(labels, minute);
        if (idx < 0) return;
        const x = xScale.getPixelForValue(idx);
        if (x < chartArea.left - 2 || x > chartArea.right + 2) return;

        // Dashed vertical line
        ctx.beginPath();
        ctx.setLineDash([4, 4]);
        ctx.strokeStyle = hexAlpha(colors.warn || colors.diff, 0.55);
        ctx.lineWidth = 1.5;
        ctx.moveTo(x, chartArea.top);
        ctx.lineTo(x, chartArea.bottom);
        ctx.stroke();
        ctx.setLineDash([]);

        group.forEach((g, gi) => {
          const sideColor = g.side === "away" ? colors.away : colors.home;
          const badgeY = chartArea.top + 14 + gi * 22;
          const own = g.ownGoal ? " · " + t("match.ev.own_goal") : "";
          const badgeText = `⚽ ${minute}'${own}`;
          ctx.font = "700 10px Prompt, sans-serif";
          const badgeW = Math.ceil(ctx.measureText(badgeText).width) + 16;
          const badgeH = 18;
          const bx = Math.min(
            Math.max(x - badgeW / 2, chartArea.left + 2),
            chartArea.right - badgeW - 2
          );

          roundRectPath(ctx, bx, badgeY - badgeH / 2, badgeW, badgeH, 9);
          ctx.fillStyle = hexAlpha(sideColor, 0.92);
          ctx.fill();
          ctx.lineWidth = 1;
          ctx.strokeStyle = hexAlpha(colors.panel, 0.7);
          ctx.stroke();

          // Dot marker on zero line
          const zeroY = yScale.getPixelForValue(0);
          ctx.beginPath();
          ctx.fillStyle = sideColor;
          ctx.strokeStyle = colors.panel;
          ctx.lineWidth = 2;
          ctx.arc(x, zeroY, 5, 0, Math.PI * 2);
          ctx.fill();
          ctx.stroke();

          ctx.fillStyle = "#041018";
          ctx.textAlign = "center";
          ctx.textBaseline = "middle";
          ctx.fillText(badgeText, bx + badgeW / 2, badgeY);
        });
      });
      ctx.restore();
    },
  };

  /** Soft zone bands: interest / avoid / late surge */
  const zonePlugin = {
    id: "ppZones",
    beforeDatasetsDraw(chart) {
      const zones = chart.options?.plugins?.ppZones?.zones || [];
      if (!zones.length) return;
      const { ctx, chartArea, scales } = chart;
      const xScale = scales.x;
      if (!chartArea || !xScale) return;
      const labels = chart.data.labels || [];
      ctx.save();
      zones.forEach((z) => {
        const i0 = findMinuteIndex(labels, z.start);
        const i1 = findMinuteIndex(labels, z.end);
        if (i0 < 0 && i1 < 0) return;
        const a = xScale.getPixelForValue(Math.max(0, i0 < 0 ? i1 : i0));
        const b = xScale.getPixelForValue(Math.max(0, i1 < 0 ? i0 : i1));
        const left = Math.min(a, b) - 4;
        const width = Math.max(8, Math.abs(b - a) + 8);
        let fill = "rgba(30,200,165,0.08)";
        if (z.kind === "avoid") fill = "rgba(239,68,68,0.10)";
        if (z.kind === "late") fill = "rgba(245,158,11,0.10)";
        ctx.fillStyle = fill;
        ctx.fillRect(left, chartArea.top, width, chartArea.bottom - chartArea.top);
      });
      ctx.restore();
    },
  };

  /** Compact markers where alert conditions first trigger. */
  const condMarkerPlugin = {
    id: "ppCondMarkers",
    afterDatasetsDraw(chart) {
      const triggers = chart.options?.plugins?.ppCondMarkers?.triggers || [];
      if (!triggers.length) return;

      const { ctx, chartArea, scales } = chart;
      const xScale = scales.x;
      const yScale = scales.y;
      if (!chartArea || !xScale || !yScale) return;

      const colors = themeColors();
      const labels = chart.data.labels || [];
      const accent = colors.accent || colors.diff || "#1ec8a5";
      const grouped = new Map();
      triggers.forEach((row) => {
        const minute = Number(row.minute) || 0;
        if (!grouped.has(minute)) grouped.set(minute, []);
        grouped.get(minute).push(row);
      });

      ctx.save();
      [...grouped.entries()].forEach(([minute, group], ti) => {
        const t = group[0];
        const idx = findMinuteIndex(labels, minute);
        if (idx < 0) return;
        const x = xScale.getPixelForValue(idx);
        if (x < chartArea.left - 2 || x > chartArea.right + 2) return;

        const sides = new Set(group.map((row) => row.side));
        const sideColor = sides.size === 1 && t.side === "away" ? colors.away : sides.size === 1 ? colors.home : accent;
        const zeroY = yScale.getPixelForValue(0);

        // Subtle dotted guide (lighter than goal dashes)
        ctx.beginPath();
        ctx.setLineDash([2, 4]);
        ctx.strokeStyle = hexAlpha(accent, 0.35);
        ctx.lineWidth = 1;
        ctx.moveTo(x, chartArea.top + 26);
        ctx.lineTo(x, chartArea.bottom - 22);
        ctx.stroke();
        ctx.setLineDash([]);

        // Diamond on zero line
        const d = 5;
        ctx.beginPath();
        ctx.moveTo(x, zeroY - d);
        ctx.lineTo(x + d, zeroY);
        ctx.lineTo(x, zeroY + d);
        ctx.lineTo(x - d, zeroY);
        ctx.closePath();
        ctx.fillStyle = sideColor;
        ctx.strokeStyle = colors.panel;
        ctx.lineWidth = 1.5;
        ctx.fill();
        ctx.stroke();

        // Compact label near bottom: "HP 64'"
        const label = group.length > 1 ? `${group.length} · ${minute}'` : `${t.label || "Cond"} ${minute}'`;
        ctx.font = "700 9px Prompt, sans-serif";
        const tw = Math.ceil(ctx.measureText(label).width) + 10;
        const th = 15;
        const stack = ti % 3;
        const by = chartArea.bottom - 10 - stack * 16;
        const bx = Math.min(
          Math.max(x - tw / 2, chartArea.left + 2),
          chartArea.right - tw - 2
        );
        roundRectPath(ctx, bx, by - th / 2, tw, th, 7);
        ctx.fillStyle = hexAlpha(accent, 0.92);
        ctx.fill();
        ctx.strokeStyle = hexAlpha(colors.panel, 0.55);
        ctx.lineWidth = 1;
        ctx.stroke();
        ctx.fillStyle = "#041018";
        ctx.textAlign = "center";
        ctx.textBaseline = "middle";
        ctx.fillText(label, bx + tw / 2, by);
      });
      ctx.restore();
    },
  };

  /** Draw numeric labels on chart points (every step + always on last point). */
  const valueLabelPlugin = {
    id: "ppValueLabels",
    afterDatasetsDraw(chart) {
      const { ctx } = chart;
      const colors = themeColors();
      const isBar = chart.config.type === "bar";
      const step = isBar ? 5 : 8;

      chart.data.datasets.forEach((ds, dsIndex) => {
        const meta = chart.getDatasetMeta(dsIndex);
        if (!meta || meta.hidden || !meta.data?.length) return;

        const values = ds.data || [];
        const n = values.length;
        const dense = n > 20;
        ctx.save();
        ctx.font = "600 11px Prompt, sans-serif";
        ctx.textAlign = "center";
        ctx.textBaseline = isBar ? "bottom" : "middle";

        for (let i = 0; i < n; i += 1) {
          const raw = Number(values[i]);
          if (!Number.isFinite(raw) || raw === 0) continue;
          const isLast = i === n - 1;
          if (!isLast && (dense || i % step !== 0)) continue;

          const el = meta.data[i];
          if (!el) continue;
          const { x, y } = el.getProps(["x", "y"], true);
          const label = String(Math.abs(Math.round(raw)));
          const padY = isBar ? (raw >= 0 ? -4 : 12) : 0;
          let lx = x;
          if (isLast && !isBar) {
            const half = ctx.measureText(label).width / 2;
            lx = Math.min(x + 14, chart.width - half - 2);
          }
          const ly = y + padY;

          // Halo for readability on both themes
          ctx.lineWidth = 3;
          ctx.strokeStyle = colors.panel;
          ctx.fillStyle = ds.borderColor || ds.backgroundColor || colors.text;
          if (isLast) {
            ctx.font = "700 12px Prompt, sans-serif";
          } else {
            ctx.font = "600 10px Prompt, sans-serif";
            ctx.globalAlpha = 0.85;
          }
          ctx.strokeText(label, lx, ly);
          ctx.fillText(label, lx, ly);
          ctx.globalAlpha = 1;
        }
        ctx.restore();
      });
    },
  };

  const crosshairPlugin = {
    id: "ppCrosshair",
    afterDatasetsDraw(chart) {
      const active = chart.tooltip?.getActiveElements?.() || [];
      if (!active.length) return;
      const x = active[0].element?.x;
      const area = chart.chartArea;
      if (x == null || !area) return;
      const ctx = chart.ctx;
      ctx.save();
      ctx.beginPath();
      ctx.moveTo(x, area.top);
      ctx.lineTo(x, area.bottom);
      ctx.lineWidth = 1;
      ctx.setLineDash([3, 3]);
      ctx.strokeStyle = "rgba(142, 142, 147, 0.45)";
      ctx.stroke();
      ctx.restore();
    },
  };

  const liveHeadPlugin = {
    id: "ppLiveHead",
    afterDatasetsDraw(chart) {
      const meta0 = chart.getDatasetMeta(0);
      const meta1 = chart.getDatasetMeta(1);
      const pts = [meta0?.data?.[meta0.data.length - 1], meta1?.data?.[meta1.data.length - 1]];
      const colors = [chart.data.datasets[0]?.borderColor, chart.data.datasets[1]?.borderColor];
      const ctx = chart.ctx;
      pts.forEach((pt, idx) => {
        if (!pt || pt.skip) return;
        ctx.save();
        ctx.beginPath();
        ctx.arc(pt.x, pt.y, 6, 0, Math.PI * 2);
        ctx.fillStyle = hexAlpha(colors[idx] || "#0a84ff", 0.24);
        ctx.fill();
        ctx.beginPath();
        ctx.arc(pt.x, pt.y, 3.2, 0, Math.PI * 2);
        ctx.fillStyle = colors[idx] || "#0a84ff";
        ctx.fill();
        ctx.restore();
      });
    },
  };

  function makeAreaGradient(chart, color, isHome) {
    const area = chart?.chartArea;
    if (!area) return hexAlpha(color, 0.12);
    const ctx = chart.ctx;
    const grad = isHome
      ? ctx.createLinearGradient(0, area.top, 0, area.bottom)
      : ctx.createLinearGradient(0, area.bottom, 0, area.top);
    grad.addColorStop(0, hexAlpha(color, 0.26));
    grad.addColorStop(0.55, hexAlpha(color, 0.04));
    grad.addColorStop(1, hexAlpha(color, 0.0));
    return grad;
  }

  let chartRange = "all";
  let chartMode = "cumulative";
  let lastChartPayload = null;
  let matchStatus = "";

  function sliceChartSeries(chart) {
    const labels = chart.labels || [];
    const dang = chart.dangerous || { home: [], away: [], diff: [] };
    const shots = chart.shots || { on_home: [], off_home: [], on_away: [], off_away: [] };
    const idxs = [];
    const maxMin = labels.length ? Number(labels[labels.length - 1] || 0) : 0;
    const preSecond = matchStatus === "1H" || matchStatus === "HT";
    for (let i = 0; i < labels.length; i++) {
      const m = Number(labels[i] || 0);
      if (chartRange === "1h" && !preSecond && m > 45) continue;
      if (chartRange === "2h" && (preSecond || m < 45)) continue;
      if (chartRange === "15m" && m < Math.max(0, maxMin - 15)) continue;
      idxs.push(i);
    }
    const pick = (arr) => idxs.map((i) => arr?.[i] ?? 0);
    let h = pick(dang.home);
    let a = pick(dang.away);
    let d = pick(dang.diff);
    if (chartMode === "momentum") {
      const dh = [];
      const da = [];
      const dd = [];
      for (let i = 0; i < h.length; i++) {
        const prevIdx = idxs[i] - 1;
        const prevH = prevIdx >= 0 ? (dang.home?.[prevIdx] ?? 0) : 0;
        const prevA = prevIdx >= 0 ? (dang.away?.[prevIdx] ?? 0) : 0;
        const vh = Math.max(0, (h[i] ?? 0) - prevH);
        const va = Math.min(0, (a[i] ?? 0) - prevA);
        dh.push(vh);
        da.push(va);
        dd.push(vh + va);
      }
      h = dh;
      a = da;
      d = dd;
    }
    return {
      labels: idxs.map((i) => labels[i]),
      dangerous: { home: h, away: a, diff: d },
      shots: {
        on_home: pick(shots.on_home),
        off_home: pick(shots.off_home),
        on_away: pick(shots.on_away),
        off_away: pick(shots.off_away),
      },
    };
  }

  function commonOptions(
    ySuggested,
    colors,
    { isBar = false, goals = [], triggers = [], zones = [], pointCount = 0 } = {}
  ) {
    const topPad = goals.length ? 28 : 10;
    const bottomPad = triggers.length ? 22 : 2;
    return {
      responsive: true,
      maintainAspectRatio: false,
      animation: { duration: pointCount > 36 ? 0 : 450, easing: "easeOutQuart" },
      interaction: { mode: "index", intersect: false },
      layout: { padding: { top: topPad, right: 28, bottom: bottomPad, left: 4 } },
      onClick(evt, elements, chart) {
        if (!elements?.length) return;
        const minute = chart.data.labels?.[elements[0].index];
        if (minute == null) return;
        const input = document.getElementById("noteMinute");
        if (input) input.value = String(minute);
        focusMinute(Number(minute));
      },
      plugins: {
        legend: { display: false },
        ppGoalMarkers: { goals },
        ppCondMarkers: { triggers },
        ppZones: { zones },
        tooltip: {
          backgroundColor: colors.panel,
          borderColor: colors.line,
          borderWidth: 1,
          cornerRadius: 12,
          padding: 10,
          boxPadding: 5,
          usePointStyle: true,
          titleColor: colors.text,
          bodyColor: colors.text,
          titleFont: { family: "-apple-system, BlinkMacSystemFont, Prompt, sans-serif", weight: "600", size: 12 },
          bodyFont: { family: "-apple-system, BlinkMacSystemFont, Prompt, sans-serif", size: 12 },
          callbacks: {
            title(items) {
              const minute = items?.[0]?.label;
              const lines = [`${t("common.minute")} ${minute}'`];
              const atGoal = (goals || []).filter((g) => Number(g.minute) === Number(minute));
              atGoal.forEach((g) => {
                lines.push(
                  `⚽ ${g.side === "away" ? t("common.away") : t("common.home")}${
                    g.ownGoal ? " · " + t("match.ev.own_goal") : ""
                  }${g.player ? " · " + g.player : ""}`
                );
              });
              const atTrig = (triggers || []).filter(
                (tr) => Number(tr.minute) === Number(minute)
              );
              atTrig.forEach((tr) => {
                lines.push(
                  `⚡ ${tr.label || tr.name || "Cond"} · ${
                    tr.side === "away" ? t("common.away") : t("common.home")
                  }`
                );
              });
              return lines;
            },
            label(ctx) {
              const v = ctx.parsed.y;
              const signed = !isBar && ctx.datasetIndex === 2;
              const shown = signed ? v : Math.abs(v);
              return ` ${ctx.dataset.label}: ${shown}`;
            },
          },
        },
      },
      scales: {
        x: {
          stacked: !!isBar,
          grid: { color: colors.grid },
          ticks: {
            color: colors.tick,
            maxTicksLimit: 14,
            autoSkip: true,
            font: { family: "Prompt", size: 11 },
          },
          title: {
            display: true,
            text: t("common.minute"),
            color: colors.tick,
            font: { family: "Prompt", size: 12, weight: "600" },
            padding: { top: 4 },
          },
        },
        y: {
          stacked: !!isBar,
          grid: { color: colors.grid },
          ticks: {
            color: colors.tick,
            font: { family: "Prompt", size: 11 },
            callback(v) {
              return Math.abs(v);
            },
          },
          title: { display: false },
          suggestedMin: -ySuggested,
          suggestedMax: ySuggested,
        },
      },
    };
  }

  function ensureCharts(chart, events, triggers, zones = []) {
    lastChartPayload = { chart, events, triggers, zones };
    const sliced = sliceChartSeries(chart);
    const colors = themeColors();
    const goals = extractGoals(events);
    const conds = triggers || [];
    const zoneRows = zones || [];
    const labels = sliced.labels;
    const dang = sliced.dangerous;
    const shots = sliced.shots;
    const scaleFloor = chartMode === "momentum" ? 2 : 8;
    const maxDang = Math.max(
      scaleFloor,
      ...dang.home.map(Math.abs),
      ...dang.away.map(Math.abs),
      ...dang.diff.map(Math.abs)
    );
    const maxShot = Math.max(
      2,
      ...shots.on_home,
      ...shots.off_home,
      ...shots.on_away.map(Math.abs),
      ...shots.off_away.map(Math.abs)
    );

    const lastIdx = Math.max(0, (labels?.length || 1) - 1);
    const pointRadii = (arr) =>
      (arr || []).map((_, i) => (i === lastIdx || i % 8 === 0 ? 3 : 0));

    const attackData = {
      labels,
      datasets: [
        {
          label: chartMode === "momentum" ? t("match.chart_home_delta") : t("common.home"),
          data: dang.home,
          borderColor: colors.home,
          backgroundColor: (ctx) => makeAreaGradient(ctx.chart, colors.home, true),
          fill: "origin",
          tension: 0.32,
          pointRadius: pointRadii(dang.home),
          pointHoverRadius: 6,
          pointHoverBorderWidth: 2,
          borderWidth: 2.25,
        },
        {
          label: chartMode === "momentum" ? t("match.chart_away_delta") : t("common.away"),
          data: dang.away,
          borderColor: colors.away,
          backgroundColor: (ctx) => makeAreaGradient(ctx.chart, colors.away, false),
          fill: "origin",
          tension: 0.32,
          pointRadius: pointRadii(dang.away),
          pointHoverRadius: 6,
          pointHoverBorderWidth: 2,
          borderWidth: 2.25,
        },
        {
          label: chartMode === "momentum" ? t("match.chart_net_delta") : "Diff",
          data: dang.diff,
          borderColor: colors.diff,
          borderDash: [5, 4],
          fill: false,
          tension: 0.28,
          pointRadius: 0,
          pointHoverRadius: 5,
          borderWidth: 1.75,
        },
      ],
    };

    const shotData = {
      labels,
      datasets: [
        {
          label: `${t("common.home")} · ${t("match.on_target")}`,
          data: shots.on_home,
          backgroundColor: colors.shotOn,
          borderSkipped: false,
          borderRadius: 3,
        },
        {
          label: `${t("common.home")} · ${t("match.off_target")}`,
          data: shots.off_home,
          backgroundColor: colors.shotOff,
          borderColor: colors.shotOffBorder,
          borderWidth: 1,
          borderSkipped: false,
          borderRadius: 3,
        },
        {
          label: `${t("common.away")} · ${t("match.on_target")}`,
          data: shots.on_away,
          backgroundColor: colors.shotOn,
          borderSkipped: false,
          borderRadius: 3,
        },
        {
          label: `${t("common.away")} · ${t("match.off_target")}`,
          data: shots.off_away,
          backgroundColor: colors.shotOff,
          borderColor: colors.shotOffBorder,
          borderWidth: 1,
          borderSkipped: false,
          borderRadius: 3,
        },
      ],
    };

    const attackOpts = commonOptions(maxDang + 2, colors, {
      isBar: false,
      goals,
      triggers: conds,
      zones: zoneRows,
      pointCount: labels.length,
    });
    const shotOpts = commonOptions(maxShot + 1, colors, {
      isBar: true,
      goals,
      triggers: conds,
      zones: zoneRows,
      pointCount: labels.length,
    });

    if (!attackChart) {
      attackChart = new Chart(document.getElementById("attackChart"), {
        type: "line",
        data: attackData,
        options: attackOpts,
        plugins: [zonePlugin, crosshairPlugin, valueLabelPlugin, goalMarkerPlugin, condMarkerPlugin, liveHeadPlugin],
      });
    } else {
      attackChart.data = attackData;
      attackChart.options = attackOpts;
      attackChart.update("none");
    }

    const shotCanvas = document.getElementById("shotChart");
    const shotPanel = document.getElementById("shotPanel");
    const shotKnown = [shots.on_home, shots.off_home, shots.on_away, shots.off_away].some(
      (series) => (series || []).some((v) => Math.abs(Number(v) || 0) > 0)
    );
    const shotMissing = document.getElementById("shotMissing");
    const shotBox = shotPanel?.querySelector(".chart-box");
    const shotLegend = shotPanel?.querySelector(".legend");
    const shotSub = shotPanel?.querySelector(".panel-head p");
    if (shotMissing) shotMissing.hidden = shotKnown;
    if (shotBox) shotBox.hidden = !shotKnown;
    if (shotLegend) shotLegend.hidden = !shotKnown;
    if (shotSub) shotSub.hidden = !shotKnown;
    if (!shotKnown && shotChart) {
      try { shotChart.destroy(); } catch (e) {}
      shotChart = null;
    }
    if (shotKnown && shotCanvas) {
      if (!shotChart) {
        shotChart = new Chart(shotCanvas, {
          type: "bar",
          data: shotData,
          options: shotOpts,
          plugins: [zonePlugin, valueLabelPlugin, goalMarkerPlugin, condMarkerPlugin],
        });
      } else {
        shotChart.data = shotData;
        shotChart.options = shotOpts;
        shotChart.update("none");
      }
    }
  }

  function focusMinute(minute) {
    if (!attackChart) return;
    const labels = attackChart.data.labels || [];
    let idx = labels.findIndex((v) => Number(v) === Number(minute));
    if (idx < 0) {
      let best = 0;
      let bestD = Infinity;
      labels.forEach((v, i) => {
        const d = Math.abs(Number(v) - Number(minute));
        if (d < bestD) {
          bestD = d;
          best = i;
        }
      });
      idx = best;
    }
    const meta = attackChart.getDatasetMeta(0);
    const pt = meta?.data?.[idx];
    if (pt) {
      attackChart.setActiveElements([{ datasetIndex: 0, index: idx }]);
      attackChart.tooltip.setActiveElements([{ datasetIndex: 0, index: idx }], {
        x: pt.x,
        y: pt.y,
      });
      attackChart.update("none");
      document.getElementById("attackChart")?.scrollIntoView({ behavior: "smooth", block: "center" });
    }
  }

  window.Que789MatchCharts = { focusMinute };

  function hexAlpha(color, alpha) {
    if (!color) return `rgba(0,0,0,${alpha})`;
    if (color.startsWith("rgba")) {
      return color.replace(/rgba?\(([^)]+)\)/, (_, body) => {
        const parts = body.split(",").map((p) => p.trim());
        return `rgba(${parts[0]}, ${parts[1]}, ${parts[2]}, ${alpha})`;
      });
    }
    if (color.startsWith("rgb")) {
      return color.replace("rgb(", "rgba(").replace(")", `, ${alpha})`);
    }
    const hex = color.replace("#", "");
    if (hex.length !== 6) return color;
    const r = parseInt(hex.slice(0, 2), 16);
    const g = parseInt(hex.slice(2, 4), 16);
    const b = parseInt(hex.slice(4, 6), 16);
    return `rgba(${r}, ${g}, ${b}, ${alpha})`;
  }

  function fmtOdd(v) {
    if (v == null || Number.isNaN(Number(v))) return "—";
    return Number(v).toFixed(2);
  }

  function ahLabel(line) {
    if (line == null) return "AH";
    const n = Number(line);
    if (Number.isNaN(n)) return "AH";
    return n > 0 ? `AH +${n}` : `AH ${n}`;
  }

  function renderHero(m) {
    if (!hero) return;
    hero.innerHTML = `
      <div class="league-line">${esc(m.league || "-")}${m.country ? " · " + esc(m.country) : ""}${m.is_demo ? " · " + esc(t("match.tag_demo")) : ""} · ${m.is_history ? `<span class="ft-pill">${esc(t("match.tag_ft"))} ${esc(m.elapsed || 90)}'</span>` : `<span class="live-dot">${esc(m.elapsed)}'</span>`}</div>
      <div class="scoreline">
        <div class="team-name" title="${esc(m.home_name)}">${esc(m.home_name)}</div>
        <div class="score">${esc(m.home_goals)} - ${esc(m.away_goals)}</div>
        <div class="team-name away" title="${esc(m.away_name)}">${esc(m.away_name)}</div>
      </div>
    `;
  }

  function renderToolbar(m) {
    if (!matchToolbar) return;
    matchToolbar.hidden = false;
    const q = m.quality || {};
    if (qualityBadge) {
      qualityBadge.textContent = q.label || "—";
      qualityBadge.className = `quality-badge level-${q.level || "unknown"}`;
      const sourceName = !q.source || q.source === "unknown" ? t("quality.unknown") : q.source;
      qualityBadge.title = t("quality.tip", {
        source: sourceName,
        n: q.snapshot_count || 0,
      });
    }
    if (btnWatchMatch) {
      btnWatchMatch.textContent = m.watched ? t("match.watching_btn") : t("match.watch_btn");
      btnWatchMatch.dataset.watched = m.watched ? "1" : "0";
    }
    if (btnCompareMatch) {
      btnCompareMatch.href = `/compare?a=${m.id}`;
    }
  }

  function periodHTML(p, title) {
    if (!p?.ready) {
      return `<h3>${title}</h3><div class="muted">${t("match.period_empty")}</div>`;
    }
    return `
      <h3>${title}</h3>
      <div class="period-score">${p.goals_home ?? 0} - ${p.goals_away ?? 0}</div>
      <div class="muted period-note">${t("match.period_goals")}</div>
      <div class="period-stats">
        <div><strong>${p.dang_attacks_home}-${p.dang_attacks_away}</strong><span>${t("history.stat_da")} (${p.dang_diff >= 0 ? "+" : ""}${p.dang_diff})</span></div>
        <div><strong>${p.corners_home}-${p.corners_away}</strong><span>${t("history.stat_cor")}</span></div>
      </div>
    `;
  }

  function renderPeriods(m) {
    if (!periodsGrid) return;
    const p = m.periods || {};
    periodsGrid.hidden = false;
    if (period1H) period1H.innerHTML = periodHTML(p.first_half, t("match.period_1h"));
    if (period2H) period2H.innerHTML = periodHTML(p.second_half, t("match.period_2h"));
  }

  function renderSignals(m) {
    if (!signalList) return;
    const rows = m.signals || [];
    const triggers = m.triggers || [];
    const parts = [];
    if (triggers.length) {
      parts.push(
        `<div class="trigger-row">${triggers
          .map(
            (tr) => {
              const sideName = tr.side === "away" ? t("common.away") : t("common.home");
              return `
          <button class="signal-chip trigger ${esc(tr.side)}" type="button"
            data-signal-minute="${esc(tr.minute)}"
            title="${esc(tr.name || tr.label)} · ${esc(sideName)} @${esc(tr.minute)}'">
            <strong>${esc(tr.minute)}'</strong>
            <span>${esc(tr.label || tr.name)}</span>
            <em>${esc(sideName)} · DA+${esc(tr.dang_lead ?? 0)}</em>
          </button>`;
            }
          )
          .join("")}</div>`
      );
    }
    if (rows.length) {
      parts.push(
        rows
          .map(
            (s) => `
        <button class="signal-chip ${esc(s.side)}" type="button" data-signal-minute="${esc(s.minute)}" title="${esc(t("match.go_minute", { n: s.minute }))}">
          <strong>${esc(s.minute)}'</strong>
          <span>${t("match.signal_press", { side: s.side === "away" ? t("common.away") : t("common.home") })}</span>
          <em>DA+${esc(s.dang_lead)}</em>
          <small>${esc(s.score || "")}</small>
        </button>`
          )
          .join("")
      );
    }
    if (!parts.length) {
      signalList.innerHTML = `<div class="empty-state compact-empty">${t("match.no_signals_trigger")}</div>`;
      return;
    }
    signalList.innerHTML = parts.join("");
  }

  function renderOdds(m) {
    if (!oddsPanel || !oddsGrid) return;
    const odds = m.odds;
    const mk = odds?.markets;
    if (!mk) {
      oddsPanel.hidden = true;
      return;
    }
    oddsPanel.hidden = false;
    const mode = odds.mode === "live" ? t("match.odds_live") : t("match.odds_pre");
    const blocked = odds.flags?.blocked ? t("match.suspended") : "";
    if (oddsBadge) oddsBadge.textContent = mode + blocked;
    if (oddsMeta) {
      oddsMeta.textContent = `${odds.bookmaker || "Bookmaker"}${
        odds.updated_at
          ? t("match.odds_updated") + (window.PulsePitch?.formatAppTime?.(odds.updated_at) || "")
          : ""
      }`;
    }
    const cards = [];
    if (mk["1x2"]) {
      const x = mk["1x2"];
      cards.push(`
        <div class="odds-card">
          <div class="odds-card-head">1X2</div>
          <div class="odds-card-row three">
            <div><span>1</span><strong>${fmtOdd(x.home)}</strong></div>
            <div><span>X</span><strong>${fmtOdd(x.draw)}</strong></div>
            <div><span>2</span><strong>${fmtOdd(x.away)}</strong></div>
          </div>
        </div>`);
    }
    if (mk.ah) {
      const ah = mk.ah;
      cards.push(
        ah.home != null
          ? `<div class="odds-card">
              <div class="odds-card-head">${ahLabel(ah.line)}</div>
              <div class="odds-card-row two">
                <div><span>${t("common.home")}</span><strong>${fmtOdd(ah.home)}</strong></div>
                <div><span>${t("common.away")}</span><strong>${fmtOdd(ah.away)}</strong></div>
              </div>
            </div>`
          : `<div class="odds-card">
              <div class="odds-card-head">${t("match.odds_handicap")}</div>
              <div class="odds-card-row two">
                <div><span>${t("match.odds_live")}</span><strong>${esc(ah.line || "—")}</strong></div>
                <div><span>${t("match.odds_pre")}</span><strong>${esc(ah.pre || "—")}</strong></div>
              </div>
            </div>`
      );
    }
    if (mk.ou) {
      const ou = mk.ou;
      cards.push(
        ou.over != null
          ? `<div class="odds-card">
              <div class="odds-card-head">${t("match.odds_ou_short")} ${ou.line}</div>
              <div class="odds-card-row two">
                <div><span>${t("match.odds_over")}</span><strong>${fmtOdd(ou.over)}</strong></div>
                <div><span>${t("match.odds_under")}</span><strong>${fmtOdd(ou.under)}</strong></div>
              </div>
            </div>`
          : `<div class="odds-card">
              <div class="odds-card-head">${t("match.odds_total_goals")}</div>
              <div class="odds-card-row two">
                <div><span>${t("match.odds_live")}</span><strong>${esc(ou.line || "—")}</strong></div>
                <div><span>${t("match.odds_pre")}</span><strong>${esc(ou.pre || "—")}</strong></div>
              </div>
            </div>`
      );
    }
    if (mk.corner_line) {
      const cl = mk.corner_line;
      cards.push(`
        <div class="odds-card">
          <div class="odds-card-head">${t("match.odds_corner_line")}</div>
          <div class="odds-card-row two">
            <div><span>${t("match.tag_ft")}</span><strong>${esc(cl.line || "—")}</strong></div>
            <div><span>${t("match.odds_1h")}</span><strong>${esc(cl.half || "—")}</strong></div>
          </div>
        </div>`);
    }
    oddsGrid.innerHTML = cards.join("") || `<div class="empty-state compact-empty">${t("match.no_odds")}</div>`;
  }

  function renderStats(m) {
    const s = m.latest || {};
    const rows = [
      [t("match.stat_da"), s.dang_attacks_home || 0, s.dang_attacks_away || 0],
      [t("match.stat_corners"), s.corners_home || 0, s.corners_away || 0],
      [t("match.stat_yellow"), s.yellow_home || 0, s.yellow_away || 0],
      [t("match.stat_red"), s.red_home || 0, s.red_away || 0],
    ];
    if (!statCard) return;
    statCard.innerHTML = `
      <h3>${t("match.stats")}</h3>
      <div class="stat-rows">
        ${rows
          .map(([label, h, a]) => {
            const total = Number(h) + Number(a);
            const hp = total > 0 ? Math.round((Number(h) / total) * 100) : 0;
            const ap = total > 0 ? 100 - hp : 0;
            return `
            <div class="stat-row">
              <b>${h}</b>
              <div>
                <span>${label}</span>
                <div class="bar-track"><i style="width:${hp}%"></i><i style="width:${ap}%"></i></div>
              </div>
              <b>${a}</b>
            </div>`;
          })
          .join("")}
      </div>
    `;
  }

  function renderAnalysis(m) {
    if (!analysisCard) return;
    const a = m.analysis || {};
    const title = (a.title_key ? t(a.title_key) : "") || esc(a.title) || "-";
    analysisCard.className = `analysis-card ${a.level || "neutral"}`;
    analysisCard.innerHTML = `
      <h3>${t("match.analysis")}</h3>
      <div class="title">${title}</div>
      <ul>${(a.bullets || []).map((b) => `<li>${esc(b)}</li>`).join("")}</ul>
    `;
  }

  function eventTypeLabel(type) {
    const key = {
      corner: "match.ev.corner",
      goal: "match.ev.goal",
      "own goal": "match.ev.own_goal",
      yellow: "match.ev.yellow",
      "yellow card": "match.ev.yellow",
      red: "match.ev.red",
      "red card": "match.ev.red",
    }[String(type || "").toLowerCase()];
    return key ? t(key) : type || "";
  }

  function eventSideLabel(side) {
    const value = String(side || "").toLowerCase();
    if (value === "home") return t("common.home");
    if (value === "away") return t("common.away");
    return side || "";
  }

  function renderEvents(m) {
    if (!eventCard) return;
    const events = m.events || [];
    eventCard.innerHTML = `
      <h3>${t("match.events")}</h3>
      ${
        events.length
          ? `<ul class="event-list">${events
              .map((e) => {
                const detail = String(e.detail || "");
                const sameAsType = detail.toLowerCase() === String(e.event_type || "").toLowerCase();
                const extra = e.player_name || (sameAsType ? "" : detail);
                return `
              <li>
                <span><span class="min">${esc(e.minute)}'</span> ${esc(eventTypeLabel(e.event_type))} · ${esc(eventSideLabel(e.team_side))}</span>
                <span>${esc(extra)}</span>
              </li>`;
              })
              .join("")}</ul>`
          : `<div class="empty-state" style="padding:1rem 0">${t("match.no_events")}</div>`
      }
    `;
  }

  function renderAll(data) {
    matchStatus = String(data.status || "").toUpperCase();
    renderHero(data);
    renderToolbar(data);
    renderPeriods(data);
    renderOdds(data);
    renderStats(data);
    renderAnalysis(data);
    renderEvents(data);
    renderSignals(data);
    const zones = data.intel?.zones || [];
    ensureCharts(data.chart, data.events, data.triggers || [], zones);
    try {
      window.Que789MatchIntel?.render?.(data);
    } catch (e) {
      console.warn("match intel render failed", e);
    }
  }

  async function toggleWatch() {
    if (!lastData) return;
    const watched = !!lastData.watched;
    const res = await fetch("/api/watchlist", {
      method: watched ? "DELETE" : "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({
        match_id: lastData.id,
        api_fixture_id: lastData.api_fixture_id,
      }),
    });
    if (!res.ok) return;
    lastData.watched = !watched;
    renderToolbar(lastData);
  }

  async function shareMatch() {
    if (!lastData) return;
    const share = lastData.share || {};
    const url = `${window.location.origin}${share.path || `/match/${lastData.id}`}`;
    const text = `${share.text || share.title || "Que789"}\n${url}`;
    try {
      if (navigator.share) {
        await navigator.share({ title: share.title || "Que789", text, url });
        return;
      }
    } catch (e) {
      /* fall through */
    }
    try {
      await navigator.clipboard.writeText(text);
      window.PulsePitch?.notify?.(t("match.copied_link"), t("common.share"));
    } catch (e) {
      window.prompt(t("match.copy_link"), text);
    }
  }

  btnWatchMatch?.addEventListener("click", toggleWatch);
  btnShareMatch?.addEventListener("click", shareMatch);
  signalList?.addEventListener("click", (e) => {
    const btn = e.target.closest("[data-signal-minute]");
    if (!btn) return;
    focusMinute(Number(btn.dataset.signalMinute));
  });

  function liveSignature(data) {
    const latest = data.latest || {};
    const bullets = (data.analysis?.bullets || []).join("|");
    return [
      data.id,
      latest.minute,
      latest.home_goals,
      latest.away_goals,
      data.status,
      latest.dang_attacks_home,
      latest.dang_attacks_away,
      latest.corners_home,
      latest.corners_away,
      latest.shot_on_home,
      latest.shot_off_home,
      latest.shot_on_away,
      latest.shot_off_away,
      data.analysis?.signal,
      data.analysis?.title,
      bullets,
      (data.events || []).length,
      (data.triggers || []).length,
      data.odds ? JSON.stringify(data.odds) : "",
    ].join(":");
  }

  async function load() {
    if (loading) return;
    // Finished match: data never changes — skip polling entirely
    if (finished && lastData) return;
    loading = true;
    document.body.classList.add("refreshing");
    try {
      const res = await fetch(`/api/matches/${matchId}?sync=0`);
      if (!res.ok) throw new Error("not found");
      const data = await res.json();
      const same = lastData && liveSignature(lastData) === liveSignature(data);
      lastData = data;
      finished = !!data.is_history;
      window.PulsePitch?.updateSyncMeta(data.sync, data.mode);
      if (!same) renderAll(data);
    } catch (err) {
      if (!attackChart && hero) {
        hero.innerHTML = `<div class="empty-state">${t("match.fail")}</div>`;
      }
      console.error(err);
    } finally {
      loading = false;
      document.body.classList.remove("refreshing");
    }
  }

  document.getElementById("chartRangeTabs")?.addEventListener("click", (e) => {
    const btn = e.target.closest("[data-range]");
    if (!btn) return;
    chartRange = btn.dataset.range || "all";
    document.querySelectorAll("#chartRangeTabs .seg-btn").forEach((b) => {
      b.classList.toggle("active", b === btn);
    });
    if (lastChartPayload) {
      ensureCharts(lastChartPayload.chart, lastChartPayload.events, lastChartPayload.triggers, lastChartPayload.zones);
    }
    window.Que789ChartRange = chartRange;
    window.dispatchEvent(new CustomEvent("que789:chart-range"));
  });

  document.getElementById("chartModeTabs")?.addEventListener("click", (e) => {
    const btn = e.target.closest("[data-mode]");
    if (!btn) return;
    chartMode = btn.dataset.mode || "cumulative";
    document.querySelectorAll("#chartModeTabs .seg-btn").forEach((b) => {
      b.classList.toggle("active", b === btn);
    });
    if (lastChartPayload) {
      ensureCharts(lastChartPayload.chart, lastChartPayload.events, lastChartPayload.triggers, lastChartPayload.zones);
    }
  });

  window.addEventListener("matches:refresh", load);
  window.addEventListener("theme:change", () => {
    // redraw with new CSS vars from cached data — no refetch needed
    if (lastData) renderAll(lastData);
  });
  load();
})();
