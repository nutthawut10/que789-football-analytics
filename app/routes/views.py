from flask import Blueprint, Response, render_template, request

from app.config import Config
from app.db import db_cursor

views_bp = Blueprint("views", __name__)


def _public_base() -> str:
    host = request.host or "789.nutthawut.dev"
    scheme = "https" if host == "789.nutthawut.dev" or request.headers.get("X-Forwarded-Proto") == "https" else request.scheme
    return f"{scheme}://{host}"


@views_bp.get("/")
def index():
    return render_template("index.html", mode=Config.data_source())


@views_bp.get("/history")
def history_page():
    return render_template("history.html", mode=Config.data_source())


@views_bp.get("/conditions")
def conditions_page():
    return render_template("conditions.html", mode=Config.data_source())


@views_bp.get("/guide")
def guide_page():
    return render_template("guide.html", mode=Config.data_source())


@views_bp.get("/alerts")
def alerts_page():
    return render_template("alerts.html", mode=Config.data_source())


@views_bp.get("/match/<int:match_id>")
def match_page(match_id: int):
    return render_template("match.html", match_id=match_id, mode=Config.data_source())


@views_bp.get("/compare")
def compare_page():
    a = request.args.get("a", type=int)
    b = request.args.get("b", type=int)
    return render_template(
        "compare.html",
        mode=Config.data_source(),
        match_a=a,
        match_b=b,
    )


@views_bp.get("/status")
def status_page():
    return render_template("status.html", mode=Config.data_source())


@views_bp.get("/robots.txt")
def robots_txt():
    base = _public_base()
    body = f"""User-agent: *
Allow: /
Disallow: /api/notify/
Disallow: /api/demo/

# AI / LLM Crawlers
User-agent: GPTBot
Allow: /

User-agent: ChatGPT-User
Allow: /

User-agent: OAI-SearchBot
Allow: /

User-agent: ClaudeBot
Allow: /

User-agent: anthropic-ai
Allow: /

User-agent: PerplexityBot
Allow: /

User-agent: Google-Extended
Allow: /

User-agent: Applebot-Extended
Allow: /

Sitemap: {base}/sitemap.xml
LLMs: {base}/llms.txt
"""
    return Response(body, mimetype="text/plain; charset=utf-8")


@views_bp.get("/sitemap.xml")
def sitemap_xml():
    base = _public_base()
    static_paths = [
        ("/", "always", "1.0"),
        ("/history", "hourly", "0.8"),
        ("/conditions", "daily", "0.8"),
        ("/alerts", "hourly", "0.8"),
        ("/guide", "weekly", "0.7"),
        ("/llms.txt", "daily", "0.6"),
        ("/llms-full.txt", "daily", "0.5"),
    ]
    urls = []
    for path, freq, prio in static_paths:
        urls.append(
            f"  <url><loc>{base}{path}</loc><changefreq>{freq}</changefreq><priority>{prio}</priority></url>"
        )
    try:
        with db_cursor() as cur:
            cur.execute(
                """
                SELECT id, DATE_FORMAT(COALESCE(last_synced_at, updated_at, created_at), '%%Y-%%m-%%d') AS d
                FROM matches
                WHERE is_demo=0
                ORDER BY id DESC
                LIMIT 100
                """
            )
            for row in cur.fetchall():
                d = row.get("d")
                lastmod = f"<lastmod>{d}</lastmod>" if d else ""
                urls.append(
                    f"  <url><loc>{base}/match/{row['id']}</loc>{lastmod}<changefreq>hourly</changefreq><priority>0.6</priority></url>"
                )
    except Exception:
        pass
    xml = (
        '<?xml version="1.0" encoding="UTF-8"?>\n'
        '<urlset xmlns="http://www.sitemaps.org/schemas/sitemap/0.9">\n'
        + "\n".join(urls)
        + "\n</urlset>\n"
    )
    return Response(xml, mimetype="application/xml; charset=utf-8")


@views_bp.get("/llms.txt")
def llms_txt():
    base = _public_base()
    md = f"""# Que789 — Live Football Analytics

> Real-time football momentum, Dangerous Attacks, Corners, and betting line analytics inspired by Soccer789 and powered by TotalCorner data. Available in English and Thai.

## Core Pages
- [Live Score Board]({base}/): Real-time ongoing matches, Dangerous Attacks momentum bar, Corners, Handicap, Total Goals (O/U), Corner Lines, and upcoming fixtures.
- [Match History]({base}/history): Archived finished matches with minute-by-minute snapshots for chart replay.
- [Conditions Builder]({base}/conditions): Custom Soccer789-style alert rules (Dangerous Attacks diff, Corners lead, minute range, score state) with Telegram notifications.
- [Alerts Lab & Forward Test]({base}/alerts): Evaluate win rates and signal ledgers against real finished match snapshots.
- [Strategy & Condition Guide]({base}/guide): Documentation for reading Dangerous Attacks charts (Home +, Away -, Diff, 15' warmup rule, 5–10' window).

## Public JSON APIs
- `GET {base}/api/health`: System status, timezone, and latest sync info.
- `GET {base}/api/matches/live`: Live matches with latest Dangerous Attacks, Corners, and TotalCorner odds lines.
- `GET {base}/api/matches/upcoming`: Upcoming today fixtures with pre-match Handicap, O/U, and Corner Lines.
- `GET {base}/api/matches/history`: Paginated finished matches.
- `GET {base}/api/matches/<id>`: Full minute-by-minute chart series, events, and analysis for a match.
- `GET {base}/api/conditions`: Active alert conditions and presets.

## Extended Documentation
- [Full LLM Reference]({base}/llms-full.txt): Detailed methodology, condition preset definitions, and API response notes.
"""
    return Response(md, mimetype="text/markdown; charset=utf-8")


@views_bp.get("/llms-full.txt")
def llms_full_txt():
    base = _public_base()
    from app.services.soccer789_pack import SOCCER789_PACK

    preset_lines = "\n".join(
        f"- **{p['code']} · {p['name']}**: {p['description']}" for p in SOCCER789_PACK
    )
    md = f"""# Que789 — Full AI & LLM Reference

Site: {base}
Languages: English (`?lang=en`), Thai (`?lang=th`)
Data Source: TotalCorner (`/match/today`) synced via MySQL (`db_soccer`)

## Methodology (Soccer789 + TotalCorner)
1. **Chart Axes**: Home Dangerous Attacks plot on the positive (+) axis; Away Dangerous Attacks plot on the negative (−) axis; the dashed `Diff` line tracks `Home − Away`.
2. **15-Minute Warmup Rule**: Minutes `0–15'` are treated as the settling period before flagging directional pressure signals.
3. **5–10 Minute Momentum Window**: Clear dominance requires a Dangerous Attacks Diff gain of `>= 5` within a 5–10 minute window.
4. **Confirmation Metrics**: Corners (`corners_home`, `corners_away`) and TotalCorner lines (`Handicap`, `Total Goals O/U`, `Corner Line`) confirm pressure.
5. **Big-Lead Caution**: When goal difference is `>= 3`, late desperation attacks by the trailing team are discounted.

## Built-in Condition Presets
{preset_lines}

## Public Endpoints
- `GET {base}/api/health`
- `GET {base}/api/matches/live`
- `GET {base}/api/matches/upcoming?limit=36`
- `GET {base}/api/matches/history?limit=24&offset=0`
- `GET {base}/api/matches/<match_id>`
- `GET {base}/api/conditions`
- `POST {base}/api/forward-test` (JSON body: `{{"condition_id": null, "limit_matches": 80}}`)
"""
    return Response(md, mimetype="text/markdown; charset=utf-8")
