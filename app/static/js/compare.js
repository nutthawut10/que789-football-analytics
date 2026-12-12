(() => {
  const inputA = document.getElementById("compareA");
  const inputB = document.getElementById("compareB");
  const headA = document.getElementById("headA");
  const headB = document.getElementById("headB");
  const metaA = document.getElementById("metaA");
  const metaB = document.getElementById("metaB");
  let chartA;
  let chartB;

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

  function buildChart(canvas, data, existing) {
    const colors = {
      home: cssVar("--home", "#3dcf7a"),
      away: cssVar("--away", "#3ec3ff"),
      diff: cssVar("--diff", "#d4a017"),
      grid: cssVar("--chart-grid", "rgba(140,190,210,0.12)"),
      tick: cssVar("--muted", "#8aa3b5"),
    };
    const labels = data.chart?.labels || [];
    const dang = data.chart?.dangerous || { home: [], away: [], diff: [] };
    const maxAbs = Math.max(
      8,
      ...dang.home.map((v) => Math.abs(Number(v) || 0)),
      ...dang.away.map((v) => Math.abs(Number(v) || 0)),
      ...dang.diff.map((v) => Math.abs(Number(v) || 0))
    );
    const payload = {
      type: "line",
      data: {
        labels,
        datasets: [
          {
            label: t("common.home"),
            data: dang.home,
            borderColor: colors.home,
            tension: 0.25,
            pointRadius: 0,
            borderWidth: 2,
            fill: false,
          },
          {
            label: t("common.away"),
            data: dang.away,
            borderColor: colors.away,
            tension: 0.25,
            pointRadius: 0,
            borderWidth: 2,
            fill: false,
          },
          {
            label: "Diff",
            data: dang.diff,
            borderColor: colors.diff,
            borderDash: [5, 4],
            tension: 0.2,
            pointRadius: 0,
            borderWidth: 1.5,
            fill: false,
          },
        ],
      },
      options: {
        responsive: true,
        maintainAspectRatio: false,
        animation: { duration: labels.length > 36 ? 0 : 450 },
        plugins: {
          legend: { display: true, labels: { color: colors.tick, font: { family: "Prompt", size: 11 } } },
          tooltip: {
            callbacks: {
              label(ctx) {
                const v = ctx.parsed.y;
                const shown = ctx.datasetIndex === 2 ? v : Math.abs(v);
                return ` ${ctx.dataset.label}: ${shown}`;
              },
            },
          },
        },
        scales: {
          x: { ticks: { color: colors.tick, maxTicksLimit: 10 }, grid: { color: colors.grid } },
          y: {
            suggestedMin: -(maxAbs + 2),
            suggestedMax: maxAbs + 2,
            ticks: { color: colors.tick, callback: (v) => Math.abs(v) },
            grid: { color: colors.grid },
          },
        },
      },
    };
    if (existing) {
      existing.data = payload.data;
      existing.options = payload.options;
      existing.update("none");
      return existing;
    }
    return new Chart(canvas, payload);
  }

  function fillPane(headEl, metaEl, data) {
    if (!headEl || !metaEl) return;
    if (!data) {
      headEl.innerHTML = `<strong>—</strong><span class="muted">${t("compare.missing")}</span>`;
      metaEl.innerHTML = "";
      return;
    }
    headEl.innerHTML = `
      <strong><a href="/match/${data.id}">${esc(data.home_name)} ${esc(data.home_goals)}-${esc(data.away_goals)} ${esc(data.away_name)}</a></strong>
      <span class="muted">${esc(data.league || "")} · ${esc(data.elapsed || 0)}' · ${esc(data.quality?.label || "")}</span>
    `;
    const p1 = data.periods?.first_half;
    const p2 = data.periods?.second_half;
    const sigs = data.signals || [];
    metaEl.innerHTML = `
      <div class="compare-period">
        <span>1H ${t("history.stat_da")} ${p1?.ready ? `${p1.dang_attacks_home}-${p1.dang_attacks_away}` : "—"}</span>
        <span>2H ${t("history.stat_da")} ${p2?.ready ? `${p2.dang_attacks_home}-${p2.dang_attacks_away}` : "—"}</span>
        <span>${t("compare.signals_n", { n: sigs.length })}</span>
      </div>
      <p class="muted">${esc(data.analysis?.title || "")}${data.analysis?.metrics?.best_window ? ` · ${esc(data.analysis.metrics.best_window)}′` : ""}</p>
    `;
  }

  async function loadOne(id) {
    if (!id) return null;
    const res = await fetch(`/api/matches/${id}?sync=0`);
    if (!res.ok) return null;
    return res.json();
  }

  let lastA = null;
  let lastB = null;

  function destroyPane(which) {
    if (which === "a" && chartA) {
      try { chartA.destroy(); } catch (e) {}
      chartA = null;
    }
    if (which === "b" && chartB) {
      try { chartB.destroy(); } catch (e) {}
      chartB = null;
    }
  }

  async function loadCompare() {
    const a = Number(inputA?.value);
    const b = Number(inputB?.value);
    const url = new URL(window.location.href);
    if (a) url.searchParams.set("a", a);
    else url.searchParams.delete("a");
    if (b) url.searchParams.set("b", b);
    else url.searchParams.delete("b");
    history.replaceState({}, "", url);

    try {
      const [dataA, dataB] = await Promise.all([loadOne(a), loadOne(b)]);
      lastA = dataA;
      lastB = dataB;
      fillPane(headA, metaA, dataA);
      fillPane(headB, metaB, dataB);
      if (dataA?.chart) {
        chartA = buildChart(document.getElementById("compareChartA"), dataA, chartA);
      } else {
        destroyPane("a");
      }
      if (dataB?.chart) {
        chartB = buildChart(document.getElementById("compareChartB"), dataB, chartB);
      } else {
        destroyPane("b");
      }
    } catch (err) {
      lastA = lastB = null;
      fillPane(headA, metaA, null);
      fillPane(headB, metaB, null);
      destroyPane("a");
      destroyPane("b");
      console.error(err);
    }
  }

  window.addEventListener("theme:change", () => {
    if (lastA?.chart) {
      destroyPane("a");
      chartA = buildChart(document.getElementById("compareChartA"), lastA, null);
    }
    if (lastB?.chart) {
      destroyPane("b");
      chartB = buildChart(document.getElementById("compareChartB"), lastB, null);
    }
  });

  document.getElementById("btnCompareLoad")?.addEventListener("click", loadCompare);
  if (inputA?.value || inputB?.value) loadCompare();
})();
