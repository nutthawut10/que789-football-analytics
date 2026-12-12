(() => {
  function esc(s) {
    return String(s ?? "")
      .replace(/&/g, "&amp;")
      .replace(/</g, "&lt;")
      .replace(/>/g, "&gt;")
      .replace(/"/g, "&quot;");
  }

  const ftResults = document.getElementById("ftResults");
  const ftLedger = document.getElementById("ftLedger");
  const ftCondition = document.getElementById("ftCondition");
  const ftStatus = document.getElementById("ftStatus");
  const ftGenerated = document.getElementById("ftGenerated");

  const kpiWinRate = document.getElementById("kpiWinRate");
  const kpiWinHint = document.getElementById("kpiWinHint");
  const kpiSignals = document.getElementById("kpiSignals");
  const kpiSignalsHint = document.getElementById("kpiSignalsHint");
  const kpiSamples = document.getElementById("kpiSamples");
  const kpiSamplesHint = document.getElementById("kpiSamplesHint");
  const kpiUnread = document.getElementById("kpiUnread");

  let lastReport = null;
  const charts = [];
  /** @type {Record<number, string>} */
  const periodByIdx = {};
  let chartObserver = null;
  let resultSort = "wr";
  let resultFilter = "all";
  let allLedger = [];
  let ledgerOutcome = "all";
  let ledgerQuery = "";
  let ledgerLimit = 24;

  function destroyCharts() {
    if (chartObserver) {
      try { chartObserver.disconnect(); } catch (e) {}
      chartObserver = null;
    }
    while (charts.length) {
      try { charts.pop().destroy(); } catch (e) {}
    }
  }

  function cssVar(name) {
    return getComputedStyle(document.documentElement).getPropertyValue(name).trim();
  }

  function setStatus(text, tone = "") {
    if (!ftStatus) return;
    ftStatus.textContent = text;
    ftStatus.className = `status-chip ${tone}`.trim();
  }

  function tx(key, fallback, vars) {
    const v = typeof t === "function" ? t(key, vars) : "";
    if (v && v !== key) return v;
    if (!vars) return fallback;
    return String(fallback).replace(/\{(\w+)\}/g, (_, k) =>
      vars[k] != null ? String(vars[k]) : `{${k}}`
    );
  }

  function resultTone(r) {
    if (r === "win") return "win";
    if (r === "lose") return "lose";
    return "draw";
  }

  function rateClass(rate) {
    if (rate == null) return "";
    if (rate >= 60) return "hot";
    if (rate >= 50) return "warm";
    return "cold";
  }

  function conditionCard(row, idx) {
    const rate = row.win_rate;
    const decided = (row.wins || 0) + (row.losses || 0);
    const bar = rate == null ? 0 : Math.max(4, Math.min(100, rate));
    const r = row.rules || {};
    const hasSignals = (row.signals || 0) > 0;
    return `
      <article class="ft-card ${rateClass(rate)}">
        <div class="ft-card-top">
          <div>
            <h3>${esc(row.name)}</h3>
            <p class="muted">${t("lab.card_meta", {
              hits: row.matches_hit,
              sample: row.sample_matches,
              w: r.window || 8,
              start: r.min_minute ?? 15,
              end: r.max_minute ?? 85,
              period: {
                full: t("cond.period_full"),
                "1h": t("cond.period_1h"),
                "2h": t("cond.period_2h"),
              }[r.period] || t("cond.period_full"),
              mode: r.signal_mode === "once" ? t("lab.mode_once") : t("lab.mode_multi"),
              score: {
                any: t("cond.chip_any"),
                drawing: t("cond.chip_draw"),
                home_leading: t("cond.chip_home_lead"),
                away_leading: t("cond.chip_away_lead"),
                trailing_side: t("cond.chip_trail"),
                leading_side: t("cond.chip_lead"),
              }[r.score] || t("cond.chip_any"),
            })}</p>
          </div>
          <div class="ft-rate">
            <strong>${rate == null ? "—" : rate + "%"}</strong>
            <span>${t("lab.win_rate")}</span>
          </div>
        </div>
        <div class="ft-bar"><i style="width:${bar}%"></i></div>
        <div class="ft-stats">
          <span><b>${row.signals}</b> ${t("lab.signals").toLowerCase()}</span>
          <span class="win"><b>${row.wins}</b> ${t("lab.out_win")}</span>
          <span class="draw"><b>${row.draws}</b> ${t("lab.out_draw")}</span>
          <span class="lose"><b>${row.losses}</b> ${t("lab.out_lose")}</span>
          <span><b>${row.no_lose_rate ?? "—"}%</b> ${t("lab.stat_nolose")}</span>
          <span><b>${row.score_after_rate ?? "—"}%</b> ${t("lab.stat_gd")}</span>
          <span><b>${decided}</b> ${t("lab.stat_decided")}</span>
        </div>
        ${hasSignals ? insightPills(row) : ""}
        ${hasSignals ? `
        <div class="ft-charts">
          <div class="ft-chart ft-chart-main">
            <div class="ft-chart-toolbar">
              <span class="ft-chart-title" id="ftPeriodTitle${idx}">${t("lab.cum_wr")}</span>
              <div class="ft-period-chips" data-idx="${idx}">
                ${["signal", "day", "month", "year"].map((p) => {
                  const active = (periodByIdx[idx] || "signal") === p;
                  const label = {
                    signal: t("lab.chip.signal"),
                    day: t("lab.chip.day"),
                    month: t("lab.chip.month"),
                    year: t("lab.chip.year"),
                  }[p];
                  return `<button type="button" class="chip${active ? " active" : ""}" data-period="${p}">${label}</button>`;
                }).join("")}
              </div>
            </div>
            <div class="ft-chart-canvas"><canvas id="ftLine${idx}"></canvas></div>
          </div>
          <div class="ft-chart">
            <span class="ft-chart-title">${t("lab.bins_title")}</span>
            <div class="ft-chart-canvas"><canvas id="ftBins${idx}"></canvas></div>
          </div>
          <div class="ft-chart">
            <span class="ft-chart-title">${tx("lab.side_title", "Home vs Away")}</span>
            <div class="ft-chart-canvas"><canvas id="ftSide${idx}"></canvas></div>
          </div>
        </div>` : ""}
      </article>
    `;
  }

  function insightPills(row) {
    const ins = row.chart?.insights || {};
    const pills = [];
    if (ins.last20_wr != null) {
      pills.push({
        cls: rateClass(ins.last20_wr),
        text: `${t("lab.insight.last20", { n: ins.rolling_n || 20 })} ${ins.last20_wr}%`,
      });
    }
    const streak = ins.streak || {};
    if (streak.length >= 2 && streak.result) {
      const key =
        streak.result === "win"
          ? "lab.insight.streak_w"
          : streak.result === "lose"
            ? "lab.insight.streak_l"
            : "lab.insight.streak_d";
      pills.push({
        cls: streak.result === "win" ? "hot" : streak.result === "lose" ? "cold" : "warm",
        text: t(key, { n: streak.length }),
      });
    }
    if (ins.best_bin?.label && ins.best_bin.win_rate != null) {
      pills.push({
        cls: rateClass(ins.best_bin.win_rate),
        text: `${t("lab.insight.best_bin", { label: ins.best_bin.label })} ${ins.best_bin.win_rate}%`,
      });
    }
    const side = ins.by_side;
    if (side?.labels?.length) {
      let bestI = -1;
      side.labels.forEach((lab, i) => {
        if ((side.signals[i] || 0) < 3 || side.win_rate[i] == null) return;
        if (bestI < 0 || side.win_rate[i] > side.win_rate[bestI]) bestI = i;
      });
      if (bestI >= 0) {
        const lab = String(side.labels[bestI]);
        const sideName = lab === "home" ? t("common.home") : lab === "away" ? t("common.away") : lab;
        pills.push({
          cls: rateClass(side.win_rate[bestI]),
          text: `${t("lab.insight.side", { side: sideName })} ${side.win_rate[bestI]}%`,
        });
      }
    }
    const score = ins.by_score;
    if (score?.labels?.length) {
      let bestI = -1;
      score.labels.forEach((lab, i) => {
        if ((score.signals[i] || 0) < 3 || score.win_rate[i] == null) return;
        if (bestI < 0 || score.win_rate[i] > score.win_rate[bestI]) bestI = i;
      });
      if (bestI >= 0) {
        const st = score.labels[bestI];
        const state = t(`lab.score.${st}`) === `lab.score.${st}` ? st : t(`lab.score.${st}`);
        pills.push({
          cls: rateClass(score.win_rate[bestI]),
          text: `${t("lab.insight.score", { state })} ${score.win_rate[bestI]}%`,
        });
      }
    }
    if (ins.peak_wr != null) {
      pills.push({ cls: "", text: t("lab.insight.peak", { n: ins.peak_wr }) });
    }
    if (ins.avg_minute_win != null && ins.avg_minute_lose != null) {
      pills.push({
        cls: "",
        text: t("lab.insight.avg_min", { w: ins.avg_minute_win, l: ins.avg_minute_lose }),
      });
    }
    if (!pills.length) return "";
    return `<div class="ft-insights">${pills
      .map((p) => `<span class="ft-insight ${p.cls}">${esc(p.text)}</span>`)
      .join("")}</div>`;
  }

  function periodTitle(period) {
    if (period === "day") return t("lab.wr_day");
    if (period === "month") return t("lab.wr_month");
    if (period === "year") return t("lab.wr_year");
    return t("lab.wr_signal");
  }

  function formatPeriodLabel(raw, period) {
    const s = String(raw || "");
    if (!s || s === "ไม่ระบุ" || s === "Unspecified") return s ? t("lab.unspecified") : "—";
    if (period === "year") return s;
    if (period === "month" && /^\d{4}-\d{2}$/.test(s)) {
      const [y, m] = s.split("-");
      const loc = (window.Que789I18n?.lang || "en") === "th" ? "th-TH" : "en-US";
      const d = new Date(Number(y), Number(m) - 1, 1);
      return d.toLocaleDateString(loc, { month: "short", year: "2-digit" });
    }
    if (period === "day" && /^\d{4}-\d{2}-\d{2}$/.test(s)) {
      const [y, m, d] = s.split("-");
      return `${Number(d)}/${Number(m)}`;
    }
    return s;
  }

  function chartTheme() {
    return {
      ok: cssVar("--ok") || "#3dcf7a",
      warn: cssVar("--warn") || "#d4a017",
      danger: cssVar("--danger") || "#ff6b7a",
      accent: cssVar("--accent") || "#1ec8a5",
      muted: cssVar("--muted") || "#8aa3b5",
      gridColor: cssVar("--chart-grid") || "rgba(140,190,210,0.12)",
    };
  }

  function baseChartOpts(theme) {
    return {
      responsive: true,
      maintainAspectRatio: false,
      animation: false,
      layout: { padding: { top: 4, right: 8, bottom: 8, left: 4 } },
      plugins: {
        legend: {
          display: true,
          position: "top",
          align: "end",
          labels: {
            color: theme.muted,
            boxWidth: 10,
            boxHeight: 10,
            padding: 10,
            font: { family: "Prompt", size: 11 },
          },
        },
      },
    };
  }

  function gapNum(v) {
    // Chart.js skips null. NaN and Number(null)===0 both draw at 0%.
    if (v == null || v === "") return null;
    const n = Number(v);
    return Number.isFinite(n) ? n : null;
  }

  function buildSignalChart(lineEl, chart, theme) {
    const baseOpts = baseChartOpts(theme);
    const n = (chart.labels || []).length;
    const dense = n > 36;
    const veryDense = n > 80;
    const pointR = veryDense ? 0 : dense ? 1.5 : 3.5;
    const ins = chart.insights || {};
    const rollN = ins.rolling_n || 20;
    const wr = (chart.cum_win_rate || []).map(gapNum);
    const noLose = (chart.cum_no_lose || []).map(gapNum);
    const rolling = (ins.rolling_win_rate || []).map(gapNum);
    return new Chart(lineEl, {
      type: "line",
      data: {
        labels: chart.labels,
        datasets: [
          {
            label: tx("lab.ds.wr", "Win rate"),
            data: wr,
            borderColor: theme.accent,
            backgroundColor: "transparent",
            borderWidth: 2.5,
            pointRadius: pointR,
            pointHoverRadius: 5,
            pointHitRadius: 10,
            tension: 0,
            spanGaps: true,
            yAxisID: "y",
            order: 1,
          },
          {
            label: tx("lab.ds.roll", "Last {n} decided", { n: rollN }),
            data: rolling,
            borderColor: theme.ok,
            backgroundColor: "transparent",
            borderWidth: 1.5,
            borderDash: [4, 3],
            pointRadius: 0,
            pointHoverRadius: 4,
            tension: 0,
            spanGaps: true,
            yAxisID: "y",
            order: 2,
          },
          {
            label: tx("lab.ds.nolose", "No-lose"),
            data: noLose,
            borderColor: theme.muted,
            borderDash: [6, 4],
            borderWidth: 1.25,
            pointRadius: 0,
            tension: 0,
            spanGaps: true,
            yAxisID: "y",
            order: 3,
          },
        ],
      },
      options: {
        ...baseOpts,
        interaction: { mode: "index", intersect: false },
        scales: {
          y: {
            min: 0,
            max: 100,
            grace: 0,
            ticks: {
              color: theme.muted,
              font: { family: "Prompt", size: 10 },
              stepSize: 25,
              callback: (v) => v + "%",
            },
            grid: {
              color: (ctx) =>
                ctx.tick?.value === 50
                  ? theme.accent
                  : theme.gridColor,
              lineWidth: (ctx) => (ctx.tick?.value === 50 ? 1.25 : 1),
            },
          },
          x: {
            ticks: {
              color: theme.muted,
              font: { family: "Prompt", size: 10 },
              maxRotation: 0,
              autoSkip: true,
              maxTicksLimit: veryDense ? 6 : dense ? 8 : 12,
              padding: 6,
            },
            grid: { display: false },
          },
        },
        plugins: {
          ...baseOpts.plugins,
          decimation: { enabled: false },
          tooltip: {
            filter: (item) => Number.isFinite(item.parsed?.y),
            callbacks: {
              afterLabel: (ctx) => {
                if (ctx.datasetIndex === 1) return tx("lab.tip.roll", "Rolling last {n}", { n: rollN });
                if (ctx.datasetIndex !== 0) return "";
                const m = chart.minutes[ctx.dataIndex];
                const res = chart.results[ctx.dataIndex];
                const d = (chart.dates || [])[ctx.dataIndex];
                return (
                  t("lab.signal_tip", { m, res: String(res || "").toUpperCase() }) +
                  (d ? ` · ${d}` : "")
                );
              },
            },
          },
        },
      },
    });
  }

  function colorMix(hex, a) {
    return hex || `rgba(138,163,181,${a})`;
  }

  function buildPeriodChart(lineEl, periodData, period, theme) {
    const baseOpts = baseChartOpts(theme);
    const labels = (periodData.labels || []).map((l) => formatPeriodLabel(l, period));
    const n = labels.length;
    const rotate = period === "day" && n > 10 ? 45 : 0;
    return new Chart(lineEl, {
      type: "bar",
      data: {
        labels,
        datasets: [
          {
            type: "bar",
            label: tx("lab.ds.win", "Win"),
            data: periodData.wins,
            backgroundColor: theme.ok,
            stack: "r",
            yAxisID: "y",
            order: 2,
            maxBarThickness: n > 24 ? 10 : 22,
          },
          {
            type: "bar",
            label: tx("lab.ds.draw", "Draw"),
            data: periodData.draws,
            backgroundColor: theme.warn,
            stack: "r",
            yAxisID: "y",
            order: 2,
            maxBarThickness: n > 24 ? 10 : 22,
          },
          {
            type: "bar",
            label: tx("lab.ds.lose", "Lose"),
            data: periodData.losses,
            backgroundColor: theme.danger,
            stack: "r",
            yAxisID: "y",
            order: 2,
            maxBarThickness: n > 24 ? 10 : 22,
          },
          {
            type: "line",
            label: tx("lab.ds.wr", "Win rate"),
            data: periodData.win_rate,
            borderColor: theme.accent,
            backgroundColor: theme.accent,
            pointRadius: n > 18 ? 0 : 3,
            pointHoverRadius: 5,
            tension: 0.2,
            spanGaps: true,
            yAxisID: "y1",
            order: 1,
          },
        ],
      },
      options: {
        ...baseOpts,
        interaction: { mode: "index", intersect: false },
        layout: { padding: { top: 4, right: 8, bottom: rotate ? 18 : 10, left: 2 } },
        scales: {
          y: {
            beginAtZero: true,
            stacked: true,
            position: "left",
            ticks: {
              color: theme.muted,
              precision: 0,
              font: { family: "Prompt", size: 10 },
            },
            grid: { color: theme.gridColor },
            title: {
              display: true,
              text: t("lab.chart_n_signals"),
              color: theme.muted,
              font: { family: "Prompt", size: 10 },
            },
          },
          y1: {
            min: 0,
            max: 100,
            position: "right",
            grid: { drawOnChartArea: false },
            ticks: {
              color: theme.accent,
              font: { family: "Prompt", size: 10 },
              callback: (v) => v + "%",
            },
          },
          x: {
            stacked: true,
            grid: { display: false },
            ticks: {
              color: theme.muted,
              font: { family: "Prompt", size: 10 },
              maxRotation: rotate,
              minRotation: rotate,
              autoSkip: true,
              maxTicksLimit: n > 20 ? 10 : 16,
              padding: 6,
            },
          },
        },
        plugins: {
          ...baseOpts.plugins,
          tooltip: {
            callbacks: {
              afterBody: (items) => {
                const i = items?.[0]?.dataIndex ?? 0;
                const count = periodData.signals?.[i] ?? 0;
                const wr = periodData.win_rate?.[i];
                const nl = periodData.no_lose_rate?.[i];
                return [
                  t("lab.tooltip_signals", { n: count }),
                  wr == null ? `${tx("lab.ds.wr", "Win rate")} —` : `${tx("lab.ds.wr", "Win rate")} ${wr}%`,
                  nl == null ? `${tx("lab.ds.nolose", "No-lose")} —` : `${tx("lab.ds.nolose", "No-lose")} ${nl}%`,
                ];
              },
            },
          },
        },
      },
    });
  }

  function buildSplitChart(canvas, split, theme, labelFn) {
    if (!canvas || !split?.labels?.length) return null;
    const baseOpts = baseChartOpts(theme);
    const labels = split.labels.map((l) => {
      const raw = labelFn ? labelFn(l) : String(l);
      return raw.length > 18 ? `${raw.slice(0, 16)}…` : raw;
    });
    const horizontal = labels.length > 3;
    try {
      return new Chart(canvas, {
      type: "bar",
      data: {
        labels,
        datasets: [
          { label: tx("lab.ds.win", "Win"), data: split.wins, backgroundColor: theme.ok, stack: "r" },
          { label: tx("lab.ds.draw", "Draw"), data: split.draws, backgroundColor: theme.warn, stack: "r" },
          { label: tx("lab.ds.lose", "Lose"), data: split.losses, backgroundColor: theme.danger, stack: "r" },
        ],
      },
      options: {
        ...baseOpts,
        indexAxis: horizontal ? "y" : "x",
        interaction: { mode: "index", intersect: false },
        scales: {
          x: {
            stacked: true,
            beginAtZero: true,
            ticks: {
              color: theme.muted,
              precision: 0,
              font: { family: "Prompt", size: 10 },
              autoSkip: !horizontal,
            },
            grid: { color: theme.gridColor, display: horizontal },
          },
          y: {
            stacked: true,
            beginAtZero: true,
            ticks: {
              color: theme.muted,
              font: { family: "Prompt", size: 10 },
              autoSkip: false,
            },
            grid: { color: theme.gridColor, display: !horizontal },
          },
        },
        plugins: {
          ...baseOpts.plugins,
          tooltip: {
            callbacks: {
              afterBody: (items) => {
                const i = items?.[0]?.dataIndex ?? 0;
                const wr = split.win_rate?.[i];
                const count = split.signals?.[i] ?? 0;
                return [
                  t("lab.tooltip_signals", { n: count }),
                  wr == null ? `${tx("lab.ds.wr", "Win rate")} —` : `${tx("lab.ds.wr", "Win rate")} ${wr}%`,
                ];
              },
            },
          },
        },
      },
    });
    } catch (err) {
      console.error(err);
      return null;
    }
  }

  function renderMainChart(idx, row) {
    const chart = row?.chart;
    const lineEl = document.getElementById(`ftLine${idx}`);
    if (!lineEl || !chart) return;
    const theme = chartTheme();
    const period = periodByIdx[idx] || "signal";
    const titleEl = document.getElementById(`ftPeriodTitle${idx}`);
    if (titleEl) titleEl.textContent = periodTitle(period);

    // Destroy previous chart bound to this canvas
    const existing = Chart.getChart?.(lineEl);
    if (existing) {
      try { existing.destroy(); } catch (e) {}
      const pos = charts.indexOf(existing);
      if (pos >= 0) charts.splice(pos, 1);
    }

    let instance;
    if (period === "signal") {
      instance = buildSignalChart(lineEl, chart, theme);
    } else {
      const periodData = chart.periods?.[period];
      if (!periodData || !(periodData.labels || []).length) {
        instance = buildSignalChart(lineEl, chart, theme);
      } else {
        instance = buildPeriodChart(lineEl, periodData, period, theme);
      }
    }
    charts.push(instance);
  }

  function renderConditionCharts(rows) {
    if (typeof Chart === "undefined") return;
    destroyCharts();
    const theme = chartTheme();
    const baseOpts = baseChartOpts(theme);

    const drawOne = (row, idx) => {
      const chart = row.chart;
      if (!chart || !(row.signals > 0)) return;
      if (!periodByIdx[idx]) periodByIdx[idx] = "signal";
      renderMainChart(idx, row);

      const binsEl = document.getElementById(`ftBins${idx}`);
      if (binsEl && chart.minute_bins) {
        const b = chart.minute_bins;
        const shortLabels = (b.labels || []).map((l) =>
          String(l).replace("76-90'+", "76-90+")
        );
        charts.push(new Chart(binsEl, {
          type: "bar",
          data: {
            labels: shortLabels,
            datasets: [
              { label: tx("lab.ds.win", "Win"), data: b.wins, backgroundColor: theme.ok, stack: "r" },
              { label: tx("lab.ds.draw", "Draw"), data: b.draws, backgroundColor: theme.warn, stack: "r" },
              { label: tx("lab.ds.lose", "Lose"), data: b.losses, backgroundColor: theme.danger, stack: "r" },
            ],
          },
          options: {
            ...baseOpts,
            interaction: { mode: "index", intersect: false },
            layout: { padding: { top: 4, right: 6, bottom: 10, left: 2 } },
            scales: {
              y: {
                beginAtZero: true,
                ticks: {
                  color: theme.muted,
                  precision: 0,
                  font: { family: "Prompt", size: 10 },
                },
                grid: { color: theme.gridColor },
                stacked: true,
              },
              x: {
                stacked: true,
                grid: { display: false },
                ticks: {
                  color: theme.muted,
                  font: { family: "Prompt", size: 10 },
                  maxRotation: 0,
                  minRotation: 0,
                  autoSkip: false,
                  padding: 8,
                },
              },
            },
            plugins: {
              ...baseOpts.plugins,
              tooltip: {
                callbacks: {
                  afterBody: (items) => {
                    const i = items?.[0]?.dataIndex ?? 0;
                    const w = Number(b.wins[i] || 0);
                    const d = Number(b.draws[i] || 0);
                    const l = Number(b.losses[i] || 0);
                    const decided = w + l;
                    const wr = decided ? Math.round((w / decided) * 1000) / 10 : null;
                    return wr == null ? `${tx("lab.ds.wr", "Win rate")} —` : `${tx("lab.ds.wr", "Win rate")} ${wr}%`;
                  },
                },
              },
            },
          },
        }));
      }

      const sideEl = document.getElementById(`ftSide${idx}`);
      const wrap = sideEl?.closest(".ft-chart");
      const ins = chart.insights || {};
      const useLeague = (ins.by_league?.labels || []).length > 2;
      const split = useLeague ? ins.by_league : ins.by_side;
      const sideTitle = wrap?.querySelector(".ft-chart-title");
      if (sideTitle) {
        sideTitle.textContent = useLeague
          ? tx("lab.leagues", "Top leagues")
          : tx("lab.side_title", "Home vs Away");
      }
      const sideChart = buildSplitChart(
        sideEl,
        split,
        theme,
        (lab) => {
          if (lab === "home") return t("common.home");
          if (lab === "away") return t("common.away");
          return String(lab);
        }
      );
      if (sideChart) {
        charts.push(sideChart);
        wrap?.removeAttribute("hidden");
      } else if (wrap) {
        wrap.hidden = true;
      }
    };

    const rendered = new Set();
    if ("IntersectionObserver" in window) {
      chartObserver = new IntersectionObserver(
        (entries) => {
          entries.forEach((entry) => {
            if (!entry.isIntersecting) return;
            const el = entry.target;
            const idx = Number(el.dataset.ftIdx);
            if (Number.isNaN(idx) || rendered.has(idx)) return;
            rendered.add(idx);
            chartObserver?.unobserve(el);
            const row = rows[idx];
            if (row) drawOne(row, idx);
          });
        },
        { rootMargin: "220px 0px" }
      );
      ftResults.querySelectorAll(".ft-card[data-ft-idx]").forEach((card) => {
        chartObserver.observe(card);
      });
    } else {
      rows.forEach((row, idx) => drawOne(row, idx));
    }
  }

  function signalRow(sig, conditionName) {
    return `
      <a class="signal-row ${resultTone(sig.result)}" href="/match/${esc(sig.match_id)}">
        <div class="signal-main">
          <strong>${esc(sig.home_name)} vs ${esc(sig.away_name)}</strong>
          <div class="muted">${esc(sig.league || "League")} · ${esc(conditionName)} · ${esc(sig.side.toUpperCase())} @${esc(sig.minute)}'</div>
        </div>
        <div class="signal-meta">
          <span>${esc(sig.score_at)} → ${esc(sig.final)}</span>
          <em>${esc(sig.result.toUpperCase())}</em>
        </div>
      </a>
    `;
  }

  function filteredResultRows(rows) {
    let list = (rows || []).slice();
    if (resultFilter === "active") {
      list = list.filter((r) => (r.signals || 0) > 0);
    } else if (resultFilter === "hot") {
      list = list.filter((r) => r.win_rate != null && r.win_rate >= 60 && (r.signals || 0) > 0);
    }
    if (resultSort === "wr") {
      list.sort((a, b) => (b.win_rate ?? -1) - (a.win_rate ?? -1) || (b.signals || 0) - (a.signals || 0));
    } else if (resultSort === "signals") {
      list.sort((a, b) => (b.signals || 0) - (a.signals || 0) || (b.win_rate ?? -1) - (a.win_rate ?? -1));
    } else if (resultSort === "name") {
      list.sort((a, b) => String(a.name || "").localeCompare(String(b.name || "")));
    }
    return list;
  }

  function renderResultCards(rows) {
    const viewRows = filteredResultRows(rows);
    ftResults.innerHTML = viewRows.length
      ? viewRows.map((row, idx) => conditionCard(row, idx).replace('<article class="ft-card', `<article data-ft-idx="${idx}" class="ft-card`)).join("")
      : `<div class="empty-state">${t("lab.no_results")}</div>`;
    renderConditionCharts(viewRows);
  }

  function renderLedgerView() {
    if (!ftLedger) return;
    const pager = document.getElementById("ledgerPager");
    const pagerMeta = document.getElementById("ledgerPagerMeta");
    const btnMore = document.getElementById("btnLedgerMore");

    const counts = { all: allLedger.length, win: 0, draw: 0, lose: 0 };
    allLedger.forEach((s) => {
      const r = String(s.result || "").toLowerCase();
      if (r === "win") counts.win++;
      else if (r === "draw") counts.draw++;
      else if (r === "lose") counts.lose++;
    });
    const setCnt = (id, v) => { const el = document.getElementById(id); if (el) el.textContent = String(v); };
    setCnt("cntAll", counts.all);
    setCnt("cntWin", counts.win);
    setCnt("cntDraw", counts.draw);
    setCnt("cntLose", counts.lose);

    const q = ledgerQuery.trim().toLowerCase();
    const filtered = allLedger.filter((s) => {
      if (ledgerOutcome !== "all" && String(s.result || "").toLowerCase() !== ledgerOutcome) return false;
      if (q) {
        const hay = `${s.home_name || ""} ${s.away_name || ""} ${s.league || ""} ${s.conditionName || ""}`.toLowerCase();
        if (!hay.includes(q)) return false;
      }
      return true;
    });

    const visible = filtered.slice(0, ledgerLimit);
    ftLedger.innerHTML = visible.length
      ? visible.map((s) => signalRow(s, s.conditionName)).join("")
      : `<div class="empty-state">${t("lab.no_signals")}</div>`;

    if (pager) {
      if (filtered.length > visible.length) {
        pager.hidden = false;
        if (pagerMeta) pagerMeta.textContent = `${visible.length} / ${filtered.length}`;
        if (btnMore) btnMore.textContent = t("lab.show_more_n", { n: Math.min(24, filtered.length - visible.length) });
      } else {
        pager.hidden = true;
      }
    }
  }

  function renderReport(data) {
    lastReport = data;
    const rows = data.results || [];
    if ((data.tested_matches || 0) === 0) {
      destroyCharts();
      ftResults.innerHTML = `<div class="empty-state">${t("lab.empty_samples")}</div>`;
      allLedger = [];
      renderLedgerView();
      kpiWinRate.textContent = "—";
      kpiWinHint.textContent = t("lab.no_decided");
      kpiSignals.textContent = "0";
      kpiSamples.textContent = "0";
      ftGenerated.textContent = data.generated_at || "—";
      return;
    }
    renderResultCards(rows);

    const ledger = [];
    rows.forEach((r) => {
      (r.recent || []).forEach((sig) => ledger.push({ ...sig, conditionName: r.name }));
    });
    ledger.sort((a, b) => {
      const da = String(a.match_date || "");
      const db = String(b.match_date || "");
      if (da !== db) return db.localeCompare(da);
      const mid = (b.match_id || 0) - (a.match_id || 0);
      if (mid) return mid;
      return (b.minute || 0) - (a.minute || 0);
    });
    allLedger = ledger;
    ledgerLimit = 24;
    renderLedgerView();

    const ranked = rows
      .filter((r) => r.win_rate != null && (r.signals || 0) >= 3)
      .sort((a, b) => b.win_rate - a.win_rate || (b.signals || 0) - (a.signals || 0));
    const best = ranked[0] || rows.filter((r) => r.win_rate != null).sort((a, b) => b.win_rate - a.win_rate)[0];
    const totalSignals = rows.reduce((n, r) => n + (r.signals || 0), 0);
    kpiWinRate.textContent = best ? `${best.win_rate}%` : "—";
    kpiWinHint.textContent = best ? best.name : t("lab.no_decided");
    kpiSignals.textContent = String(totalSignals);
    kpiSignalsHint.textContent = t("lab.hits_meta", {
      n: rows.reduce((n, r) => n + (r.matches_hit || 0), 0),
    });
    kpiSamples.textContent = String(data.tested_matches ?? "—");
    kpiSamplesHint.textContent = data.data_mode === "real"
      ? `score-aligned · ${data.generated_at || ""}`
      : (data.generated_at || "FT + snapshots");
    ftGenerated.textContent = data.generated_at || "—";
  }

  async function loadConditions() {
    try {
      const res = await fetch("/api/conditions");
      if (!res.ok) throw new Error("HTTP " + res.status);
      const data = await res.json();
      const rows = data.conditions || [];
      const current = ftCondition.value;
      ftCondition.innerHTML =
        `<option value="">${t("lab.every_condition")}</option>` +
        rows.map((c) => `<option value="${esc(c.id)}">${esc(c.display_name || c.name)}</option>`).join("");
      if (current) ftCondition.value = current;
    } catch (err) {
      console.error(err);
      setStatus(t("lab.fail"), "bad");
    }
  }

  async function runForwardTest() {
    setStatus(t("lab.running"), "busy");
    const btn = document.getElementById("btnForwardTest");
    if (btn) btn.disabled = true;
    try {
      const limitVal = document.getElementById("ftLimit")?.value;
      const payload = {
        condition_id: ftCondition.value ? Number(ftCondition.value) : null,
        limit_matches: limitVal != null && limitVal !== "" ? Number(limitVal) : 80,
      };
      const res = await fetch("/api/forward-test", {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify(payload),
      });
      const data = await res.json();
      if (!data.ok) throw new Error(data.error || "forward test failed");
      renderReport(data);
      setStatus(t("lab.done", { n: data.tested_matches }), "ok");
    } catch (err) {
      console.error(err);
      setStatus(err.message || t("lab.fail"), "bad");
    } finally {
      if (btn) btn.disabled = false;
    }
  }

  document.getElementById("btnForwardTest")?.addEventListener("click", runForwardTest);
  ftCondition?.addEventListener("change", runForwardTest);
  document.getElementById("ftLimit")?.addEventListener("change", runForwardTest);

  document.getElementById("ftSort")?.addEventListener("change", (e) => {
    resultSort = e.target.value || "wr";
    if (lastReport) renderResultCards(lastReport.results || []);
  });

  document.getElementById("ftResultFilter")?.addEventListener("click", (e) => {
    const btn = e.target.closest("[data-rf]");
    if (!btn) return;
    resultFilter = btn.dataset.rf || "all";
    document.querySelectorAll("#ftResultFilter .seg-btn").forEach((b) => b.classList.toggle("active", b === btn));
    if (lastReport) renderResultCards(lastReport.results || []);
  });

  document.getElementById("ledgerSearch")?.addEventListener("input", (e) => {
    ledgerQuery = e.target.value || "";
    ledgerLimit = 24;
    renderLedgerView();
  });

  document.getElementById("ledgerOutcomeTabs")?.addEventListener("click", (e) => {
    const btn = e.target.closest("[data-out]");
    if (!btn) return;
    ledgerOutcome = btn.dataset.out || "all";
    ledgerLimit = 24;
    document.querySelectorAll("#ledgerOutcomeTabs .seg-btn").forEach((b) => b.classList.toggle("active", b === btn));
    renderLedgerView();
  });

  document.getElementById("btnLedgerMore")?.addEventListener("click", () => {
    ledgerLimit += 24;
    renderLedgerView();
  });

  ftResults?.addEventListener("click", (e) => {
    const btn = e.target.closest(".ft-period-chips .chip");
    if (!btn) return;
    const wrap = btn.closest(".ft-period-chips");
    const idx = Number(wrap?.dataset?.idx);
    const period = btn.dataset.period || "signal";
    if (Number.isNaN(idx) || !lastReport) return;
    periodByIdx[idx] = period;
    wrap.querySelectorAll(".chip").forEach((c) => c.classList.remove("active"));
    btn.classList.add("active");
    const row = filteredResultRows(lastReport.results || [])[idx];
    if (row) renderMainChart(idx, row);
  });

  window.addEventListener("alerts:updated", (e) => {
    if (kpiUnread) kpiUnread.textContent = String(e.detail?.unread ?? 0);
  });

  async function boot() {
    try {
      await loadConditions();
    } catch (e) {
      console.error(e);
    }
    await runForwardTest();
    window.PulsePitch?.refreshAlertBadge?.();
  }

  window.addEventListener("theme:change", () => {
    if (lastReport) renderConditionCharts(lastReport.results || []);
  });
  boot();
})();
