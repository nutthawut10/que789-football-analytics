"""Soccer789-style alert conditions.

Evaluate live match snapshots against user-defined rules and store hits.
Optional Telegram Bot notify when a new hit is created.
"""

from __future__ import annotations

import json
from datetime import datetime, time
from time import monotonic
from typing import Any

import requests

from app.config import Config
from app.db import db_cursor
from app.i18n import translate
from app.services.analyzer import analyze_match
from app.services.soccer789_pack import (
    GUIDES_BY_CODE,
    SOCCER789_PACK,
    localize_guide,
    normalize_code,
    pack_label,
    presets_for_api,
    resolve_code,
    short_label,
)
from app.timeutil import format_dt, now as app_now


def _tr(key: str, **kwargs) -> str:
    try:
        return translate(key, None, **kwargs)
    except Exception:
        return translate(key, "en", **kwargs)


DEFAULT_RULES = {
    "min_minute": 15,
    "max_minute": 85,
    "window": 8,
    "side": "either",  # home | away | either
    "min_dang_gain_diff": 5,
    "min_shot_gain": 0,
    "min_shot_on_lead": 0,
    "min_corners_lead": 0,
    # any | drawing | trailing_side | leading_side | home_leading | away_leading
    "score": "any",
    "period": "full",  # full | 1h | 2h
    "signal_mode": "multi",  # once | multi
    "block_oscillating": True,
    "code": "",  # Soccer789 short code e.g. HP / AP / OW
}


# API + UI presets (Soccer789 pack with short codes)
PRESETS = presets_for_api()


# Guides live in soccer789_pack.GUIDES_BY_CODE (keyed by HP/AP/…)
CONDITION_GUIDES: dict[str, dict] = {
    p["name"]: dict(GUIDES_BY_CODE[p["code"]])
    for p in SOCCER789_PACK
    if p["code"] in GUIDES_BY_CODE
}


def _guide_from_rules(name: str, rules: dict | None, description: str | None = None) -> dict:
    """Fallback guide for custom conditions based on their rules."""
    r = dict(DEFAULT_RULES)
    r.update(rules or {})
    side = r.get("side") or "either"
    score = r.get("score") or "any"
    period = r.get("period") or "full"
    signal_mode = r.get("signal_mode") or "multi"
    period_label = {
        "1h": _tr("guide.custom.period_1h"),
        "2h": _tr("guide.custom.period_2h"),
    }.get(period, _tr("guide.custom.period_full"))
    signal_label = (
        _tr("guide.custom.signal_once")
        if signal_mode == "once"
        else _tr("guide.custom.signal_multi")
    )
    risk = "medium"
    if score == "trailing_side" or int(r.get("min_corners_lead") or 0) >= 2:
        risk = "high"
    if int(r.get("min_shot_on_lead") or 0) >= 1 and int(r.get("min_shot_gain") or 0) >= 2:
        risk = "medium"
    shot_bits = _tr("guide.custom.trigger_shots", n=r.get("min_shot_gain"))
    if int(r.get("min_shot_on_lead") or 0):
        shot_bits += _tr("guide.custom.trigger_shot_on", n=r.get("min_shot_on_lead"))
    if int(r.get("min_corners_lead") or 0):
        shot_bits += _tr("guide.custom.trigger_corners", n=r.get("min_corners_lead"))
    return {
        "tag": "Custom",
        "risk": risk,
        "summary": description
        or _tr(
            "guide.custom.summary",
            side=side,
            period=period_label,
            min_m=r.get("min_minute"),
            max_m=r.get("max_minute"),
        ),
        "what": _tr("guide.custom.what"),
        "triggers": [
            _tr(
                "guide.custom.trigger_window",
                period=period_label,
                min_m=r.get("min_minute"),
                max_m=r.get("max_minute"),
            ),
            _tr(
                "guide.custom.trigger_side",
                side=side,
                da=r.get("min_dang_gain_diff"),
                window=r.get("window"),
            ),
            shot_bits,
            _tr("guide.custom.trigger_score", score=score, signal=signal_label),
        ],
        "pros": [
            _tr("guide.custom.pro_1"),
            _tr("guide.custom.pro_2"),
        ],
        "cons": [
            _tr("guide.custom.con_1"),
            _tr("guide.custom.con_2"),
        ],
        "best_for": _tr("guide.custom.best_for"),
        "avoid_when": _tr("guide.custom.avoid_when"),
        "tip": _tr("guide.custom.tip"),
    }


def get_condition_guide(name: str, rules: dict | None = None, description: str | None = None) -> dict:
    code = resolve_code(name, rules)
    if code and code in GUIDES_BY_CODE:
        return localize_guide(GUIDES_BY_CODE[code])
    guide = CONDITION_GUIDES.get(name or "")
    if guide:
        return localize_guide(guide)
    return _guide_from_rules(name, rules, description)


def list_condition_guides(conditions: list[dict] | None = None) -> list[dict]:
    """Guides for Guide page — prefer saved conditions, fill missing pack."""
    rows = conditions if conditions is not None else list_conditions()
    by_name = {c.get("name"): c for c in rows}
    by_code: dict[str, dict] = {}
    for c in rows:
        code = resolve_code(c.get("name"), c.get("rules"))
        if code and code not in by_code:
            by_code[code] = c

    ordered: list[tuple[str, dict | None, dict | None]] = []
    seen_codes: set[str] = set()
    for p in SOCCER789_PACK:
        code = p["code"]
        seen_codes.add(code)
        row = by_code.get(code) or by_name.get(p["name"])
        ordered.append((p["name"], row, p))
    for c in rows:
        code = resolve_code(c.get("name"), c.get("rules"))
        if code and code in seen_codes:
            continue
        if c.get("name") in {x[0] for x in ordered}:
            continue
        ordered.append((c["name"], c, None))

    out: list[dict] = []
    for name, row, preset in ordered:
        rules = (row or {}).get("rules") or (preset or {}).get("rules") or {}
        desc = (row or {}).get("description") or (preset or {}).get("description")
        code = resolve_code(name, rules) or (preset or {}).get("code") or ""
        guide = get_condition_guide(name, rules, desc)
        out.append(
            {
                "name": pack_label(code, name),
                "canonical_name": name,
                "code": code or short_label(name, rules),
                "condition_id": (row or {}).get("id"),
                "is_enabled": bool((row or {}).get("is_enabled")) if row else False,
                "pack": preset is not None,
                "description": desc,
                "rules": rules,
                **guide,
            }
        )
    return out


_TABLES_ENSURED = False


def ensure_condition_tables():
    global _TABLES_ENSURED
    if _TABLES_ENSURED:
        return
    stmts = [
        """
        CREATE TABLE IF NOT EXISTS alert_conditions (
          id INT AUTO_INCREMENT PRIMARY KEY,
          name VARCHAR(120) NOT NULL,
          description VARCHAR(255) NULL,
          rules_json JSON NOT NULL,
          is_enabled TINYINT(1) NOT NULL DEFAULT 1,
          cooldown_minutes INT NOT NULL DEFAULT 10,
          notify_line TINYINT(1) NOT NULL DEFAULT 0,
          created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
          updated_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP ON UPDATE CURRENT_TIMESTAMP
        ) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4
        """,
        """
        CREATE TABLE IF NOT EXISTS alert_hits (
          id BIGINT AUTO_INCREMENT PRIMARY KEY,
          condition_id INT NOT NULL,
          match_id INT NOT NULL,
          side VARCHAR(16) NOT NULL,
          minute INT NOT NULL,
          title VARCHAR(200) NOT NULL,
          message VARCHAR(500) NOT NULL,
          metrics_json JSON NULL,
          is_read TINYINT(1) NOT NULL DEFAULT 0,
          notified_line TINYINT(1) NOT NULL DEFAULT 0,
          created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
          UNIQUE KEY uq_hit_dedupe (condition_id, match_id, side, minute),
          INDEX idx_hits_created (created_at),
          INDEX idx_hits_unread (is_read, created_at),
          CONSTRAINT fk_hit_condition FOREIGN KEY (condition_id)
            REFERENCES alert_conditions(id) ON DELETE CASCADE,
          CONSTRAINT fk_hit_match FOREIGN KEY (match_id)
            REFERENCES matches(id) ON DELETE CASCADE
        ) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4
        """,
        """
        CREATE TABLE IF NOT EXISTS notify_settings (
          id INT PRIMARY KEY DEFAULT 1,
          line_token VARCHAR(255) NULL,
          line_enabled TINYINT(1) NOT NULL DEFAULT 0,
          telegram_bot_token VARCHAR(255) NULL,
          telegram_chat_id VARCHAR(64) NULL,
          telegram_enabled TINYINT(1) NOT NULL DEFAULT 0,
          updated_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP ON UPDATE CURRENT_TIMESTAMP
        ) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4
        """,
    ]
    with db_cursor(commit=True) as cur:
        for sql in stmts:
            cur.execute(sql)
        cur.execute("SELECT COUNT(*) AS c FROM alert_conditions")
        if cur.fetchone()["c"] == 0:
            for p in PRESETS:
                cur.execute(
                    """
                    INSERT INTO alert_conditions
                    (name, description, rules_json, is_enabled, cooldown_minutes, notify_line)
                    VALUES (%s,%s,%s,1,%s,0)
                    """,
                    (
                        p["name"],
                        p["description"],
                        json.dumps(p["rules"], ensure_ascii=False),
                        int(p.get("cooldown_minutes") or 10),
                    ),
                )
        else:
            _insert_missing_presets(cur)
        cur.execute("SELECT id FROM notify_settings WHERE id=1")
        if not cur.fetchone():
            cur.execute(
                "INSERT INTO notify_settings (id, telegram_enabled, line_enabled) VALUES (1, 0, 0)"
            )
    _TABLES_ENSURED = True
    # Normalize names/codes to Soccer789 pack (safe upsert; disables duplicates)
    try:
        sync_soccer789_pack()
    except Exception:
        pass


def _insert_missing_presets(cur) -> list[str]:
    """Insert PRESETS that are not yet in DB. Returns added names."""
    cur.execute("SELECT name FROM alert_conditions")
    existing = {r["name"] for r in cur.fetchall()}
    added: list[str] = []
    for p in PRESETS:
        if p["name"] in existing:
            continue
        cur.execute(
            """
            INSERT INTO alert_conditions
            (name, description, rules_json, is_enabled, cooldown_minutes, notify_line)
            VALUES (%s,%s,%s,0,%s,0)
            """,
            (
                p["name"],
                p["description"],
                json.dumps(p["rules"], ensure_ascii=False),
                int(p.get("cooldown_minutes") or 10),
            ),
        )
        added.append(p["name"])
    return added


def install_missing_presets() -> dict:
    """Install/sync Soccer789 pack (codes HP/AP/…) into alert_conditions."""
    ensure_condition_tables()
    return sync_soccer789_pack()


def sync_soccer789_pack() -> dict:
    """Upsert canonical Soccer789 conditions and disable duplicate aliases."""
    ensure_condition_tables()
    updated: list[str] = []
    added: list[str] = []
    disabled: list[str] = []

    with db_cursor(commit=True) as cur:
        cur.execute("SELECT id, name, rules_json, is_enabled FROM alert_conditions")
        rows = cur.fetchall()

        def parse_row(r):
            try:
                rules = json.loads(r["rules_json"] or "{}")
            except Exception:
                rules = {}
            return {
                "id": r["id"],
                "name": r["name"],
                "rules": rules,
                "is_enabled": bool(r["is_enabled"]),
            }

        parsed = [parse_row(r) for r in rows]

        for pack in SOCCER789_PACK:
            code = pack["code"]
            aliases = set([pack["name"], *pack.get("aliases", [])])
            matches = []
            for c in parsed:
                if str(c["name"]).startswith("ZZ"):
                    continue
                c_code = resolve_code(c["name"], c["rules"])
                if c["name"] in aliases or c_code == code:
                    matches.append(c)
            matches.sort(key=lambda c: (0 if c["is_enabled"] else 1, c["id"]))

            rules_json = json.dumps(pack["rules"], ensure_ascii=False)
            want_on = bool(pack.get("default_enabled"))
            if matches:
                winner = matches[0]
                # Keep ON if any match was on, but never auto-enable optional multi/1H packs
                keep_on = any(m["is_enabled"] for m in matches)
                if not want_on:
                    keep_on = keep_on and any(
                        m["name"] in aliases and m["name"] != pack["name"] for m in matches
                    )
                    # Optional packs stay off unless user already had that exact name enabled
                    keep_on = any(
                        m["is_enabled"] and m["name"] == pack["name"] for m in matches
                    )
                cur.execute(
                    """
                    UPDATE alert_conditions
                    SET name=%s, description=%s, rules_json=%s, cooldown_minutes=%s,
                        is_enabled=%s
                    WHERE id=%s
                    """,
                    (
                        pack["name"],
                        pack["description"],
                        rules_json,
                        int(pack.get("cooldown_minutes") or 10),
                        1 if keep_on else 0,
                        winner["id"],
                    ),
                )
                updated.append(f"{code}:{pack['name']}")
                for dup in matches[1:]:
                    if str(dup["name"]).startswith("ZZ"):
                        continue
                    cur.execute(
                        """
                        UPDATE alert_conditions
                        SET name=%s, is_enabled=0, description=%s
                        WHERE id=%s
                        """,
                        (
                            f"ZZ · {dup['name']}"[:120],
                            f"merged into {code} ({pack['name']})",
                            dup["id"],
                        ),
                    )
                    disabled.append(dup["name"])
            else:
                # Avoid inserting if a canonical name already exists (race / prior sync)
                cur.execute(
                    "SELECT id FROM alert_conditions WHERE name=%s LIMIT 1",
                    (pack["name"],),
                )
                if cur.fetchone():
                    continue
                cur.execute(
                    """
                    INSERT INTO alert_conditions
                    (name, description, rules_json, is_enabled, cooldown_minutes, notify_line)
                    VALUES (%s,%s,%s,%s,%s,0)
                    """,
                    (
                        pack["name"],
                        pack["description"],
                        rules_json,
                        1 if want_on else 0,
                        int(pack.get("cooldown_minutes") or 10),
                    ),
                )
                added.append(pack["name"])

    _invalidate_condition_cache()
    return {
        "ok": True,
        "added": added,
        "updated": updated,
        "disabled": disabled,
        "count": len(added) + len(updated),
    }


def _parse_rules(raw: Any) -> dict:
    if isinstance(raw, dict):
        rules = raw
    elif isinstance(raw, str):
        rules = json.loads(raw or "{}")
    else:
        rules = {}
    out = dict(DEFAULT_RULES)
    out.update(rules or {})

    period = str(out.get("period") or "full").lower()
    if period in {"1h", "first", "first_half", "1st"}:
        out["period"] = "1h"
    elif period in {"2h", "second", "second_half", "2nd"}:
        out["period"] = "2h"
    else:
        out["period"] = "full"

    mode = str(out.get("signal_mode") or "multi").lower()
    out["signal_mode"] = "once" if mode in {"once", "one", "single"} else "multi"

    score = str(out.get("score") or "any").lower()
    allowed_scores = {
        "any",
        "drawing",
        "trailing_side",
        "leading_side",
        "home_leading",
        "away_leading",
    }
    out["score"] = score if score in allowed_scores else "any"
    out["code"] = normalize_code(out.get("code")) or ""
    return out


def _period_ok(rules: dict, minute: int) -> bool:
    """Restrict evaluation to 1H / 2H / full game (in addition to min/max minute)."""
    period = (rules.get("period") or "full").lower()
    if period == "1h":
        return minute <= 45
    if period == "2h":
        return minute >= 46
    return True


def _signal_once(rules: dict) -> bool:
    return (rules.get("signal_mode") or "multi").lower() == "once"


_LIST_CACHE: dict[str, tuple[float, list]] = {}
_LIST_TTL = 15.0


def _invalidate_condition_cache() -> None:
    _LIST_CACHE.clear()


def list_conditions(*, with_hits: bool = True) -> list[dict]:
    """Condition rows. Chart scans skip the hit-count subqueries."""
    now = monotonic()
    key = "all" if with_hits else "rules"
    cached = _LIST_CACHE.get(key)
    if cached and now - cached[0] < _LIST_TTL:
        return cached[1]
    if not with_hits:
        full = _LIST_CACHE.get("all")
        if full and now - full[0] < _LIST_TTL:
            return full[1]
    rows = _load_conditions(with_hits=with_hits)
    _LIST_CACHE[key] = (now, rows)
    return rows


def _load_conditions(*, with_hits: bool = True) -> list[dict]:
    hit_sql = ""
    if with_hits:
        hit_sql = """
              (SELECT COUNT(*) FROM alert_hits h WHERE h.condition_id=c.id) AS hit_count,
              (SELECT COUNT(*) FROM alert_hits h
               WHERE h.condition_id=c.id AND h.created_at >= (NOW() - INTERVAL 1 DAY)
              ) AS hits_24h,"""
    with db_cursor() as cur:
        cur.execute(
            f"""
            SELECT c.*,{hit_sql}
            1 AS _ok
            FROM alert_conditions c
            ORDER BY c.is_enabled DESC, c.id ASC
            """
        )
        rows = cur.fetchall()
    result = []
    for r in rows:
        rules = _parse_rules(r["rules_json"])
        name = r["name"]
        if not rules.get("code"):
            rules["code"] = resolve_code(name, rules)
        result.append(
            {
                "id": r["id"],
                "name": name,
                "code": rules.get("code") or short_label(name, rules),
                "description": r["description"],
                "rules": rules,
                "is_enabled": bool(r["is_enabled"]),
                "cooldown_minutes": r["cooldown_minutes"],
                "notify_line": bool(r["notify_line"]),
                "hit_count": int(r.get("hit_count") or 0),
                "hits_24h": int(r.get("hits_24h") or 0),
                "updated_at": format_dt(r.get("updated_at"), with_tz=True),
            }
        )
    return result


def get_condition(condition_id: int) -> dict | None:
    with db_cursor() as cur:
        cur.execute("SELECT * FROM alert_conditions WHERE id=%s", (condition_id,))
        r = cur.fetchone()
    if not r:
        return None
    rules = _parse_rules(r["rules_json"])
    name = r["name"]
    if not rules.get("code"):
        rules["code"] = resolve_code(name, rules)
    return {
        "id": r["id"],
        "name": name,
        "code": rules.get("code") or short_label(name, rules),
        "description": r["description"],
        "rules": rules,
        "is_enabled": bool(r["is_enabled"]),
        "cooldown_minutes": r["cooldown_minutes"],
        "notify_line": bool(r["notify_line"]),
    }


def create_condition(payload: dict) -> dict:
    rules = _parse_rules(payload.get("rules") or DEFAULT_RULES)
    name = (payload.get("name") or "New Condition")[:120]
    if not rules.get("code"):
        rules["code"] = resolve_code(name, rules) or short_label(name, rules)
    with db_cursor(commit=True) as cur:
        cur.execute(
            """
            INSERT INTO alert_conditions
            (name, description, rules_json, is_enabled, cooldown_minutes, notify_line)
            VALUES (%s,%s,%s,%s,%s,%s)
            """,
            (
                name,
                (payload.get("description") or "")[:255],
                json.dumps(rules, ensure_ascii=False),
                1 if payload.get("is_enabled", True) else 0,
                int(payload.get("cooldown_minutes") or 10),
                1 if payload.get("notify_line") else 0,
            ),
        )
        cid = cur.lastrowid
    _invalidate_condition_cache()
    return get_condition(cid)


def update_condition(condition_id: int, payload: dict) -> dict | None:
    current = get_condition(condition_id)
    if not current:
        return None
    rules = _parse_rules(payload.get("rules") or current["rules"])
    name = (payload.get("name") or current["name"])[:120]
    if not rules.get("code"):
        rules["code"] = resolve_code(name, rules) or short_label(name, rules)
    with db_cursor(commit=True) as cur:
        cur.execute(
            """
            UPDATE alert_conditions
            SET name=%s, description=%s, rules_json=%s, is_enabled=%s,
                cooldown_minutes=%s, notify_line=%s
            WHERE id=%s
            """,
            (
                name,
                (payload.get("description") if "description" in payload else current["description"] or "")[:255],
                json.dumps(rules, ensure_ascii=False),
                1 if payload.get("is_enabled", current["is_enabled"]) else 0,
                int(payload.get("cooldown_minutes", current["cooldown_minutes"])),
                1 if payload.get("notify_line", current["notify_line"]) else 0,
                condition_id,
            ),
        )
    _invalidate_condition_cache()
    return get_condition(condition_id)


def delete_condition(condition_id: int) -> bool:
    with db_cursor(commit=True) as cur:
        cur.execute("DELETE FROM alert_conditions WHERE id=%s", (condition_id,))
        deleted = cur.rowcount > 0
    if deleted:
        _invalidate_condition_cache()
    return deleted


def _signed(value: int) -> str:
    return f"+{value}" if value >= 0 else str(value)


def _alert_message(row: dict, metrics: dict) -> str:
    """Show a stored hit in the current language. The saved text stays English.

    This feed often has no shots. A stored shot gain of 0 is missing data,
    so the line uses the corner lead instead of saying there were no shots.
    """
    lead = metrics.get("dang_lead")
    if lead is None:
        return row.get("message") or ""
    nested = metrics.get("metrics") if isinstance(metrics.get("metrics"), dict) else {}
    shots_known = nested.get("shots_known")
    minute = row.get("minute")
    fields = {
        "league": row.get("league_name") or _tr("alerts.league_fallback"),
        "home": row.get("home_name") or "",
        "score": f"{row.get('home_goals') or 0}-{row.get('away_goals') or 0}",
        "away": row.get("away_name") or "",
        "minute": minute if minute is not None else "—",
        "lead": lead,
        "window": metrics.get("window") or 8,
    }
    if shots_known:
        return _tr("alerts.hit_msg", shots=metrics.get("shot_gain") or 0, **fields)
    corners = metrics.get("cor_lead")
    if corners is None:
        return row.get("message") or ""
    return _tr("alerts.hit_msg_corners", corners=_signed(int(corners)), **fields)


def list_alerts(limit: int = 50, unread_only: bool = False) -> list[dict]:
    limit = max(1, min(int(limit or 50), 200))
    where = "WHERE 1=1"
    if unread_only:
        where += " AND h.is_read=0"
    with db_cursor() as cur:
        cur.execute(
            f"""
            SELECT h.*, c.name AS condition_name, c.rules_json,
                   th.name AS home_name, ta.name AS away_name,
                   m.home_goals, m.away_goals, m.elapsed, m.status,
                   lh.name AS league_name
            FROM alert_hits h
            JOIN alert_conditions c ON c.id = h.condition_id
            JOIN matches m ON m.id = h.match_id
            JOIN teams th ON th.id = m.home_team_id
            JOIN teams ta ON ta.id = m.away_team_id
            LEFT JOIN leagues lh ON lh.id = m.league_id
            {where}
            ORDER BY h.created_at DESC, h.id DESC
            LIMIT %s
            """,
            (limit,),
        )
        rows = cur.fetchall()
    out = []
    for r in rows:
        metrics = r.get("metrics_json")
        if isinstance(metrics, str):
            try:
                metrics = json.loads(metrics)
            except Exception:
                metrics = {}
        name = r.get("condition_name") or ""
        try:
            rules = _parse_rules(r.get("rules_json"))
        except Exception:
            rules = {}
        title = pack_label(resolve_code(name, rules), name) or r.get("title") or name
        out.append(
            {
                "id": r["id"],
                "condition_id": r["condition_id"],
                "condition_name": name,
                "match_id": r["match_id"],
                "side": r["side"],
                "minute": r["minute"],
                "title": title,
                "message": _alert_message(r, metrics or {}),
                "metrics": metrics or {},
                "is_read": bool(r["is_read"]),
                "home_name": r["home_name"],
                "away_name": r["away_name"],
                "home_goals": r["home_goals"],
                "away_goals": r["away_goals"],
                "elapsed": r["elapsed"],
                "status": r["status"],
                "league": r["league_name"],
                "created_at": format_dt(r.get("created_at"), with_tz=True),
            }
        )
    return out


def mark_alerts_read(alert_ids: list[int] | None = None) -> int:
    with db_cursor(commit=True) as cur:
        if alert_ids:
            placeholders = ",".join(["%s"] * len(alert_ids))
            cur.execute(
                f"UPDATE alert_hits SET is_read=1 WHERE id IN ({placeholders})",
                tuple(alert_ids),
            )
        else:
            cur.execute("UPDATE alert_hits SET is_read=1 WHERE is_read=0")
        return cur.rowcount


def _parse_time_value(raw) -> str | None:
    if raw is None or raw == "":
        return None
    if isinstance(raw, time):
        return raw.strftime("%H:%M")
    text = str(raw).strip()
    if not text:
        return None
    for fmt in ("%H:%M:%S", "%H:%M"):
        try:
            return datetime.strptime(text[:8], fmt).strftime("%H:%M")
        except ValueError:
            continue
    return None


def _in_quiet_hours(settings: dict) -> bool:
    start = _parse_time_value(settings.get("quiet_start"))
    end = _parse_time_value(settings.get("quiet_end"))
    if not start or not end:
        return False
    now_t = app_now().strftime("%H:%M")
    if start <= end:
        return start <= now_t < end
    # Overnight window e.g. 23:00–07:00
    return now_t >= start or now_t < end


def _mask_secret(value: str) -> str:
    text = (value or "").strip()
    if not text:
        return ""
    if len(text) <= 4:
        return "••••"
    return "••••" + text[-4:]


def _keep_existing_secret(incoming: str, existing: str) -> bool:
    raw = (incoming or "").strip()
    if not raw:
        return True
    if raw.startswith("•") or raw.startswith("*"):
        return True
    if existing and raw == _mask_secret(existing):
        return True
    return False


def get_notify_settings(*, public: bool = False) -> dict:
    with db_cursor() as cur:
        cur.execute("SELECT * FROM notify_settings WHERE id=1")
        row = cur.fetchone() or {}

    db_token = (row.get("telegram_bot_token") or "").strip()
    db_chat = (row.get("telegram_chat_id") or "").strip()
    bot_token = db_token or Config.TELEGRAM_BOT_TOKEN
    chat_id = db_chat or Config.TELEGRAM_CHAT_ID

    # DB flag wins; if unset in DB but env has both values, treat as enabled.
    if row.get("telegram_enabled") is not None:
        enabled = bool(row.get("telegram_enabled"))
    else:
        enabled = bool(Config.TELEGRAM_BOT_TOKEN and Config.TELEGRAM_CHAT_ID)

    out = {
        "provider": "telegram",
        "telegram_bot_token": bot_token,
        "telegram_chat_id": chat_id,
        "telegram_enabled": bool(enabled),
        "has_token": bool(bot_token),
        "has_chat_id": bool(chat_id),
        "ready": bool(bot_token and chat_id and enabled),
        "quiet_start": _parse_time_value(row.get("quiet_start")),
        "quiet_end": _parse_time_value(row.get("quiet_end")),
        "global_cooldown_minutes": int(row.get("global_cooldown_minutes") or 5),
        # Legacy aliases (LINE retired)
        "line_token": "",
        "line_enabled": False,
    }
    out["quiet_now"] = _in_quiet_hours(out)
    if public:
        out["telegram_bot_token"] = _mask_secret(bot_token)
    return out


def save_notify_settings(payload: dict) -> dict:
    current = get_notify_settings()
    incoming_token = (
        payload.get("telegram_bot_token")
        or payload.get("bot_token")
        or payload.get("line_token")  # legacy field name reuse
        or ""
    )
    if _keep_existing_secret(str(incoming_token), current.get("telegram_bot_token") or ""):
        bot_token = (current.get("telegram_bot_token") or "").strip()
    else:
        bot_token = str(incoming_token).strip()
    incoming_chat = payload.get("telegram_chat_id") or payload.get("chat_id")
    if incoming_chat is None or str(incoming_chat).strip() == "":
        chat_id = (current.get("telegram_chat_id") or "").strip()
    else:
        chat_id = str(incoming_chat).strip()
    if "telegram_enabled" in payload or "line_enabled" in payload:
        enabled = 1 if payload.get("telegram_enabled", payload.get("line_enabled")) else 0
    else:
        enabled = 1 if current.get("telegram_enabled") else 0
    quiet_start = _parse_time_value(payload.get("quiet_start"))
    quiet_end = _parse_time_value(payload.get("quiet_end"))
    cooldown = max(0, min(120, int(payload.get("global_cooldown_minutes") or 5)))
    with db_cursor(commit=True) as cur:
        cur.execute(
            """
            INSERT INTO notify_settings
            (id, telegram_bot_token, telegram_chat_id, telegram_enabled,
             quiet_start, quiet_end, global_cooldown_minutes, line_enabled)
            VALUES (1, %s, %s, %s, %s, %s, %s, 0)
            ON DUPLICATE KEY UPDATE
              telegram_bot_token=VALUES(telegram_bot_token),
              telegram_chat_id=VALUES(telegram_chat_id),
              telegram_enabled=VALUES(telegram_enabled),
              quiet_start=VALUES(quiet_start),
              quiet_end=VALUES(quiet_end),
              global_cooldown_minutes=VALUES(global_cooldown_minutes),
              line_enabled=0
            """,
            (
                bot_token or None,
                chat_id or None,
                enabled,
                f"{quiet_start}:00" if quiet_start else None,
                f"{quiet_end}:00" if quiet_end else None,
                cooldown,
            ),
        )
    out = get_notify_settings()
    out["quiet_now"] = _in_quiet_hours(out)
    return out


_BLOCKED_SIGNALS = {"avoid", "home_wasteful", "away_wasteful"}


def _blocked_shape(rules: dict, analysis: dict) -> bool:
    """Guide: skip oscillating games and a push that never produces a shot."""
    if not rules.get("block_oscillating"):
        return False
    return (analysis.get("signal") or "") in _BLOCKED_SIGNALS


def _score_ok(rules: dict, side: str, home_goals: int, away_goals: int) -> bool:
    mode = rules.get("score") or "any"
    if mode == "any":
        return True
    if mode == "drawing":
        return home_goals == away_goals
    if mode == "home_leading":
        return home_goals > away_goals
    if mode == "away_leading":
        return away_goals > home_goals
    if mode == "trailing_side":
        return (side == "home" and home_goals < away_goals) or (
            side == "away" and away_goals < home_goals
        )
    if mode == "leading_side":
        return (side == "home" and home_goals > away_goals) or (
            side == "away" and away_goals > home_goals
        )
    return True


def _window_finish_ok(shots_known, shot_gain: int, on_gain: int, cor_lead: int) -> bool:
    """Chart finish: on-target, or a shot plus a corner lead. Corners stand in when shots are missing."""
    if shots_known is False:
        return cor_lead >= 1
    return on_gain >= 1 or (int(shot_gain) >= 1 and cor_lead >= 1)


def _match_condition(rules: dict, analysis: dict, home_goals: int, away_goals: int) -> dict | None:
    metrics = analysis.get("metrics") or {}
    minute = int(metrics.get("minute") or 0)
    if minute < int(rules.get("min_minute") or 0):
        return None
    if minute > int(rules.get("max_minute") or 200):
        return None
    if not _period_ok(rules, minute):
        return None
    if _blocked_shape(rules, analysis):
        return None

    # Recompute window metrics with condition window if different
    window = int(rules.get("window") or metrics.get("window") or 8)
    home_gain = int(metrics.get("home_dang_gain") or 0)
    away_gain = int(metrics.get("away_dang_gain") or 0)
    shot_home = int(metrics.get("shot_home_gain") or 0)
    shot_away = int(metrics.get("shot_away_gain") or 0)
    shot_on_h = int(metrics.get("shot_on_home_gain") or 0)
    shot_on_a = int(metrics.get("shot_on_away_gain") or 0)
    cor_h = int(metrics.get("corner_gain_home") or 0)
    cor_a = int(metrics.get("corner_gain_away") or 0)

    min_diff = int(rules.get("min_dang_gain_diff") or 0)
    min_shot = int(rules.get("min_shot_gain") or 0)
    min_on_lead = int(rules.get("min_shot_on_lead") or 0)
    min_cor_lead = int(rules.get("min_corners_lead") or 0)
    wanted = (rules.get("side") or "either").lower()

    candidates = []
    if wanted in {"home", "either"}:
        candidates.append(
            (
                "home",
                home_gain - away_gain,
                shot_home,
                shot_on_h,
                cor_h - cor_a,
            )
        )
    if wanted in {"away", "either"}:
        candidates.append(
            (
                "away",
                away_gain - home_gain,
                shot_away,
                shot_on_a,
                cor_a - cor_h,
            )
        )

    # Presets that do not set their own shot or corner floor still need a finish.
    # Same rule as the chart: on-target, or a shot plus a corner lead.
    # When the feed has no shots, a corner lead in the window is the finish.
    default_finish = min_shot <= 0 and min_on_lead <= 0 and min_cor_lead <= 0
    shots_known = metrics.get("shots_known")
    for side, dang_lead, shot_gain, on_lead, cor_lead in candidates:
        if dang_lead < min_diff:
            continue
        if shot_gain < min_shot:
            continue
        if on_lead < min_on_lead:
            continue
        if cor_lead < min_cor_lead:
            continue
        if default_finish and not _window_finish_ok(shots_known, shot_gain, on_lead, cor_lead):
            continue
        if not _score_ok(rules, side, home_goals, away_goals):
            continue
        return {
            "side": side,
            "minute": minute,
            "window": window,
            "dang_lead": dang_lead,
            "shot_gain": shot_gain,
            "on_lead": on_lead,
            "cor_lead": cor_lead,
            "metrics": metrics,
            "signal": analysis.get("signal"),
        }
    return None


def _already_signaled(cur, condition_id: int, match_id: int) -> bool:
    """True if this condition already fired on the match (any side/minute)."""
    cur.execute(
        """
        SELECT id FROM alert_hits
        WHERE condition_id=%s AND match_id=%s
        LIMIT 1
        """,
        (condition_id, match_id),
    )
    return cur.fetchone() is not None


def _in_cooldown(
    cur,
    condition_id: int,
    match_id: int,
    side: str,
    cooldown_minutes: int,
    *,
    global_cooldown: int = 0,
    signal_once: bool = False,
) -> bool:
    if signal_once and _already_signaled(cur, condition_id, match_id):
        return True
    cur.execute(
        """
        SELECT id FROM alert_hits
        WHERE condition_id=%s AND match_id=%s AND side=%s
          AND created_at >= (NOW() - INTERVAL %s MINUTE)
        LIMIT 1
        """,
        (condition_id, match_id, side, max(1, int(cooldown_minutes or 10))),
    )
    if cur.fetchone():
        return True
    # Global per-match cooldown across all conditions (spam guard)
    if global_cooldown and global_cooldown > 0:
        cur.execute(
            """
            SELECT id FROM alert_hits
            WHERE match_id=%s AND side=%s
              AND created_at >= (NOW() - INTERVAL %s MINUTE)
            LIMIT 1
            """,
            (match_id, side, int(global_cooldown)),
        )
        if cur.fetchone():
            return True
    return False


def _send_telegram(bot_token: str, chat_id: str, message: str) -> bool:
    """Send a text message via Telegram Bot API."""
    token = (bot_token or "").strip()
    chat = str(chat_id or "").strip()
    if not token or not chat:
        return False
    try:
        resp = requests.post(
            f"https://api.telegram.org/bot{token}/sendMessage",
            json={
                "chat_id": chat,
                "text": message[:3500],
                "disable_web_page_preview": True,
            },
            timeout=15,
        )
        if resp.status_code != 200:
            return False
        data = resp.json() if resp.content else {}
        return bool(data.get("ok"))
    except Exception:
        return False


def send_telegram_test(message: str | None = None) -> dict:
    """Send a test Telegram message using saved/env settings."""
    notify = get_notify_settings()
    token = notify.get("telegram_bot_token") or ""
    chat_id = notify.get("telegram_chat_id") or ""
    if not token or not chat_id:
        return {
            "ok": False,
            "error": _tr("cond.tg.missing"),
        }
    text = message or _tr("cond.tg.ok_msg")
    ok = _send_telegram(token, chat_id, text)
    return {
        "ok": ok,
        "error": None if ok else _tr("cond.tg.send_fail"),
        "chat_id": chat_id,
    }


def _snap_at_or_before(snaps: list[dict], minute: int) -> dict:
    """Last snapshot at or before minute. The list is ordered by minute."""
    lo = 0
    hi = len(snaps) - 1
    best = snaps[0]
    while lo <= hi:
        mid = (lo + hi) // 2
        if snaps[mid]["minute"] <= minute:
            best = snaps[mid]
            lo = mid + 1
        else:
            hi = mid - 1
    return best


def build_window_analysis(
    snapshots: list[dict], elapsed: int, window: int, base_analysis: dict | None = None
) -> dict:
    """Build analysis at a specific minute using only snapshots up to that point.

    Important for historical scans / forward-test parity: do not use the final
    snapshot when ``elapsed`` is earlier in the match.
    """
    snaps_all = sorted(snapshots or [], key=lambda s: int(s.get("minute") or 0))
    if not snaps_all:
        return {"signal": "wait", "metrics": {}}

    last_available = int(snaps_all[-1].get("minute") or 0)
    target = int(elapsed or 0)
    if target <= 0:
        target = last_available
    # Live clocks can briefly lead the last stored minute — clamp to data.
    if target > last_available:
        target = last_available

    snaps = [s for s in snaps_all if int(s.get("minute") or 0) <= target]
    if not snaps:
        snaps = [snaps_all[0]]
        target = int(snaps[0].get("minute") or 0)

    analysis = base_analysis or analyze_match(snaps, target)
    last = snaps[-1]
    past = _snap_at_or_before(snaps, max(0, target - window))

    def _gain(key: str) -> int:
        try:
            return int(last.get(key) or 0) - int(past.get(key) or 0)
        except (TypeError, ValueError):
            return 0

    return {
        **analysis,
        "metrics": {
            **(analysis.get("metrics") or {}),
            "minute": target,
            "window": window,
            "home_dang_gain": _gain("dang_attacks_home"),
            "away_dang_gain": _gain("dang_attacks_away"),
            "shot_home_gain": _gain("shot_on_home") + _gain("shot_off_home"),
            "shot_away_gain": _gain("shot_on_away") + _gain("shot_off_away"),
            "shot_on_home_gain": _gain("shot_on_home"),
            "shot_on_away_gain": _gain("shot_on_away"),
            "corner_gain_home": _gain("corners_home"),
            "corner_gain_away": _gain("corners_away"),
            "shot_on_home": int(last.get("shot_on_home") or 0),
            "shot_on_away": int(last.get("shot_on_away") or 0),
            "corners_home": int(last.get("corners_home") or 0),
            "corners_away": int(last.get("corners_away") or 0),
            "dang_home": int(last.get("dang_attacks_home") or 0),
            "dang_away": int(last.get("dang_attacks_away") or 0),
            "diff_now": int(last.get("dang_attacks_home") or 0) - int(last.get("dang_attacks_away") or 0),
            "home_goals_at": last.get("home_goals"),
            "away_goals_at": last.get("away_goals"),
        },
    }


def count_unread_alerts() -> int:
    with db_cursor() as cur:
        cur.execute("SELECT COUNT(*) AS c FROM alert_hits WHERE is_read=0")
        return int((cur.fetchone() or {}).get("c") or 0)


def _short_condition_label(name: str, rules: dict | None = None) -> str:
    """Compact chart badge — Soccer789 code when available (HP, AP, OW…)."""
    return short_label(name, rules)


def scan_condition_triggers(
    snapshots: list[dict],
    *,
    enabled_only: bool = False,
) -> list[dict]:
    """Scan snapshot timeline and return first trigger per condition (concise).

    Used for match chart markers — not the live alert pipeline.
    """
    snaps = sorted(snapshots or [], key=lambda s: int(s.get("minute") or 0))
    if len(snaps) < 3:
        return []

    conditions = list_conditions(with_hits=False)
    if enabled_only:
        conditions = [c for c in conditions if c.get("is_enabled")]
    if not conditions:
        return []

    # One shape read per minute, then a cheap gain overlay per window.
    analysis_cache: dict[tuple[int, int], dict] = {}
    base_by_minute: dict[int, dict] = {}
    out: list[dict] = []

    for cond in conditions:
        rules = _parse_rules(cond.get("rules") or {})
        window = int(rules.get("window") or 8)
        min_m = int(rules.get("min_minute") or 0)
        max_m = int(rules.get("max_minute") or 200)
        cooldown = max(1, int(cond.get("cooldown_minutes") or 10))
        once = _signal_once(rules)
        last_hit = -999
        hits_for_cond = 0

        for snap in snaps:
            minute = int(snap.get("minute") or 0)
            if minute < min_m or minute > max_m:
                continue
            if not _period_ok(rules, minute):
                continue
            if once and hits_for_cond >= 1:
                break
            if (not once) and minute - last_hit < cooldown:
                continue
            key = (minute, window)
            if key not in analysis_cache:
                base = base_by_minute.get(minute)
                if base is None:
                    base = analyze_match(snaps, minute)
                    base_by_minute[minute] = base
                analysis_cache[key] = build_window_analysis(snaps, minute, window, base)
            hit = _match_condition(
                rules,
                analysis_cache[key],
                int(snap.get("home_goals") or 0),
                int(snap.get("away_goals") or 0),
            )
            if not hit:
                continue
            name = cond.get("name") or f"#{cond.get('id')}"
            out.append(
                {
                    "condition_id": cond.get("id"),
                    "name": pack_label(resolve_code(name, rules), name),
                    "label": _short_condition_label(name, rules),
                    "minute": minute,
                    "side": hit.get("side") or "home",
                    "dang_lead": hit.get("dang_lead"),
                    "shot_gain": hit.get("shot_gain"),
                    "enabled": bool(cond.get("is_enabled")),
                }
            )
            last_hit = minute
            hits_for_cond += 1
            if once:
                break
            # Cap multi markers so charts stay readable
            if hits_for_cond >= 3:
                break

    out.sort(key=lambda r: (r["minute"], r.get("condition_id") or 0))
    return out


def _near_match_condition(
    rules: dict, analysis: dict, home_goals: int, away_goals: int
) -> dict | None:
    """Softer probe: close to firing (for Live Board 'approaching' zone)."""
    hard = _match_condition(rules, analysis, home_goals, away_goals)
    if hard:
        return {**hard, "status": "hit"}

    metrics = analysis.get("metrics") or {}
    minute = int(metrics.get("minute") or 0)
    if minute < int(rules.get("min_minute") or 0):
        return None
    if minute > int(rules.get("max_minute") or 200):
        return None
    if not _period_ok(rules, minute):
        return None
    if _blocked_shape(rules, analysis):
        return None

    home_gain = int(metrics.get("home_dang_gain") or 0)
    away_gain = int(metrics.get("away_dang_gain") or 0)
    shot_home = int(metrics.get("shot_home_gain") or 0)
    shot_away = int(metrics.get("shot_away_gain") or 0)
    on_h = int(metrics.get("shot_on_home_gain") or 0)
    on_a = int(metrics.get("shot_on_away_gain") or 0)
    cor_h = int(metrics.get("corner_gain_home") or 0)
    cor_a = int(metrics.get("corner_gain_away") or 0)
    min_diff = int(rules.get("min_dang_gain_diff") or 0)
    min_shot = int(rules.get("min_shot_gain") or 0)
    min_on_lead = int(rules.get("min_shot_on_lead") or 0)
    min_cor_lead = int(rules.get("min_corners_lead") or 0)
    wanted = (rules.get("side") or "either").lower()
    default_finish = min_shot <= 0 and min_on_lead <= 0 and min_cor_lead <= 0
    shots_known = metrics.get("shots_known")

    candidates = []
    if wanted in {"home", "either"}:
        candidates.append(("home", home_gain - away_gain, shot_home, on_h, cor_h - cor_a))
    if wanted in {"away", "either"}:
        candidates.append(("away", away_gain - home_gain, shot_away, on_a, cor_a - cor_h))

    # Approaching: ≥70% of DA lead and shots within 1 of threshold
    need_da = max(1, int(round(min_diff * 0.7))) if min_diff else 1
    need_sh = max(0, min_shot - 1)
    for side, dang_lead, shot_gain, on_gain, cor_lead in candidates:
        if dang_lead < need_da:
            continue
        if shot_gain < need_sh:
            continue
        if default_finish and not _window_finish_ok(shots_known, shot_gain, on_gain, cor_lead):
            continue
        if not _score_ok(rules, side, home_goals, away_goals):
            continue
        return {
            "side": side,
            "minute": minute,
            "window": int(rules.get("window") or metrics.get("window") or 8),
            "dang_lead": dang_lead,
            "shot_gain": shot_gain,
            "status": "near",
            "progress": min(
                99,
                int(round(100 * dang_lead / max(1, min_diff or need_da))),
            ),
        }
    return None


def probe_match_conditions(snapshots: list[dict], conditions: list[dict] | None = None) -> list[dict]:
    """Current hit/near status for enabled conditions on one match."""
    snaps = sorted(snapshots or [], key=lambda s: int(s.get("minute") or 0))
    if len(snaps) < 3:
        return []
    conds = conditions if conditions is not None else [
        c for c in list_conditions(with_hits=False) if c.get("is_enabled")
    ]
    if not conds:
        return []

    last = snaps[-1]
    minute = int(last.get("minute") or 0)
    home_g = int(last.get("home_goals") or 0)
    away_g = int(last.get("away_goals") or 0)
    analysis_cache: dict[int, dict] = {}
    hits: list[dict] = []
    base = analyze_match(snaps, minute)

    for cond in conds:
        rules = dict(cond.get("rules") or {})
        window = int(rules.get("window") or 8)
        if window not in analysis_cache:
            analysis_cache[window] = build_window_analysis(snaps, minute, window, base)
        probe = _near_match_condition(rules, analysis_cache[window], home_g, away_g)
        if not probe:
            continue
        name = cond.get("name") or f"#{cond.get('id')}"
        hits.append(
            {
                "condition_id": cond.get("id"),
                "name": pack_label(resolve_code(name, rules), name),
                "label": _short_condition_label(name, rules),
                "status": probe.get("status") or "near",
                "side": probe.get("side") or "home",
                "minute": probe.get("minute") or minute,
                "dang_lead": probe.get("dang_lead"),
                "shot_gain": probe.get("shot_gain"),
                "progress": probe.get("progress")
                if probe.get("status") == "near"
                else 100,
            }
        )

    hits.sort(
        key=lambda h: (
            0 if h["status"] == "hit" else 1,
            -(h.get("dang_lead") or 0),
            h.get("condition_id") or 0,
        )
    )
    return hits


def live_condition_zone(matches: list[dict] | None = None) -> dict:
    """Board of live matches currently hitting or approaching conditions.

    Pass the live-board rows to skip a second match query.
    """
    ensure_condition_tables()
    conditions = [c for c in list_conditions(with_hits=False) if c.get("is_enabled")]
    if not conditions:
        return {"count": 0, "hits": 0, "near": 0, "items": []}

    snaps_by_match: dict[int, list[dict]] = {}
    with db_cursor() as cur:
        if matches is None:
            cur.execute(
                """
                SELECT m.id, m.elapsed, m.home_goals, m.away_goals, m.status,
                       m.api_fixture_id,
                       th.name AS home_name, ta.name AS away_name,
                       lh.name AS league_name, lh.country AS league_country
                FROM matches m
                JOIN teams th ON th.id = m.home_team_id
                JOIN teams ta ON ta.id = m.away_team_id
                LEFT JOIN leagues lh ON lh.id = m.league_id
                WHERE m.status IN ('LIVE','1H','2H','HT','ET','BT','P','INT')
                  AND m.is_demo=0
                ORDER BY m.elapsed DESC, m.id DESC
                """
            )
            matches = cur.fetchall()
        else:
            matches = [
                {
                    "id": m.get("id"),
                    "elapsed": m.get("elapsed") or 0,
                    "home_goals": m.get("home_goals") or 0,
                    "away_goals": m.get("away_goals") or 0,
                    "status": m.get("status"),
                    "api_fixture_id": m.get("api_fixture_id"),
                    "home_name": m.get("home_name"),
                    "away_name": m.get("away_name"),
                    "league_name": m.get("league_name") or m.get("league"),
                    "league_country": m.get("league_country") or m.get("country"),
                }
                for m in matches
                if m.get("id") and not m.get("is_demo")
            ]
        if not matches:
            return {"count": 0, "hits": 0, "near": 0, "items": []}

        match_ids = [m["id"] for m in matches]
        placeholders = ",".join(["%s"] * len(match_ids))
        # Oscillation looks back ~24 minutes. The rest of the match is unused here.
        cur.execute(
            f"""
            SELECT s.match_id, s.minute,
                   s.dang_attacks_home, s.dang_attacks_away,
                   s.shot_on_home, s.shot_on_away,
                   s.shot_off_home, s.shot_off_away,
                   s.corners_home, s.corners_away,
                   s.home_goals, s.away_goals,
                   s.possession_home, s.possession_away
            FROM match_snapshots s
            JOIN (
                SELECT match_id, MAX(minute) AS max_minute
                FROM match_snapshots
                WHERE match_id IN ({placeholders})
                GROUP BY match_id
            ) mx ON mx.match_id = s.match_id
            WHERE s.match_id IN ({placeholders})
              AND s.minute >= GREATEST(0, mx.max_minute - 36)
            ORDER BY s.match_id ASC, s.minute ASC
            """,
            (*match_ids, *match_ids),
        )
        for row in cur.fetchall():
            snaps_by_match.setdefault(row["match_id"], []).append(row)

    items: list[dict] = []
    for match in matches:
        probes = probe_match_conditions(
            snaps_by_match.get(match["id"]) or [], conditions
        )
        if not probes:
            continue
        best = probes[0]
        items.append(
            {
                "id": match["id"],
                "api_fixture_id": match.get("api_fixture_id"),
                "status": match.get("status"),
                "elapsed": match.get("elapsed") or 0,
                "home_name": match.get("home_name"),
                "away_name": match.get("away_name"),
                "home_goals": match.get("home_goals") or 0,
                "away_goals": match.get("away_goals") or 0,
                "league": match.get("league_name"),
                "country": match.get("league_country"),
                "zone": best["status"],
                "side": best["side"],
                "condition": best,
                "conditions": probes[:4],
                "condition_count": len(probes),
            }
        )

    items.sort(
        key=lambda x: (
            0 if x["zone"] == "hit" else 1,
            -(x.get("condition", {}).get("dang_lead") or 0),
            -(x.get("elapsed") or 0),
        )
    )
    hits_n = sum(1 for x in items if x["zone"] == "hit")
    near_n = sum(1 for x in items if x["zone"] == "near")
    return {
        "count": len(items),
        "hits": hits_n,
        "near": near_n,
        "items": items,
    }


def evaluate_live_conditions() -> dict:
    """Evaluate enabled conditions against current live matches."""
    ensure_condition_tables()
    conditions = [c for c in list_conditions(with_hits=False) if c["is_enabled"]]
    if not conditions:
        return {"checked": 0, "hits": 0}

    with db_cursor() as cur:
        cur.execute(
            """
            SELECT m.id, m.elapsed, m.home_goals, m.away_goals, m.status,
                   th.name AS home_name, ta.name AS away_name,
                   lh.name AS league_name
            FROM matches m
            JOIN teams th ON th.id = m.home_team_id
            JOIN teams ta ON ta.id = m.away_team_id
            LEFT JOIN leagues lh ON lh.id = m.league_id
            WHERE m.status IN ('LIVE','1H','2H','HT','ET','BT','P','INT')
              AND m.is_demo=0
            ORDER BY m.elapsed DESC
            """
        )
        matches = cur.fetchall()

    notify = get_notify_settings()
    notify["quiet_now"] = _in_quiet_hours(notify)
    global_cd = int(notify.get("global_cooldown_minutes") or 0)
    new_hits = 0
    checked = 0
    skipped_quiet = 0

    # One query for all snapshots instead of one connection per match
    snaps_by_match: dict[int, list[dict]] = {}
    match_ids = [m["id"] for m in matches]
    if match_ids:
        placeholders = ",".join(["%s"] * len(match_ids))
        with db_cursor() as cur:
            cur.execute(
                f"""
                SELECT * FROM match_snapshots
                WHERE match_id IN ({placeholders})
                ORDER BY match_id ASC, minute ASC, id ASC
                """,
                match_ids,
            )
            for row in cur.fetchall():
                snaps_by_match.setdefault(row["match_id"], []).append(row)

    for match in matches:
        snapshots = snaps_by_match.get(match["id"]) or []
        if not snapshots:
            continue

        minutes = sorted({int(s.get("minute") or 0) for s in snapshots})
        elapsed = int(match.get("elapsed") or 0)
        if elapsed <= 0 and minutes:
            elapsed = minutes[-1]
        analysis_cache: dict[tuple[int, int], dict] = {}

        for cond in conditions:
            checked += 1
            rules = dict(cond["rules"])
            window = int(rules.get("window") or 8)
            min_m = int(rules.get("min_minute") or 0)
            max_m = int(rules.get("max_minute") or 200)
            lookback = max(window, 12)
            start_m = max(min_m, elapsed - lookback)
            probe = [m for m in minutes if start_m <= m <= min(elapsed, max_m)]
            if not probe:
                continue

            hit = None
            for minute in probe:
                key = (window, minute)
                if key not in analysis_cache:
                    analysis_cache[key] = build_window_analysis(
                        snapshots, minute, window, None
                    )
                snap = next(
                    (
                        s
                        for s in reversed(snapshots)
                        if int(s.get("minute") or 0) <= minute
                    ),
                    snapshots[-1],
                )
                hit = _match_condition(
                    rules,
                    analysis_cache[key],
                    int(snap.get("home_goals") if snap.get("home_goals") is not None else match["home_goals"] or 0),
                    int(snap.get("away_goals") if snap.get("away_goals") is not None else match["away_goals"] or 0),
                )
                if hit:
                    break
            if not hit:
                continue

            side = hit["side"]
            with db_cursor(commit=True) as cur:
                if _in_cooldown(
                    cur,
                    cond["id"],
                    match["id"],
                    side,
                    cond["cooldown_minutes"],
                    global_cooldown=global_cd,
                    signal_once=_signal_once(rules),
                ):
                    continue
                title = f"{cond['name']} · {side.upper()}"
                message = (
                    f"{match.get('league_name') or 'League'} | "
                    f"{match['home_name']} {match['home_goals']}-{match['away_goals']} {match['away_name']} "
                    f"@{hit['minute']}' | D.Att lead +{hit['dang_lead']} / shots +{hit['shot_gain']} "
                    f"(window {hit['window']}m)"
                )
                try:
                    cur.execute(
                        """
                        INSERT INTO alert_hits
                        (condition_id, match_id, side, minute, title, message, metrics_json)
                        VALUES (%s,%s,%s,%s,%s,%s,%s)
                        """,
                        (
                            cond["id"],
                            match["id"],
                            side,
                            hit["minute"],
                            title[:200],
                            message[:500],
                            json.dumps(hit, ensure_ascii=False),
                        ),
                    )
                except Exception:
                    # unique dedupe collision
                    continue
                hit_id = cur.lastrowid
                new_hits += 1

                want_tg = (
                    cond.get("notify_line")
                    and notify.get("telegram_enabled")
                    and notify.get("telegram_bot_token")
                    and notify.get("telegram_chat_id")
                )
                if want_tg and notify.get("quiet_now"):
                    skipped_quiet += 1
                elif want_tg:
                    ok = _send_telegram(
                        notify["telegram_bot_token"],
                        notify["telegram_chat_id"],
                        (
                            "⚽ Que789 Alert\n"
                            f"{title}\n"
                            f"{message}\n"
                            f"/match/{match['id']}"
                        ),
                    )
                    if ok:
                        cur.execute(
                            "UPDATE alert_hits SET notified_line=1 WHERE id=%s",
                            (hit_id,),
                        )

    return {
        "checked": checked,
        "hits": new_hits,
        "matches": len(matches),
        "quiet_skipped": skipped_quiet,
        "quiet_now": bool(notify.get("quiet_now")),
    }
