(() => {
  function esc(s) {
    return String(s ?? "")
      .replace(/&/g, "&amp;")
      .replace(/</g, "&lt;")
      .replace(/>/g, "&gt;")
      .replace(/"/g, "&quot;");
  }

  const form = document.getElementById("conditionForm");
  const listEl = document.getElementById("conditionList");
  const formTitle = document.getElementById("formTitle");
  const condCount = document.getElementById("condCount");
  const alertUnread = document.getElementById("alertUnread");

  function notice(msg, title) {
    if (window.PulsePitch?.notify) return window.PulsePitch.notify(msg, title);
    window.alert(msg);
    return Promise.resolve();
  }

  function scoreLabel(score) {
    return (
      {
        any: t("cond.chip_any"),
        drawing: t("cond.chip_draw"),
        home_leading: t("cond.chip_home_lead"),
        away_leading: t("cond.chip_away_lead"),
        trailing_side: t("cond.chip_trail"),
        leading_side: t("cond.chip_lead"),
      }[score] || score || t("cond.chip_any")
    );
  }

  function sideLabel(side) {
    if (side === "home") return t("common.home");
    if (side === "away") return t("common.away");
    return t("cond.side_either");
  }

  function periodLabel(period) {
    return (
      {
        full: t("cond.period_full"),
        "1h": t("cond.period_1h"),
        "2h": t("cond.period_2h"),
      }[period] || t("cond.period_full")
    );
  }

  function radioValue(name, fallback) {
    const el = document.querySelector(`input[name="${name}"]:checked`);
    return el?.value || fallback;
  }

  function setRadioValue(name, value, fallback) {
    const want = value || fallback;
    const nodes = document.querySelectorAll(`input[name="${name}"]`);
    let matched = false;
    nodes.forEach((n) => {
      const on = n.value === want;
      n.checked = on;
      if (on) matched = true;
    });
    if (!matched && nodes[0]) nodes[0].checked = true;
  }

  function updatePeriodHint() {
    const hint = document.getElementById("periodHint");
    const period = radioValue("rulePeriod", "full");
    const mode = radioValue("ruleSignalMode", "multi");
    if (!hint) return;
    const periodText =
      period === "1h"
        ? t("cond.period_hint_1h")
        : period === "2h"
          ? t("cond.period_hint_2h")
          : t("cond.period_hint_full");
    const modeText =
      mode === "once" ? t("cond.ticker_hint_once") : t("cond.ticker_hint_multi");
    hint.textContent = periodText + modeText;
  }

  function applyPeriodDefaults(period, { force = false } = {}) {
    const minEl = document.getElementById("ruleMinMinute");
    const maxEl = document.getElementById("ruleMaxMinute");
    if (!minEl || !maxEl) return;
    if (period === "1h") {
      if (force || Number(maxEl.value) > 45) maxEl.value = 45;
      if (force && Number(minEl.value) > 45) minEl.value = 15;
    } else if (period === "2h") {
      if (force || Number(minEl.value) < 46) minEl.value = 46;
      if (force || Number(maxEl.value) < 46) maxEl.value = 85;
    }
    updatePeriodHint();
  }

  function rulesFromForm() {
    const code = (document.getElementById("ruleCode")?.value || "").trim();
    return {
      code,
      min_minute: Number(document.getElementById("ruleMinMinute").value || 15),
      max_minute: Number(document.getElementById("ruleMaxMinute").value || 85),
      window: Number(document.getElementById("ruleWindow").value || 8),
      side: document.getElementById("ruleSide").value,
      score: document.getElementById("ruleScore").value,
      period: radioValue("rulePeriod", "full"),
      signal_mode: radioValue("ruleSignalMode", "multi"),
      min_dang_gain_diff: Number(document.getElementById("ruleDang").value || 0),
      min_shot_gain: Number(document.getElementById("ruleShotGain")?.value || 0),
      min_shot_on_lead: Number(document.getElementById("ruleOnLead")?.value || 0),
      min_corners_lead: Number(document.getElementById("ruleCorLead").value || 0),
      block_oscillating: document.getElementById("ruleBlockOsc").checked,
    };
  }

  function fillForm(c) {
    document.getElementById("condId").value = c?.id || "";
    document.getElementById("condName").value = c?.name || "";
    document.getElementById("condDesc").value = c?.description || "";
    document.getElementById("condCooldown").value = c?.cooldown_minutes ?? 10;
    document.getElementById("condEnabled").checked = c?.is_enabled ?? true;
    document.getElementById("condNotifyLine").checked = c?.notify_line ?? false;
    const r = c?.rules || {};
    document.getElementById("ruleCode").value = c?.code || r.code || "";
    document.getElementById("ruleSide").value = r.side || "either";
    document.getElementById("ruleScore").value = r.score || "any";
    setRadioValue("rulePeriod", r.period, "full");
    setRadioValue("ruleSignalMode", r.signal_mode, "multi");
    document.getElementById("ruleMinMinute").value = r.min_minute ?? 15;
    document.getElementById("ruleMaxMinute").value = r.max_minute ?? 85;
    document.getElementById("ruleWindow").value = r.window ?? 8;
    document.getElementById("ruleDang").value = r.min_dang_gain_diff ?? 5;
    if (document.getElementById("ruleShotGain")) document.getElementById("ruleShotGain").value = r.min_shot_gain ?? 0;
    if (document.getElementById("ruleOnLead")) document.getElementById("ruleOnLead").value = r.min_shot_on_lead ?? 0;
    document.getElementById("ruleCorLead").value = r.min_corners_lead ?? 0;
    document.getElementById("ruleBlockOsc").checked = r.block_oscillating ?? true;
    const code = c?.code || r.code;
    formTitle.textContent = c?.id
      ? t("cond.edit_title", { name: `${code ? code + " · " : ""}${c.display_name || c.name}` })
      : t("cond.create_new");
    updatePeriodHint();
  }

  function resetForm() {
    fillForm(null);
  }

  function condCard(c) {
    const r = c.rules || {};
    return `
      <article class="condition-item ${c.is_enabled ? "" : "disabled"}">
        <div class="cond-body">
          <div class="cond-title-row">
            <span class="cond-code">${esc(c.code || r.code || "—")}</span>
            <strong>${esc(c.display_name || c.name)}</strong>
            <span class="cond-badge ${c.is_enabled ? "on" : "off"}">${c.is_enabled ? t("cond.badge_on") : t("cond.badge_off")}</span>
          </div>
          <p class="muted">${esc(c.display_description || c.description || "-")}</p>
          <div class="cond-chips">
            <span>${esc(sideLabel(r.side))}</span>
            <span>${scoreLabel(r.score)}</span>
            <span>${periodLabel(r.period)}</span>
            <span class="chip-ticker">${r.signal_mode === "once" ? t("cond.chip_once") : t("cond.chip_multi")}</span>
            <span>${r.min_minute ?? 15}'–${r.max_minute ?? 85}'</span>
            <span>${t("cond.chip_window", { n: r.window ?? 8 })}</span>
            <span>DA ≥${r.min_dang_gain_diff ?? 0}</span>
            ${r.min_shot_gain ? `<span>${t("cond.chip_shots", { n: r.min_shot_gain })}</span>` : ""}
            <span>${t("cond.chip_hits", { n: c.hits_24h || 0 })}</span>
            ${c.notify_line ? "<span>TG</span>" : ""}
          </div>
        </div>
        <div class="cond-actions">
          <button class="btn btn-sm btn-theme" data-edit="${c.id}">${t("common.edit")}</button>
          <button class="btn btn-sm btn-theme" data-toggle="${c.id}" data-enabled="${c.is_enabled ? 0 : 1}">
            ${c.is_enabled ? t("common.disable") : t("common.enable")}
          </button>
          <button class="btn btn-sm btn-theme" data-del="${c.id}">${t("common.delete")}</button>
        </div>
      </article>
    `;
  }

  async function loadConditions() {
    try {
      const res = await fetch("/api/conditions");
      if (!res.ok) throw new Error("HTTP " + res.status);
      const data = await res.json();
      const rows = (data.conditions || []).filter(
        (c) => !String(c.name || "").startsWith("ZZ")
      );
      condCount.textContent = String(rows.filter((c) => c.is_enabled).length);
      renderPresets(data.presets || []);
      listEl.innerHTML = rows.length
        ? rows.map(condCard).join("")
        : `<div class="empty-state">${t("cond.empty")}</div>`;
      return rows;
    } catch (e) {
      if (listEl) {
        listEl.innerHTML = `<div class="empty-state">${t("common.error")}</div>`;
      }
      return [];
    }
  }

  async function loadNotify() {
    const res = await fetch("/api/notify/settings");
    if (!res.ok) throw new Error("HTTP " + res.status);
    const data = await res.json();
    const tokenEl = document.getElementById("tgBotToken");
    const chatEl = document.getElementById("tgChatId");
    const enabledEl = document.getElementById("tgEnabled");
    if (tokenEl) tokenEl.value = data.telegram_bot_token || "";
    if (chatEl) chatEl.value = data.telegram_chat_id || "";
    if (enabledEl) enabledEl.checked = !!data.telegram_enabled;
    const qs = document.getElementById("quietStart");
    const qe = document.getElementById("quietEnd");
    const gcd = document.getElementById("globalCooldown");
    if (qs) qs.value = data.quiet_start || "";
    if (qe) qe.value = data.quiet_end || "";
    if (gcd) gcd.value = data.global_cooldown_minutes ?? 5;
    const ql = document.getElementById("quietNowLabel");
    if (ql) ql.textContent = data.quiet_now ? t("cond.quiet_now") : "";
    const ready = document.getElementById("tgReadyLabel");
    if (ready) {
      ready.textContent = data.ready
        ? t("common.ready")
        : data.has_token && data.has_chat_id
          ? t("common.inactive")
          : t("common.incomplete");
      ready.className = `status-chip ${data.ready ? "ok" : "soft"}`;
    }
  }

  function renderPresets(presets) {
    const row = document.getElementById("presetRow");
    if (!row) return;
    if (!presets?.length) {
      row.innerHTML = "";
      return;
    }
    row.innerHTML = `
      <div class="preset-head">
        <div>
          <strong>${t("cond.presets")}</strong>
          <span class="muted">${t("cond.presets_sub")}</span>
        </div>
        <button class="btn btn-sm btn-accent" type="button" id="btnInstallPresets">${t("cond.install_pack")}</button>
      </div>
      <div class="preset-chips">
        ${presets
          .map((p, i) => {
            const mode = p.rules?.signal_mode === "once" ? "1x" : "Multi";
            const code = p.code || p.rules?.code || "";
            return `<button class="chip" type="button" data-preset="${i}" title="${esc(
              p.description || ""
            )}"><em>${esc(code || mode)}</em> ${esc(p.display_name || p.name)}</button>`;
          })
          .join("")}
      </div>`;
    row.querySelectorAll("[data-preset]").forEach((btn) => {
      btn.addEventListener("click", () => {
        const p = presets[Number(btn.dataset.preset)];
        if (!p) return;
        fillForm({
          name: p.name,
          code: p.code || p.rules?.code,
          description: p.description,
          rules: p.rules,
          cooldown_minutes: p.cooldown_minutes ?? 10,
          is_enabled: true,
          notify_line: false,
        });
        document.getElementById("condId").value = "";
        formTitle.textContent = t("cond.from_preset", {
          name: `${p.code || ""} ${p.display_name || p.name}`.trim(),
        });
        document.getElementById("conditionForm")?.scrollIntoView({ behavior: "smooth", block: "start" });
      });
    });
    document.getElementById("btnInstallPresets")?.addEventListener("click", async () => {
      const res = await fetch("/api/conditions/install-presets", { method: "POST" });
      if (!res.ok) throw new Error("HTTP " + res.status);
      const data = await res.json();
      if (!data.ok) {
        await notice(data.error || t("cond.install_fail"), t("common.error"));
        return;
      }
      await loadConditions();
      const n = (data.updated || []).length + (data.added || []).length;
      await notice(
        n
          ? t("cond.pack_synced", {
              u: (data.updated || []).length,
              a: (data.added || []).length,
            })
          : t("cond.pack_ok"),
        t("cond.presets")
      );
    });
  }

  form?.addEventListener("submit", async (e) => {
    e.preventDefault();
    const submitBtn = e.submitter || form.querySelector('button[type="submit"]');
    if (submitBtn?.disabled) return;
    if (submitBtn) submitBtn.disabled = true;
    try {
      const id = document.getElementById("condId").value;
      const payload = {
        name: document.getElementById("condName").value.trim(),
        description: document.getElementById("condDesc").value.trim(),
        rules: rulesFromForm(),
        cooldown_minutes: Number(document.getElementById("condCooldown").value || 10),
        is_enabled: document.getElementById("condEnabled").checked,
        notify_line: document.getElementById("condNotifyLine").checked,
      };
      const res = await fetch(id ? `/api/conditions/${id}` : "/api/conditions", {
        method: id ? "PUT" : "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify(payload),
      });
      if (!res.ok) {
        await notice(t("cond.save_fail"), t("common.error"));
        return;
      }
      resetForm();
      await loadConditions();
      await notice(t("cond.saved"), t("common.success"));
    } finally {
      if (submitBtn) submitBtn.disabled = false;
    }
  });

  document.getElementById("btnResetForm")?.addEventListener("click", resetForm);

  form?.addEventListener("change", (e) => {
    const el = e.target;
    if (!(el instanceof HTMLInputElement)) return;
    if (el.name === "rulePeriod") {
      applyPeriodDefaults(el.value, { force: true });
    } else if (el.name === "ruleSignalMode") {
      updatePeriodHint();
    }
  });

  document.getElementById("btnEvaluate")?.addEventListener("click", async () => {
    const btn = document.getElementById("btnEvaluate");
    if (btn?.disabled) return;
    if (btn) btn.disabled = true;
    try {
      const res = await fetch("/api/conditions/evaluate", { method: "POST" });
      if (!res.ok) throw new Error("HTTP " + res.status);
      const data = await res.json();
      await loadConditions();
      window.PulsePitch?.refreshAlertBadge?.();
      await notice(t("alerts.eval_done", { n: data.hits || 0 }), t("common.evaluate"));
      if ((data.hits || 0) > 0) window.PulsePitch?.openAlerts?.();
    } catch (e) {
      await notice(t("alerts.eval_fail"), t("common.error"));
    } finally {
      if (btn) btn.disabled = false;
    }
  });

  document.getElementById("btnSaveTelegram")?.addEventListener("click", async () => {
    const btn = document.getElementById("btnSaveTelegram");
    if (btn?.disabled) return;
    if (btn) btn.disabled = true;
    try {
      await fetch("/api/notify/settings", {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({
          telegram_bot_token: document.getElementById("tgBotToken")?.value.trim() || "",
          telegram_chat_id: document.getElementById("tgChatId")?.value.trim() || "",
          telegram_enabled: !!document.getElementById("tgEnabled")?.checked,
          quiet_start: document.getElementById("quietStart")?.value || "",
          quiet_end: document.getElementById("quietEnd")?.value || "",
          global_cooldown_minutes: Number(document.getElementById("globalCooldown")?.value || 5),
        }),
      });
      await loadNotify();
      await notice(t("cond.tg_saved"), t("common.success"));
    } finally {
      if (btn) btn.disabled = false;
    }
  });

  document.getElementById("btnTestTelegram")?.addEventListener("click", async () => {
    const btn = document.getElementById("btnTestTelegram");
    if (btn?.disabled) return;
    if (btn) btn.disabled = true;
    try {
      // Save first so test uses the values currently in the form
      await fetch("/api/notify/settings", {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({
          telegram_bot_token: document.getElementById("tgBotToken")?.value.trim() || "",
          telegram_chat_id: document.getElementById("tgChatId")?.value.trim() || "",
          telegram_enabled: true,
          quiet_start: document.getElementById("quietStart")?.value || "",
          quiet_end: document.getElementById("quietEnd")?.value || "",
          global_cooldown_minutes: Number(document.getElementById("globalCooldown")?.value || 5),
        }),
      });
      const res = await fetch("/api/notify/test", {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({}),
      });
      const data = await res.json().catch(() => ({}));
      await loadNotify();
      if (data.ok) {
        await notice(t("cond.tg_test_ok"), "Telegram");
      } else {
        await notice(data.error || t("cond.tg_test_fail"), t("common.error"));
      }
    } finally {
      if (btn) btn.disabled = false;
    }
  });

  listEl?.addEventListener("click", async (e) => {
    const edit = e.target.closest("[data-edit]");
    const del = e.target.closest("[data-del]");
    const toggle = e.target.closest("[data-toggle]");
    if (edit) {
      try {
        const res = await fetch(`/api/conditions/${edit.dataset.edit}`);
        if (!res.ok) throw new Error("HTTP " + res.status);
        const data = await res.json();
        fillForm(data.condition);
      } catch (err) {
        console.error(err);
        await notice(t("common.error"), t("common.error"));
      }
      return;
    }
    if (toggle) {
      if (toggle.disabled) return;
      toggle.disabled = true;
      try {
        const id = toggle.dataset.toggle;
        const res = await fetch(`/api/conditions/${id}`);
        if (!res.ok) throw new Error("HTTP " + res.status);
        const data = await res.json();
        const c = data.condition;
        c.is_enabled = toggle.dataset.enabled === "1";
        await fetch(`/api/conditions/${id}`, {
          method: "PUT",
          headers: { "Content-Type": "application/json" },
          body: JSON.stringify(c),
        });
        await loadConditions();
      } finally {
        toggle.disabled = false;
      }
      return;
    }
    if (del) {
      if (!confirm(t("cond.confirm_del"))) return;
      await fetch(`/api/conditions/${del.dataset.del}`, { method: "DELETE" });
      await loadConditions();
    }
  });

  window.addEventListener("alerts:updated", (e) => {
    if (alertUnread) alertUnread.textContent = String(e.detail?.unread ?? 0);
  });

  async function refreshAll() {
    await Promise.all([loadConditions(), loadNotify()]);
    window.PulsePitch?.refreshAlertBadge?.();
    const editId = Number(new URLSearchParams(window.location.search).get("edit") || 0);
    if (!editId) return;
    try {
      const res = await fetch(`/api/conditions/${editId}`);
      if (!res.ok) return;
      const data = await res.json();
      if (data.condition) fillForm(data.condition);
    } catch (e) {}
  }

  // Conditions rarely change — refresh every ~4 ticks instead of every tick
  let condTick = 0;
  window.addEventListener("matches:refresh", () => {
    condTick += 1;
    if (condTick % 4 === 0) loadConditions();
  });
  refreshAll();
})();
