(() => {
  const grid = document.getElementById("matchGrid");
  const liveFeed = document.getElementById("liveFeed");
  const feedCount = document.getElementById("feedCount");
  const incomingList = document.getElementById("incomingList");
  const searchInput = document.getElementById("searchInput");
  const filterGroup = document.getElementById("filterGroup");
  const leagueFilter = document.getElementById("leagueFilter");
  const liveCount = document.getElementById("liveCount");
  const signalCount = document.getElementById("signalCount");
  const zoneCount = document.getElementById("zoneCount");
  const incomingCount = document.getElementById("incomingCount");
  const watchCount = document.getElementById("watchCount");
  const liveMeta = document.getElementById("liveMeta");
  const incomingMeta = document.getElementById("incomingMeta");
  const conditionZone = document.getElementById("conditionZone");
  const conditionZoneTrack = document.getElementById("conditionZoneTrack");
  const zoneHitPill = document.getElementById("zoneHitPill");
  const zoneNearPill = document.getElementById("zoneNearPill");
  const zoneSub = document.getElementById("zoneSub");

  let matches = [];
  let upcoming = [];
  let zoneItems = [];
  let filter = "all";
  let league = "";
  let query = "";
  let loading = false;
  let loadingUpcoming = false;
  let lastRenderHash = "";
  let lastUpcomingHash = "";
  let lastLeagueKey = null;

  function esc(s) {
    return String(s ?? "")
      .replace(/&/g, "&amp;")
      .replace(/</g, "&lt;")
      .replace(/>/g, "&gt;")
      .replace(/"/g, "&quot;");
  }

  function clockLabel(m) {
    const st = String(m?.status || "").toUpperCase();
    if (st === "HT") return "HT";
    if (st === "FT" || st === "AET" || st === "PEN") return st;
    const el = Number(m?.elapsed || 0);
    // Provider sent no minute — show half/status instead of a fake 0'/1'
    const thinClock =
      el <= 1 &&
      !(Number(m?.snapshot_count) > 0) &&
      ["1H", "2H", "ET", "BT", "P", "LIVE", "INT"].includes(st);
    if (thinClock) return st === "LIVE" ? "LIVE" : st;
    if (el > 0) return `${el}'`;
    if (["1H", "2H", "ET", "BT", "P", "LIVE", "INT"].includes(st)) return st;
    return "0'";
  }

  function windowFinish(s, span, side) {
    const suffix = span === 8 ? "" : `_${span}`;
    const cor =
      (Number(s[`corner_gain_home${suffix}`]) || 0) -
      (Number(s[`corner_gain_away${suffix}`]) || 0);
    if (!s.shots_known) return side === "home" ? cor >= 1 : cor <= -1;
    const on =
      Number(s[side === "home" ? `shot_on_gain_home${suffix}` : `shot_on_gain_away${suffix}`]) || 0;
    const shots =
      Number(s[side === "home" ? `shot_gain_home${suffix}` : `shot_gain_away${suffix}`]) || 0;
    const corLead = side === "home" ? cor >= 1 : cor <= -1;
    return on >= 1 || (shots >= 1 && corLead);
  }

  function pressureSide(m) {
    const el = Number(m.elapsed || 0);
    // Soccer789 rule: wait 15' before reading the shape.
    if (el > 0 && el < 15) return "neutral";
    const s = m.stats || {};
    // Same choice as the match page: largest gap of at least 5 among 5′, 8′ and 10′.
    let best = null;
    let sawWindow = false;
    for (const span of [5, 8, 10]) {
      const suffix = span === 8 ? "" : `_${span}`;
      const home = s[`dang_gain_home${suffix}`];
      const away = s[`dang_gain_away${suffix}`];
      if (home == null || away == null) continue;
      sawWindow = true;
      const lead = Number(home) - Number(away);
      const mag = Math.abs(lead);
      if (mag < 5) continue;
      const side = lead > 0 ? "home" : "away";
      if (!best || mag > best.mag) best = { span, side, mag };
    }
    if (sawWindow) return best && windowFinish(s, best.span, best.side) ? best.side : "neutral";
    const lead = Number(s.diff || 0);
    const cor = (Number(s.corners_home) || 0) - (Number(s.corners_away) || 0);
    if (Math.abs(lead) < 5) return "neutral";
    const side = lead > 0 ? "home" : "away";
    const finish = s.shots_known
      ? false
      : side === "home"
        ? cor >= 1
        : cor <= -1;
    return finish ? side : "neutral";
  }

  function totalDa(m) {
    const s = m.stats || {};
    return (s.dang_attacks_home || 0) + (s.dang_attacks_away || 0);
  }

  function isHot(m) {
    const s = m.stats || {};
    const totalCrn = (s.corners_home || 0) + (s.corners_away || 0);
    return totalDa(m) >= 60 || totalCrn >= 8;
  }

  function leagueCode(name) {
    if (!name) return "—";
    const clean = String(name)
      .replace(/\b(league|liga|cup|championship|division|premier|series?)\b/gi, "")
      .trim();
    const parts = clean.split(/[\s\-./]+/).filter(Boolean);
    if (!parts.length) return String(name).slice(0, 4).toUpperCase();
    if (parts.length === 1) return parts[0].slice(0, 5).toUpperCase();
    return parts
      .slice(0, 3)
      .map((p) => p.slice(0, 2))
      .join("")
      .toUpperCase()
      .slice(0, 6);
  }

  function fmtOdd(v) {
    if (v == null || Number.isNaN(Number(v))) return "—";
    return Number(v).toFixed(2);
  }

  function fmtLine(v) {
    if (v == null || Number.isNaN(Number(v))) return "";
    const n = Number(v);
    return (n > 0 ? `+${n}` : String(n)).replace(/\.0$/, "");
  }

  function shotTotals(m) {
    const s = m.stats || {};
    const h =
      (s.shot_on_home || 0) + (s.shot_off_home || 0);
    const a =
      (s.shot_on_away || 0) + (s.shot_off_away || 0);
    return { h, a, total: h + a };
  }

  function signalLabel(side, hot) {
    if (side === "home") return { cls: "home", text: t("common.home") };
    if (side === "away") return { cls: "away", text: t("common.away") };
    if (hot) return { cls: "hot", text: t("dash.sig.hot") };
    return { cls: "neutral", text: "—" };
  }

  function zoneTone(m) {
    const z = zoneItems.find((x) => Number(x.id) === Number(m.id));
    if (!z) return "";
    return z.zone === "hit" ? "is-hit" : "is-near";
  }

  function oddsCells(odds) {
    if (!odds?.markets) {
      return {
        ah: `<span class="sb-muted">—</span>`,
        ou: `<span class="sb-muted">—</span>`,
      };
    }
    const ah = odds.markets.ah;
    const ou = odds.markets.ou;
    const blocked = odds.flags?.blocked ? " is-blocked" : "";
    const mode = odds.mode === "live" ? "L" : "P";
    const ahHtml = ah
      ? ah.home != null
        ? `<div class="sb-odds ah${blocked}" title="AH ${fmtLine(ah.line)} · ${esc(odds.bookmaker || "")}">
            <b>${esc(fmtLine(ah.line))}</b>
            <span>${fmtOdd(ah.home)}</span>
            <span>${fmtOdd(ah.away)}</span>
          </div>`
        : `<div class="sb-odds ah${blocked}" title="${esc(t("match.odds_handicap"))} · ${esc(odds.bookmaker || "TotalCorner")}">
            <b>${esc(ah.line || "—")}</b>
            ${ah.pre ? `<span class="sb-muted">(${esc(ah.pre)})</span>` : ""}
          </div>`
      : `<span class="sb-muted">—</span>`;
    const ouHtml = ou
      ? ou.over != null
        ? `<div class="sb-odds ou${blocked}" title="O/U ${esc(ou.line)} · ${mode}">
            <span>O ${fmtOdd(ou.over)}</span>
            <span>U ${fmtOdd(ou.under)}</span>
          </div>`
        : `<div class="sb-odds ou${blocked}" title="${esc(t("match.odds_total_goals"))} · ${esc(odds.bookmaker || "TotalCorner")}">
            <b>${esc(ou.line || "—")}</b>
            ${ou.pre ? `<span class="sb-muted">(${esc(ou.pre)})</span>` : ""}
          </div>`
      : `<span class="sb-muted">—</span>`;
    return {
      ah: `<span class="sb-odd-k">AH</span>${ahHtml}`,
      ou: `<span class="sb-odd-k">O/U</span>${ouHtml}`,
    };
  }

  function rowHTML(m) {
    const side = pressureSide(m);
    const hot = isHot(m);
    const sig = signalLabel(side, hot);
    const st = m.stats || {};
    const homeDa = st.dang_attacks_home || 0;
    const awayDa = st.dang_attacks_away || 0;
    const totalDang = homeDa + awayDa;
    const homePct = totalDang > 0 ? Math.round((homeDa / totalDang) * 100) : null;
    const awayPct = homePct == null ? null : 100 - homePct;
    const crnLine = m.odds?.markets?.corner_line?.line;
    const watched = !!m.watched;
    const odds = oddsCells(m.odds);
    const tone = zoneTone(m);
    const lge = leagueCode(m.league);

    return `
      <article class="sb-row ${tone} side-${side}${watched ? " is-watched" : ""}"
        data-side="${side}" data-hot="${hot}" data-id="${m.id}" role="row">
        <div class="c-star">
          <button class="sb-star" type="button"
            data-watch-toggle
            data-match-id="${m.id}"
            data-fixture-id="${m.api_fixture_id || ""}"
            data-watched="${watched ? "1" : "0"}"
            title="${watched ? t("index.unwatch") : t("common.watch")}"
            aria-label="${watched ? t("index.unwatch") : t("common.watch")}">
            ${watched ? "★" : "☆"}
          </button>
        </div>
        <div class="c-lge" title="${esc(m.league || "")}${
          m.country ? " · " + esc(m.country) : ""
        }">${esc(lge)}</div>
        <div class="c-time"><span class="sb-min">${esc(clockLabel(m))}</span></div>
        <a class="c-match" href="/match/${m.id}">
          <div class="sb-teams">
            <span class="home" title="${esc(m.home_name)}">${esc(m.home_name)}</span>
            <strong class="sb-score">${esc(m.home_goals)}-${esc(m.away_goals)}</strong>
            <span class="away" title="${esc(m.away_name)}">${esc(m.away_name)}</span>
          </div>
          <div class="sb-match-meta">
            <span>${esc(m.league || "League")}</span>
            <span class="sb-da">DA ${esc(st.dang_attacks_home || 0)}-${esc(
              st.dang_attacks_away || 0
            )}</span>
          </div>
        </a>
        <div class="c-attack" title="${esc(t("match.stat_da"))}">
          <div class="sb-attack">
            <i class="home" style="width:${homePct == null ? 0 : homePct}%"></i>
            <i class="away" style="width:${awayPct == null ? 0 : awayPct}%"></i>
          </div>
          <small>${homePct == null ? "—" : `${homePct}% · ${awayPct}%`}</small>
        </div>
        <div class="c-stats" title="${esc(t("match.stat_corners"))}">
          <div class="sb-statline">
            <strong>${esc(st.corners_home || 0)}:${esc(st.corners_away || 0)}</strong>
          </div>
          ${crnLine ? `<em class="sb-badge">C ${esc(crnLine)}</em>` : ""}
        </div>
        <div class="c-ah">${odds.ah}</div>
        <div class="c-ou">${odds.ou}</div>
        <div class="c-sig">
          <span class="signal-tag ${sig.cls}">${sig.text}</span>
          <a class="sb-open" href="/match/${m.id}" title="${t("index.open_chart")}">↗</a>
        </div>
      </article>
    `;
  }

  function feedItemHTML(m) {
    const side = pressureSide(m);
    const tone =
      side === "home" ? "tone-home" : side === "away" ? "tone-away" : "tone-neutral";
    return `
      <a class="sb-feed-item ${tone}" href="/match/${m.id}">
        <span class="tone"></span>
        <span class="score">${esc(m.home_goals)}-${esc(m.away_goals)}</span>
        <span class="min">${esc(clockLabel(m))}</span>
        <span class="name" title="${esc(m.home_name)} vs ${esc(m.away_name)}">${esc(
          m.home_name
        )}</span>
      </a>
    `;
  }

  function kickoffLabel(raw) {
    if (!raw) return "--:--";
    if (window.PulsePitch?.formatAppTime) {
      return window.PulsePitch.formatAppTime(raw, {
        hour: "2-digit",
        minute: "2-digit",
      });
    }
    const d = new Date(String(raw).replace(" ", "T"));
    if (Number.isNaN(d.getTime())) return "--:--";
    const loc = (window.Que789I18n?.lang || window.I18N_LANG || "en") === "th" ? "th-TH" : "en-US";
    return d.toLocaleTimeString(loc, {
      timeZone: "Asia/Bangkok",
      hour: "2-digit",
      minute: "2-digit",
      hour12: false,
    });
  }

  function kickoffDay(raw) {
    if (!raw) return "";
    const d = window.PulsePitch?.parseAppDate
      ? window.PulsePitch.parseAppDate(raw)
      : new Date(String(raw).replace(" ", "T"));
    if (!d || Number.isNaN(d.getTime())) return "";
    const today = new Date();
    const bkk = (dt) =>
      dt.toLocaleDateString("en-CA", { timeZone: "Asia/Bangkok" });
    const day = bkk(d);
    const tday = bkk(today);
    const tomorrow = new Date(today.getTime() + 86400000);
    if (day === tday) return t("common.today");
    if (day === bkk(tomorrow)) return t("common.tomorrow");
    const loc = (window.Que789I18n?.lang || window.I18N_LANG || "en") === "th" ? "th-TH" : "en-US";
    return d.toLocaleDateString(loc, {
      timeZone: "Asia/Bangkok",
      day: "numeric",
      month: "short",
    });
  }

  function oddsStrip(odds, compact = false) {
    if (!odds) return "";
    const mk = odds.markets || odds;
    const ah = mk.ah;
    const ou = mk.ou;
    const crn = mk.corner_line;
    const x = mk["1x2"];
    const bits = [];
    if (ah && ah.line != null && ah.line !== "") {
      bits.push(`<div class="odds-ou tiny">AH ${esc(fmtLine(ah.line))}</div>`);
    }
    if (ou && ou.line) {
      bits.push(`<div class="odds-ou tiny">O/U ${esc(ou.line)}${ou.pre ? ` (${esc(ou.pre)})` : ""}</div>`);
    } else if (ou && ou.over != null) {
      bits.push(`<div class="odds-ou tiny">O/U ${fmtOdd(ou.over)}/${fmtOdd(ou.under)}</div>`);
    }
    if (crn && crn.line) {
      bits.push(`<div class="odds-ou tiny">C ${esc(crn.line)}</div>`);
    }
    if (x && x.home != null && !compact) {
      bits.push(`
        <div class="odds-1x2" title="1X2">
          <span><i>1</i>${fmtOdd(x.home)}</span>
          <span><i>X</i>${fmtOdd(x.draw)}</span>
          <span><i>2</i>${fmtOdd(x.away)}</span>
        </div>`);
    }
    if (!bits.length) return "";
    return `<div class="odds-strip">${bits.join("")}</div>`;
  }

  function incomingLeagueKey(m) {
    const league = m.league || "League";
    return m.country ? `${league} · ${m.country}` : league;
  }

  function incomingRow(m) {
    const odds = oddsStrip(m.odds, true);
    const st = String(m.status || "NS").toUpperCase();
    const showStatus = st && st !== "NS";
    return `
      <article class="incoming-row">
        <time class="inc-time">${kickoffLabel(m.kickoff_at)}</time>
        <div class="inc-match">
          <div class="inc-teams">
            <span class="home" title="${esc(m.home_name)}">${esc(m.home_name)}</span>
            <b>vs</b>
            <span class="away" title="${esc(m.away_name)}">${esc(m.away_name)}</span>
          </div>
          ${odds}
        </div>
        ${showStatus ? `<span class="inc-status">${esc(st)}</span>` : ""}
      </article>
    `;
  }

  function passQuery(m) {
    if (!query) return true;
    const q = query.toLowerCase();
    return `${m.home_name} ${m.away_name} ${m.league || ""} ${m.country || ""}`
      .toLowerCase()
      .includes(q);
  }

  function fillLeagueOptions() {
    if (!leagueFilter) return;
    const leagues = [...new Set(matches.map((m) => m.league).filter(Boolean))].sort();
    // Rebuild <option>s only when the league set actually changed
    const key = leagues.join("|");
    if (key === lastLeagueKey) return;
    lastLeagueKey = key;
    const current = leagueFilter.value;
    leagueFilter.innerHTML =
      `<option value="">${t("index.filter.league")}</option>` +
      leagues.map((l) => `<option value="${esc(l)}">${esc(l)}</option>`).join("");
    if (leagues.includes(current)) leagueFilter.value = current;
  }

  function zoneCardHTML(m) {
    const hit = m.zone === "hit";
    const conds = m.conditions || (m.condition ? [m.condition] : []);
    const progress = Math.max(
      0,
      Math.min(100, Number(m.condition?.progress ?? (hit ? 100 : 70)))
    );
    const chips = conds
      .slice(0, 3)
      .map(
        (c) =>
          `<span class="zone-cond ${esc(c.side || "")}">${esc(c.label || c.name)}${
            c.status === "near" ? " ·~" : ""
          }</span>`
      )
      .join("");
    return `
      <a class="zone-card ${hit ? "is-hit" : "is-near"}" href="/match/${m.id}">
        <div class="zone-card-top">
          <span class="zone-status ${hit ? "hit" : "near"}">${hit ? t("dash.zone.hit") : t("dash.zone.near")}</span>
          <span class="zone-min">${esc(m.elapsed || 0)}'</span>
        </div>
        <div class="zone-scoreline">
          <div class="team" title="${esc(m.home_name)}">${esc(m.home_name)}</div>
          <div class="score">${esc(m.home_goals)}-${esc(m.away_goals)}</div>
          <div class="team away" title="${esc(m.away_name)}">${esc(m.away_name)}</div>
        </div>
        <div class="zone-league">${esc(m.league || "League")}${
          m.country ? " · " + esc(m.country) : ""
        }</div>
        <div class="zone-conds">${chips}</div>
        ${
          hit
            ? ""
            : `<div class="zone-progress" title="${t("index.zone.near_progress", { n: progress })}"><i style="width:${progress}%"></i></div>`
        }
        <div class="zone-card-cta">
          <span>${t("index.zone.view_chart")}</span>
          <span>${t("index.zone.count", {
            n: m.condition_count || conds.length,
            side: (m.side || "home") === "away" ? t("common.away") : t("common.home"),
          })}</span>
        </div>
      </a>`;
  }

  function renderConditionZone() {
    const items = zoneItems || [];
    if (zoneCount) zoneCount.textContent = String(items.length);
    if (!conditionZone || !conditionZoneTrack) return;
    if (!items.length) {
      conditionZone.hidden = true;
      conditionZoneTrack.innerHTML = "";
      return;
    }
    conditionZone.hidden = false;
    const hits = items.filter((x) => x.zone === "hit").length;
    const near = items.filter((x) => x.zone === "near").length;
    if (zoneHitPill) zoneHitPill.textContent = `${t("dash.zone.hit")} ${hits}`;
    if (zoneNearPill) zoneNearPill.textContent = `${t("dash.zone.near")} ${near}`;
    if (zoneSub) {
      zoneSub.textContent =
        hits > 0
          ? t("index.zone.sub_hit", { h: hits, n: near })
          : t("index.zone.sub_near", { n: near });
    }
    conditionZoneTrack.innerHTML = items.map(zoneCardHTML).join("");
  }

  function filteredLive() {
    let list = matches.slice();
    if (query) list = list.filter(passQuery);
    if (league) list = list.filter((m) => m.league === league);
    if (filter === "watch") list = list.filter((m) => m.watched);
    if (filter === "home") list = list.filter((m) => pressureSide(m) === "home");
    if (filter === "away") list = list.filter((m) => pressureSide(m) === "away");
    if (filter === "hot") list = list.filter((m) => totalDa(m) >= 60);
    return list;
  }

  function renderFeed(list) {
    if (!liveFeed) return;
    const feed = (list || matches)
      .slice()
      .sort((a, b) => {
        const pa = pressureSide(a) === "neutral" ? 1 : 0;
        const pb = pressureSide(b) === "neutral" ? 1 : 0;
        if (pa !== pb) return pa - pb;
        return Math.abs(b.stats.diff || 0) - Math.abs(a.stats.diff || 0);
      })
      .slice(0, 24);
    if (feedCount) feedCount.textContent = String(feed.length);
    liveFeed.innerHTML = feed.length
      ? feed.map(feedItemHTML).join("")
      : `<div class="empty-state compact-empty">${t("index.empty.feed")}</div>`;
  }

  function renderLive() {
    if (!grid) return;
    const list = filteredLive();

    if (!list.length) {
      grid.innerHTML = `<div class="empty-state compact-empty">${
        query || filter !== "all" || league
          ? t("index.empty.live_filter")
          : t("index.empty.live")
      }</div>`;
    } else {
      grid.innerHTML = list.map(rowHTML).join("");
    }

    renderFeed(list);

    if (liveCount) liveCount.textContent = String(matches.length);
    if (signalCount) {
      signalCount.textContent = String(
        matches.filter((m) => pressureSide(m) !== "neutral").length
      );
    }
    if (watchCount) {
      watchCount.textContent = String(matches.filter((m) => m.watched).length);
    }
    if (liveMeta) {
      liveMeta.textContent = list.length
        ? list.length === matches.length
          ? t("index.meta.matches", { n: list.length })
          : `${list.length} / ${matches.length}`
        : t("index.meta.matches", { n: 0 });
    }
  }

  function renderIncoming() {
    const list = upcoming.filter(passQuery);
    if (incomingCount) incomingCount.textContent = String(upcoming.length);
    if (!incomingList) return;
    if (!list.length) {
      incomingList.innerHTML = `<div class="empty-state compact-empty">${t("index.empty.incoming")}</div>`;
    } else {
      const dayGroups = {};
      list.forEach((m) => {
        const key = kickoffDay(m.kickoff_at) || t("common.other");
        (dayGroups[key] ||= []).push(m);
      });
      incomingList.innerHTML = Object.keys(dayGroups)
        .map((day) => {
          const rows = dayGroups[day];
          const leagues = {};
          rows.forEach((m) => {
            const key = incomingLeagueKey(m);
            (leagues[key] ||= []).push(m);
          });
          const leagueBlocks = Object.keys(leagues)
            .map((league) => {
              const fixtures = leagues[league];
              return `
                <div class="incoming-league">
                  <div class="incoming-league-head" title="${esc(league)}">
                    <strong>${esc(league)}</strong>
                    <span>${fixtures.length}</span>
                  </div>
                  ${fixtures.map(incomingRow).join("")}
                </div>`;
            })
            .join("");
          return `
          <div class="incoming-day">
            <div class="incoming-day-head"><strong>${esc(day)}</strong><span>${rows.length}</span></div>
            <div class="incoming-leagues">${leagueBlocks}</div>
          </div>`;
        })
        .join("");
    }
    if (incomingMeta) {
      incomingMeta.textContent = list.length
        ? t("index.meta.incoming", { n: list.length })
        : t("index.incoming.meta");
    }
  }

  function boardSignature(rows, zones) {
    const matchPart = rows
      .map((m) => {
        const s = m.stats || {};
        const ah = m.odds?.markets?.ah || {};
        const ou = m.odds?.markets?.ou || {};
        const crn = m.odds?.markets?.corner_line || {};
        return [
          m.id,
          m.elapsed,
          m.home_goals,
          m.away_goals,
          m.status,
          m.watched ? 1 : 0,
          s.dang_attacks_home,
          s.dang_attacks_away,
          s.dang_gain_home,
          s.dang_gain_away,
          s.dang_gain_home_5,
          s.dang_gain_away_5,
          s.dang_gain_home_10,
          s.dang_gain_away_10,
          s.corner_gain_home_5,
          s.corner_gain_away_5,
          s.corner_gain_home_10,
          s.corner_gain_away_10,
          s.corners_home,
          s.corners_away,
          ah.line,
          ah.pre,
          ah.home,
          ah.away,
          ou.line,
          ou.pre,
          ou.over,
          ou.under,
          crn.line,
        ].join(":");
      })
      .join("|");
    const zonePart = (zones || [])
      .map((z) => [z.id, z.zone, z.side, z.elapsed, z.condition?.dang_lead].join(":"))
      .join("|");
    return matchPart + "#" + zonePart;
  }

  function render() {
    renderConditionZone();
    renderLive();
    renderIncoming();
  }

  async function toggleWatch(btn) {
    const watched = btn.dataset.watched === "1";
    const matchId = Number(btn.dataset.matchId);
    const fixtureId = Number(btn.dataset.fixtureId) || null;
    const res = await fetch("/api/watchlist", {
      method: watched ? "DELETE" : "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ match_id: matchId, api_fixture_id: fixtureId }),
    });
    if (!res.ok) return;
    const m = matches.find((x) => x.id === matchId);
    if (m) m.watched = !watched;
    renderLive();
  }

  async function loadLive() {
    if (loading) return;
    loading = true;
    document.body.classList.add("sb-refreshing");
    try {
      const res = await fetch("/api/matches/live?sync=0");
      const data = await res.json();
      matches = data.matches || [];
      zoneItems = data.condition_zone?.items || [];
      fillLeagueOptions();
      window.PulsePitch?.updateSyncMeta(data.sync, data.mode);
      window.PulsePitch?.refreshBudget?.(data.odds?.budget || null);
      // Skip DOM rebuild when the payload is identical to the last render
      const hash = boardSignature(matches, zoneItems);
      if (hash !== lastRenderHash) {
        lastRenderHash = hash;
        renderConditionZone();
        renderLive();
      }
    } catch (err) {
      if (!matches.length && grid) {
        grid.innerHTML = `<div class="empty-state compact-empty">${t("index.fail.live")}</div>`;
      }
      console.error(err);
    } finally {
      loading = false;
      document.body.classList.remove("sb-refreshing");
    }
  }

  async function loadUpcoming(force = false) {
    if (loadingUpcoming) return;
    loadingUpcoming = true;
    try {
      const url = `/api/matches/upcoming?limit=40${force ? "&force=1" : ""}`;
      const res = await fetch(url);
      const data = await res.json();
      upcoming = data.matches || [];
      const hash = upcoming
        .map((m) => {
          const ah = m.odds?.markets?.ah || {};
          const ou = m.odds?.markets?.ou || {};
          const crn = m.odds?.markets?.corner_line || {};
          return [
            m.id,
            m.kickoff_at,
            m.status,
            m.home_name,
            m.away_name,
            ah.line,
            ah.home,
            ah.away,
            ou.line,
            ou.over,
            ou.under,
            crn.line,
          ].join(",");
        })
        .join(";");
      if (hash !== lastUpcomingHash) {
        lastUpcomingHash = hash;
        renderIncoming();
      }
    } catch (err) {
      if (!upcoming.length && incomingList) {
        incomingList.innerHTML = `<div class="empty-state compact-empty">${t("index.fail.incoming")}</div>`;
      }
      console.error(err);
    } finally {
      loadingUpcoming = false;
    }
  }

  searchInput?.addEventListener("input", (e) => {
    query = e.target.value.trim();
    render();
  });

  filterGroup?.addEventListener("click", (e) => {
    const btn = e.target.closest(".chip");
    if (!btn) return;
    filterGroup.querySelectorAll(".chip").forEach((c) => c.classList.remove("active"));
    btn.classList.add("active");
    filter = btn.dataset.filter;
    renderLive();
  });

  leagueFilter?.addEventListener("change", () => {
    league = leagueFilter.value;
    renderLive();
  });

  grid?.addEventListener("click", (e) => {
    const btn = e.target.closest("[data-watch-toggle]");
    if (!btn) return;
    e.preventDefault();
    e.stopPropagation();
    toggleWatch(btn);
  });

  let upcomingTick = 0;
  window.addEventListener("matches:refresh", () => {
    loadLive();
    upcomingTick += 1;
    if (upcomingTick % 3 === 0) loadUpcoming(false);
  });

  loadLive();
  loadUpcoming(false);
})();
