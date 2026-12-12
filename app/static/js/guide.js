(() => {
  const listEl = document.getElementById("guideList");
  const countEl = document.getElementById("guideCount");
  const searchEl = document.getElementById("guideSearch");
  const filterEl = document.getElementById("guideFilter");

  /** @type {any[]} */
  let guides = [];

  function escapeHtml(s) {
    return String(s ?? "")
      .replace(/&/g, "&amp;")
      .replace(/</g, "&lt;")
      .replace(/>/g, "&gt;")
      .replace(/"/g, "&quot;");
  }

  function riskShort(risk) {
    if (risk === "low") return t("guide.risk_low");
    if (risk === "high") return t("guide.risk_high");
    return t("guide.risk_mid");
  }

  function tickerLabel(rules) {
    return (rules?.signal_mode || "multi") === "once" ? t("cond.chip_once") : t("cond.chip_multi");
  }

  function periodLabel(rules) {
    const p = rules?.period || "full";
    if (p === "1h") return t("cond.period_1h");
    if (p === "2h") return t("cond.period_2h");
    return t("cond.period_full");
  }

  function scoreLabel(rules) {
    const map = {
      any: t("cond.chip_any"),
      drawing: t("cond.chip_draw"),
      home_leading: t("cond.chip_home_lead"),
      away_leading: t("cond.chip_away_lead"),
      trailing_side: t("cond.chip_trail"),
      leading_side: t("cond.chip_lead"),
    };
    return map[rules?.score] || rules?.score || t("cond.chip_any");
  }

  function rowHTML(g) {
    const rules = g.rules || {};
    const on = !!g.is_enabled;
    const pros = (g.pros || []).slice(0, 2).map((x) => `<li>${escapeHtml(x)}</li>`).join("");
    const cons = (g.cons || []).slice(0, 2).map((x) => `<li>${escapeHtml(x)}</li>`).join("");
    return `
      <details class="guide-row risk-${escapeHtml(g.risk || "medium")}">
        <summary>
          <span class="gr-name">
            <span class="gr-code">${escapeHtml(g.code || rules.code || "—")}</span>
            <strong>${escapeHtml(g.name)}</strong>
            <em class="${on ? "on" : "off"}">${on ? t("cond.badge_on") : t("cond.badge_off")}</em>
          </span>
          <span class="gr-meta">
            <span class="gr-pill ticker">${tickerLabel(rules)}</span>
            <span class="gr-pill">${periodLabel(rules)}</span>
            <span class="gr-pill">${escapeHtml(scoreLabel(rules))}</span>
            <span class="gr-pill risk">${riskShort(g.risk)}</span>
          </span>
          <span class="gr-sum">${escapeHtml(g.summary || g.description || "—")}</span>
        </summary>
        <div class="guide-row-body">
          <p>${escapeHtml(g.what || "")}</p>
          <div class="guide-row-cols">
            <div>
              <h4>${t("guide.pros")}</h4>
              <ul>${pros || "<li>—</li>"}</ul>
            </div>
            <div>
              <h4>${t("guide.cons")}</h4>
              <ul>${cons || "<li>—</li>"}</ul>
            </div>
          </div>
          <div class="guide-row-foot">
            <span><b>${t("guide.when")}</b> ${escapeHtml(g.best_for || "—")}</span>
            <span><b>${t("guide.avoid")}</b> ${escapeHtml(g.avoid_when || "—")}</span>
          </div>
          ${g.tip ? `<p class="guide-row-tip">${escapeHtml(g.tip)}</p>` : ""}
          ${
            g.condition_id
              ? `<a class="btn btn-sm btn-theme" href="/conditions?edit=${escapeHtml(g.condition_id)}">${t("guide.edit_link")}</a>`
              : ""
          }
        </div>
      </details>
    `;
  }

  function filtered() {
    const q = (searchEl?.value || "").trim().toLowerCase();
    const f = filterEl?.value || "all";
    return guides.filter((g) => {
      if (f === "on" && !g.is_enabled) return false;
      if (f === "off" && g.is_enabled) return false;
      if (String(g.name || "").startsWith("ZZ ·")) return false;
      if (f === "s789") {
        const code = String(g.code || g.rules?.code || "");
        const known = ["HP", "AP", "HPm", "APm", "OW", "DB", "LH", "HR", "CS", "H1"];
        if (!known.includes(code)) return false;
      }
      if (!q) return true;
      const hay = `${g.code || ""} ${g.name} ${g.tag || ""} ${g.summary || ""} ${g.description || ""}`.toLowerCase();
      return hay.includes(q);
    });
  }

  function render() {
    const rows = filtered();
    if (countEl) countEl.textContent = `${rows.length}/${guides.length}`;
    if (!listEl) return;
    if (!rows.length) {
      listEl.innerHTML = `<div class="empty-state compact-empty">${t("guide.empty")}</div>`;
      return;
    }
    listEl.innerHTML = rows.map(rowHTML).join("");
  }

  async function boot() {
    try {
      const res = await fetch("/api/conditions");
      const data = await res.json();
      guides = data.guides || [];
      render();
    } catch (err) {
      console.error(err);
      if (listEl) {
        listEl.innerHTML = `<div class="empty-state">${t("guide.fail")}</div>`;
      }
    }
  }

  searchEl?.addEventListener("input", render);
  filterEl?.addEventListener("change", render);
  boot();
})();
