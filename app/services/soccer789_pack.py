"""Soccer789-style condition pack + short codes (HP, AP, OW…).

Codes are shown on charts / zone / lists for a compact Soccer789 feel.
Guide text is bilingual (EN default, TH optional); use localize_guide() for API/UI.
"""

from __future__ import annotations

from typing import Any

from app.i18n import DEFAULT_LANG, get_locale, normalize_lang


def _base(**rules: Any) -> dict:
    return {
        "min_minute": 15,
        "max_minute": 85,
        "window": 8,
        "side": "either",
        "min_dang_gain_diff": 5,
        "min_shot_gain": 0,
        "min_shot_on_lead": 0,
        "min_corners_lead": 0,
        "score": "any",
        "period": "full",
        "signal_mode": "once",
        "block_oscillating": True,
        **rules,
    }


def _item(
    code: str,
    name: str,
    description: str,
    rules: dict,
    *,
    cooldown: int = 10,
    aliases: list[str] | None = None,
    default_enabled: bool = False,
) -> dict:
    r = _base(**rules)
    r["code"] = code
    return {
        "code": code,
        "name": name,
        "description": description,
        "cooldown_minutes": cooldown,
        "rules": r,
        "aliases": aliases or [],
        "default_enabled": default_enabled,
    }


# Canonical Soccer789 pack — short code like chart badges (HP 64')
# Descriptions are English (DB default / source of truth).
SOCCER789_PACK: list[dict] = [
    _item(
        "HP",
        "Home Press",
        "S789 · Home DA lead ≥5 in 8 min · finish in the window · Ticker 1x",
        {"side": "home", "signal_mode": "once"},
        aliases=[
            "Home Press (Soccer789)",
            "S789 Home Press · Ticker 1x",
            "S789 Home Press – Ticker 1x",
        ],
        default_enabled=True,
    ),
    _item(
        "AP",
        "Away Press",
        "S789 · Away DA lead ≥5 in 8 min · finish in the window · Ticker 1x",
        {"side": "away", "signal_mode": "once"},
        aliases=[
            "Away Press (Soccer789)",
            "S789 Away Press · Ticker 1x",
            "S789 Away Press – Ticker 1x",
        ],
        default_enabled=True,
    ),
    _item(
        "HPm",
        "Home Press Multi",
        "S789 · Home press · Ticker multi (cooldown)",
        {"side": "home", "signal_mode": "multi"},
        aliases=["S789 Home Press · Ticker Multi", "S789 Home Press – Ticker Multi"],
        cooldown=10,
    ),
    _item(
        "APm",
        "Away Press Multi",
        "S789 · Away press · Ticker multi (cooldown)",
        {"side": "away", "signal_mode": "multi"},
        aliases=["S789 Away Press · Ticker Multi", "S789 Away Press – Ticker Multi"],
        cooldown=10,
    ),
    _item(
        "OW",
        "One-way",
        "S789 · One-way quality attack · DA≥7 + corners lead≥1",
        {
            "side": "either",
            "signal_mode": "once",
            "min_dang_gain_diff": 7,
            "min_shot_gain": 0,
            "min_shot_on_lead": 0,
            "min_corners_lead": 1,
        },
        aliases=["One-way Shots Hot", "S789 One-way Quality"],
        default_enabled=True,
    ),
    _item(
        "DB",
        "Draw Break",
        "S789 · Drawing score then one side presses hard · Next Goal",
        {"side": "either", "signal_mode": "once", "score": "drawing"},
        aliases=["Drawing Pressure", "S789 Draw Break"],
        default_enabled=True,
    ),
    _item(
        "LH",
        "Late Home",
        "S789 · 2H 60–85' · Home surge window 10 min",
        {
            "side": "home",
            "signal_mode": "once",
            "period": "2h",
            "min_minute": 60,
            "max_minute": 85,
            "window": 10,
        },
        aliases=["Late Home Surge", "S789 Late Home Wave"],
        default_enabled=True,
    ),
    _item(
        "HR",
        "Home Rescue",
        "S789 · Home trailing but presses hard (DA≥6 + corners≥1) · comeback",
        {
            "side": "home",
            "signal_mode": "once",
            "score": "trailing_side",
            "min_dang_gain_diff": 6,
            "min_shot_gain": 0,
            "min_corners_lead": 1,
        },
        aliases=["Trailing Home Comeback", "S789 Home Trail Rescue"],
        default_enabled=True,
    ),
    _item(
        "CS",
        "Corner Storm",
        "S789 · DA≥5 + corners lead≥2 · set-piece pressure",
        {
            "side": "either",
            "signal_mode": "once",
            "min_shot_gain": 0,
            "min_corners_lead": 2,
        },
        aliases=["Corners + DA Combo", "S789 Corner Storm"],
        default_enabled=True,
    ),
    _item(
        "H1",
        "1H Home",
        "S789 · 1H only 15–45' · Home DA≥5 pressure to read the 1H game shape",
        {
            "side": "home",
            "signal_mode": "once",
            "period": "1h",
            "min_minute": 15,
            "max_minute": 45,
        },
        aliases=["S789 1H Home Probe"],
        default_enabled=True,
    ),
    _item(
        "A1",
        "1H Away",
        "S789 · 1H only 15–45' · Away DA≥5 pressure to read the 1H game shape",
        {
            "side": "away",
            "signal_mode": "once",
            "period": "1h",
            "min_minute": 15,
            "max_minute": 45,
        },
        aliases=[],
        default_enabled=True,
    ),
    _item(
        "G1",
        "1H Goal Hunt",
        "TotalCorner · 1H 20–42' drawing · DA≥6 + corners≥1 · hunt 1H goal",
        {
            "side": "either",
            "signal_mode": "once",
            "period": "1h",
            "score": "drawing",
            "min_minute": 20,
            "max_minute": 42,
            "window": 8,
            "min_dang_gain_diff": 6,
            "min_corners_lead": 1,
        },
        aliases=[],
        default_enabled=True,
    ),
    _item(
        "LA",
        "Late Away",
        "S789 · 2H 60–85' · Away surge window 10 min (DA≥5)",
        {
            "side": "away",
            "signal_mode": "once",
            "period": "2h",
            "min_minute": 60,
            "max_minute": 85,
            "window": 10,
        },
        aliases=[],
        default_enabled=True,
    ),
    _item(
        "AR",
        "Away Rescue",
        "S789 · Away trailing but presses hard (DA≥6 + corners≥1) · comeback",
        {
            "side": "away",
            "signal_mode": "once",
            "score": "trailing_side",
            "min_dang_gain_diff": 6,
            "min_corners_lead": 1,
        },
        aliases=[],
        default_enabled=True,
    ),
    _item(
        "LC",
        "Late Corner Rush",
        "TotalCorner · 70–88' · DA≥5 + corners lead≥2 · late goal/corner wave",
        {
            "side": "either",
            "signal_mode": "once",
            "period": "2h",
            "min_minute": 70,
            "max_minute": 88,
            "window": 8,
            "min_dang_gain_diff": 5,
            "min_corners_lead": 2,
        },
        aliases=[],
        default_enabled=True,
    ),
]

CODE_BY_NAME: dict[str, str] = {}
for _p in SOCCER789_PACK:
    CODE_BY_NAME[_p["name"]] = _p["code"]
    for _a in _p["aliases"]:
        CODE_BY_NAME[_a] = _p["code"]

# Short names for lists and chips. The stored condition name stays English.
LABEL_BY_CODE: dict[str, dict[str, str]] = {
    "HP": {"en": "Home Press", "th": "เจ้าบ้านกด"},
    "AP": {"en": "Away Press", "th": "ทีมเยือนกด"},
    "HPm": {"en": "Home Press Multi", "th": "เจ้าบ้านกดซ้ำ"},
    "APm": {"en": "Away Press Multi", "th": "ทีมเยือนกดซ้ำ"},
    "OW": {"en": "One-way", "th": "บุกทางเดียว"},
    "DB": {"en": "Draw Break", "th": "เจาะตอนเสมอ"},
    "LH": {"en": "Late Home", "th": "เจ้าบ้านท้ายเกม"},
    "HR": {"en": "Home Rescue", "th": "เจ้าบ้านไล่ตาม"},
    "CS": {"en": "Corner Storm", "th": "มุมถล่ม"},
    "H1": {"en": "1H Home", "th": "ครึ่งแรกเจ้าบ้าน"},
    "A1": {"en": "1H Away", "th": "ครึ่งแรกทีมเยือน"},
    "G1": {"en": "1H Goal Hunt", "th": "ล่าประตูครึ่งแรก"},
    "LA": {"en": "Late Away", "th": "ทีมเยือนท้ายเกม"},
    "AR": {"en": "Away Rescue", "th": "ทีมเยือนไล่ตาม"},
    "LC": {"en": "Late Corner Rush", "th": "มุมท้ายเกม"},
}

# Bilingual guides — EN is source of truth; TH optional via localize_guide().
GUIDES_BY_CODE: dict[str, dict[str, Any]] = {
    "HP": {
        "tag": "S789 · HP",
        "risk": "medium",
        "summary": {
            "en": "Home DA lead ≥5 in 8 min, with a finish in that window · Ticker 1x",
            "th": "เจ้าบ้านกด · DA นำ ≥5 ใน 8 นาที และมีการจบในหน้าต่าง · สัญญาณครั้งเดียว",
        },
        "what": {
            "en": "Wait until ≥15'. Dangerous Attack lead ≥5 in the window. Finish means a shot on target, a shot plus a corner lead, or a corner lead when the feed has no shots.",
            "th": "รอ ≥15' ความต่าง Dangerous Attack ≥5 ในหน้าต่าง จบสกอร์คือยิงเข้ากรอบ หรือยิงพร้อมมุมนำ หรือมุมนำเมื่อฟีดไม่มียิง",
        },
        "triggers": [
            {"en": "HP · Ticker 1x", "th": "HP · สัญญาณครั้งเดียว"},
            {"en": "Home · DA≥5 · finish in 8′", "th": "เจ้าบ้าน · DA≥5 · จบใน 8′"},
            {"en": "15–85'", "th": "15–85'"},
        ],
        "pros": [
            {"en": "Matches the guide", "th": "ตรงคู่มือ"},
            {"en": "Easy to read on the chart as Home(+)", "th": "อ่านง่ายบนกราฟฝั่งเจ้าบ้าน (+)"},
            {"en": "Does not spam", "th": "ไม่ยิงสัญญาณซ้ำ"},
        ],
        "cons": [
            {"en": "Can miss a second wave", "th": "พลาดคลื่นรอบสอง"},
            {"en": "Jumpy-stats leagues can false-positive", "th": "ลีกสถิติกระตุกมี false positive"},
        ],
        "best_for": {
            "en": "Next Goal Home",
            "th": "ล่าประตูเจ้าบ้าน",
        },
        "avoid_when": {
            "en": "Home already leads big and eases off · no shots",
            "th": "เจ้าบ้านนำขาดแล้วผ่อนเกม",
        },
        "tip": {
            "en": "Watch shot on trailing the DA spike",
            "th": "ดู shot on ตามหลัง DA",
        },
    },
    "AP": {
        "tag": "S789 · AP",
        "risk": "medium",
        "summary": {
            "en": "Away DA lead ≥5, with a finish in that window · Ticker 1x — mirror of HP",
            "th": "ทีมเยือนกด · DA นำ ≥5 และมีการจบในหน้าต่าง · สัญญาณครั้งเดียว",
        },
        "what": {
            "en": "Same thresholds as HP, focused on the Away side",
            "th": "เกณฑ์เดียวกับ HP แต่โฟกัสฝั่งเยือน",
        },
        "triggers": [
            {"en": "AP · Ticker 1x", "th": "AP · สัญญาณครั้งเดียว"},
            {"en": "Away · DA≥5 · finish in 8′", "th": "ทีมเยือน · DA≥5 · จบใน 8′"},
        ],
        "pros": [
            {"en": "Catches underdog / counter pressure", "th": "จับ underdog / counter"},
            {"en": "Does not spam", "th": "ไม่ยิงสัญญาณซ้ำ"},
        ],
        "cons": [
            {"en": "Away can press briefly then get countered", "th": "ทีมเยือนกดสั้นแล้วโดนสวน"},
        ],
        "best_for": {
            "en": "Away Next Goal",
            "th": "ล่าประตูทีมเยือน",
        },
        "avoid_when": {
            "en": "Away sitting in a deep block",
            "th": "เยือนตั้งรับลึก",
        },
        "tip": {
            "en": "Higher weight when drawing or trailing by 1",
            "th": "น้ำหนักสูงเมื่อเสมอหรือตาม 1",
        },
    },
    "HPm": {
        "tag": "S789 · HPm",
        "risk": "medium",
        "summary": {
            "en": "Home Press with multi Ticker, gated by cooldown",
            "th": "เจ้าบ้านกดซ้ำได้หลังช่วงพักสัญญาณ",
        },
        "what": {
            "en": "Same as HP but can fire again after cooldown",
            "th": "เหมือน HP แต่ยิงซ้ำได้หลัง cooldown",
        },
        "triggers": [
            {"en": "HPm · Multi", "th": "HPm · Multi"},
            {"en": "Home · DA≥5 · finish in the window", "th": "เจ้าบ้าน · DA≥5 · จบในหน้าต่าง"},
        ],
        "pros": [
            {"en": "Won't miss consecutive waves", "th": "ไม่พลาดคลื่นต่อเนื่อง"},
        ],
        "cons": [
            {"en": "More alerts than once-mode", "th": "แจ้งเตือนบ่อยขึ้น"},
        ],
        "best_for": {
            "en": "Matches where Home presses for long spells",
            "th": "คู่ที่เจ้าบ้านกดยาว",
        },
        "avoid_when": {
            "en": "You only want a single signal",
            "th": "อยากได้สัญญาณเดียว",
        },
        "tip": {
            "en": "Pair with HP — HP as primary, HPm as watch",
            "th": "ใช้คู่กับ HP — HP ไม้หลัก HPm เฝ้า",
        },
    },
    "APm": {
        "tag": "S789 · APm",
        "risk": "medium",
        "summary": {
            "en": "Away Press with multi Ticker",
            "th": "ทีมเยือนกดซ้ำได้หลังช่วงพักสัญญาณ",
        },
        "what": {
            "en": "Same as AP but multi",
            "th": "เหมือน AP แต่ multi",
        },
        "triggers": [
            {"en": "APm · Multi", "th": "APm · Multi"},
            {"en": "Away · DA≥5 · finish in the window", "th": "ทีมเยือน · DA≥5 · จบในหน้าต่าง"},
        ],
        "pros": [
            {"en": "Tracks sustained Away pressure", "th": "ไล่แรงกดเยือนต่อเนื่อง"},
        ],
        "cons": [
            {"en": "Noisier than AP", "th": "noise สูงกว่า AP"},
        ],
        "best_for": {
            "en": "Open games with long Away attacks",
            "th": "เกมเปิดเยือนบุกยาว",
        },
        "avoid_when": {
            "en": "Leagues where Away rarely attacks",
            "th": "ลีกเยือนบุกน้อย",
        },
        "tip": {
            "en": "Keep cooldown ≥8–10 minutes",
            "th": "cooldown ≥8–10 นาที",
        },
    },
    "OW": {
        "tag": "S789 · OW",
        "risk": "medium",
        "summary": {
            "en": "One-way attack — DA lead ≥7 and a corner lead ≥1 · one signal",
            "th": "บุกทิศทางเดียว · DA นำ ≥7 และมุมนำ ≥1 · สัญญาณครั้งเดียว",
        },
        "what": {
            "en": "A wider Dangerous Attack gap than the base press, confirmed by the corner lead in that window",
            "th": "ช่อง Dangerous Attack กว้างกว่าแรงกดพื้นฐาน และมีมุมนำในหน้าต่างเดียวกัน",
        },
        "triggers": [
            {"en": "OW · 1x", "th": "OW · 1x"},
            {"en": "DA≥7 · corner lead≥1", "th": "DA≥7 · มุมนำ≥1"},
        ],
        "pros": [
            {"en": "Closer to the game shapes the guide favors", "th": "ใกล้รูปเกมที่คู่มือชม"},
            {"en": "Cuts blunt, low-quality attacks", "th": "ลดบุกไร้คม"},
        ],
        "cons": [
            {"en": "Fewer signals", "th": "สัญญาณน้อย"},
        ],
        "best_for": {
            "en": "Confirmation before entering a bet",
            "th": "ยืนยันก่อนเข้าไม้",
        },
        "avoid_when": {
            "en": "The corner lead is a single kick and the attack is already fading",
            "th": "มุมนำแค่ลูกเดียวแล้วแรงกดเริ่มแผ่ว",
        },
        "tip": {
            "en": "Overlap with HP/AP = high weight",
            "th": "ชนกับ HP/AP = น้ำหนักสูง",
        },
    },
    "DB": {
        "tag": "S789 · DB",
        "risk": "medium",
        "summary": {
            "en": "Score is level and one side presses — catch the break",
            "th": "สกอร์เสมอแล้วฝั่งหนึ่งกด — จับเกมแตก",
        },
        "what": {
            "en": "Active only while the score is drawing",
            "th": "ทำงานเฉพาะตอนเสมอ",
        },
        "triggers": [
            {"en": "DB · 1x", "th": "DB · 1x"},
            {"en": "drawing · DA≥5 · finish in the window", "th": "เสมอ · DA≥5 · จบในหน้าต่าง"},
        ],
        "pros": [
            {"en": "Aligns with Next Goal", "th": "ตรง Next Goal"},
            {"en": "Ignores one-sided scorelines", "th": "ตัดสกอร์เอน"},
        ],
        "cons": [
            {"en": "Slow when both sides stay closed", "th": "เกมปิดทั้งสองฝ่ายช้า"},
        ],
        "best_for": {
            "en": "Break draw",
            "th": "Break draw",
        },
        "avoid_when": {
            "en": "Low-scoring leagues · late safe minutes",
            "th": "ลีกสกอร์ต่ำ · นาทีท้ายปลอดภัย",
        },
        "tip": {
            "en": "Cross-check the draw price",
            "th": "ดูราคาเสมอประกอบ",
        },
    },
    "LH": {
        "tag": "S789 · LH",
        "risk": "medium",
        "summary": {
            "en": "Late Home wave in the 60–85' window",
            "th": "คลื่นเจ้าบ้านช่วงท้าย 60–85'",
        },
        "what": {
            "en": "Second half, 10-minute window",
            "th": "ครึ่งหลัง หน้าต่าง 10 นาที",
        },
        "triggers": [
            {"en": "LH · 1x", "th": "LH · 1x"},
            {"en": "2H · 60–85' · win 10m", "th": "2H · 60–85' · win 10m"},
        ],
        "pros": [
            {"en": "Late goals / set-piece window", "th": "ช่วงประตูท้าย / set-piece"},
        ],
        "cons": [
            {"en": "Entering late may be too slow", "th": "เข้าช้าอาจไม่ทัน"},
        ],
        "best_for": {
            "en": "Home late · Over 2H",
            "th": "เจ้าบ้านท้ายเกม · สูงครึ่งหลัง",
        },
        "avoid_when": {
            "en": "Home already leads big",
            "th": "บ้านนำขาด",
        },
        "tip": {
            "en": "Drawing after 70' is stronger than when leading",
            "th": "เสมอหลัง 70' คุ้มกว่าตอนนำ",
        },
    },
    "HR": {
        "tag": "S789 · HR",
        "risk": "high",
        "summary": {
            "en": "Home trailing, DA lead ≥6 and corner lead ≥1 · one signal",
            "th": "เจ้าบ้านตามสกอร์ · DA นำ ≥6 และมุมนำ ≥1 · สัญญาณครั้งเดียว",
        },
        "what": {
            "en": "Only while Home is behind. The push needs a corner lead, not a shot count.",
            "th": "ทำงานเมื่อเจ้าบ้านตามสกอร์ การกดต้องมีมุมนำ ไม่ได้นับจำนวนยิง",
        },
        "triggers": [
            {"en": "HR · 1x", "th": "HR · 1x"},
            {"en": "Home trailing · DA≥6 · corner lead≥1", "th": "เจ้าบ้านตาม · DA≥6 · มุมนำ≥1"},
        ],
        "pros": [
            {"en": "Comeback prices are often attractive", "th": "ราคา comeback มักคุ้ม"},
        ],
        "cons": [
            {"en": "Counter risk · trailing by 2+ is hard", "th": "โดนสวน · ตาม 2+ ยาก"},
        ],
        "best_for": {
            "en": "Trailing 0-1 then pressing",
            "th": "ตาม 0-1 แล้วกด",
        },
        "avoid_when": {
            "en": "Trailing big · little time left",
            "th": "ตามขาด · เวลาเหลือน้อย",
        },
        "tip": {
            "en": "Check red cards / attacking subs",
            "th": "เช็กใบแดง/ตัวสำรองรุก",
        },
    },
    "CS": {
        "tag": "S789 · CS",
        "risk": "high",
        "summary": {
            "en": "DA + corners lead — set-piece pressure",
            "th": "DA พร้อมมุมนำ · แรงกดจากลูกตั้งเตะ",
        },
        "what": {
            "en": "corners lead≥2 together with DA",
            "th": "corners lead≥2 ร่วม DA",
        },
        "triggers": [
            {"en": "CS · 1x", "th": "CS · 1x"},
            {"en": "DA≥5 · corners≥2", "th": "DA≥5 · corners≥2"},
        ],
        "pros": [
            {"en": "Catches squeeze even before shots", "th": "จับบีบแม้ยังไม่ยิง"},
        ],
        "cons": [
            {"en": "Corners ≠ goals", "th": "มุม≠ประตู"},
        ],
        "best_for": {
            "en": "Over corners / set-piece",
            "th": "Over corners / set-piece",
        },
        "avoid_when": {
            "en": "Focus is only 1X2",
            "th": "โฟกัสแค่ 1X2",
        },
        "tip": {
            "en": "Wait for HP/OW overlap before betting the score",
            "th": "รอ HP/OW ซ้อนก่อนเข้าไม้สกอร์",
        },
    },
    "H1": {
        "tag": "S789 · H1",
        "risk": "medium",
        "summary": {
            "en": "Probe Home press in the first half after minute 15",
            "th": "สำรวจแรงกดเจ้าบ้านในครึ่งแรกหลังนาที 15",
        },
        "what": {
            "en": "Limited to 1H — wait for the game to settle, per the guide",
            "th": "จำกัด 1H ตามคำแนะนำรอปรับเกม",
        },
        "triggers": [
            {"en": "H1 · 1x", "th": "H1 · 1x"},
            {"en": "1H · 15–45' · Home DA≥5", "th": "ครึ่งแรก · 15–45' · เจ้าบ้าน DA≥5"},
        ],
        "pros": [
            {"en": "Skips the early feel-out minutes", "th": "ตัดนาทีแรกที่ยังลองเชิง"},
        ],
        "cons": [
            {"en": "First half is volatile", "th": "ครึ่งแรกผันผวน"},
        ],
        "best_for": {
            "en": "Reading the game before the break",
            "th": "อ่านเกมก่อนพัก",
        },
        "avoid_when": {
            "en": "Before minute 15",
            "th": "ยังไม่ครบ 15'",
        },
        "tip": {
            "en": "If 1H is sharp and 2H keeps pressing → watch LH",
            "th": "ถ้า 1H คม แล้ว 2H ยังกด → ดู LH",
        },
    },
    "A1": {
        "tag": "S789 · A1",
        "risk": "medium",
        "summary": {
            "en": "First half 15–45' · Away DA lead ≥5 with a finish in the window · one signal",
            "th": "ครึ่งแรก 15–45' · ทีมเยือนนำ DA ≥5 และมีการจบในหน้าต่าง · สัญญาณครั้งเดียว",
        },
        "what": {
            "en": "Same finish rule as the chart, limited to the first half after minute 15",
            "th": "ใช้เกณฑ์จบสกอร์เดียวกับกราฟ แต่จำกัดครึ่งแรกหลังนาที 15",
        },
        "triggers": [
            {"en": "A1 · 1x", "th": "A1 · 1x"},
            {"en": "1H · 15–45' · Away DA≥5 · finish", "th": "ครึ่งแรก · 15–45' · เยือน DA≥5 · มีจบ"},
        ],
        "pros": [
            {"en": "Reads the away side before the break", "th": "อ่านฝั่งเยือนก่อนพัก"},
        ],
        "cons": [
            {"en": "First half is volatile", "th": "ครึ่งแรกผันผวน"},
        ],
        "best_for": {
            "en": "Away pressure before half-time",
            "th": "แรงกดเยือนก่อนพักครึ่ง",
        },
        "avoid_when": {
            "en": "Before minute 15",
            "th": "ยังไม่ครบ 15'",
        },
        "tip": {
            "en": "If the press continues after the break, watch LA",
            "th": "ถ้าหลังพักยังกดต่อ ดู LA",
        },
    },
    "G1": {
        "tag": "S789 · G1",
        "risk": "medium",
        "summary": {
            "en": "First half 20–42' while drawing · DA lead ≥6 and corner lead ≥1 · one signal",
            "th": "ครึ่งแรก 20–42' สกอร์เสมอ · DA นำ ≥6 และมุมนำ ≥1 · สัญญาณครั้งเดียว",
        },
        "what": {
            "en": "Looks for a first-half goal while the score is level. Window is 8 minutes.",
            "th": "หาประตูครึ่งแรกตอนสกอร์เสมอ หน้าต่าง 8 นาที",
        },
        "triggers": [
            {"en": "G1 · 1x", "th": "G1 · 1x"},
            {"en": "1H · 20–42' · drawing · DA≥6 · corner lead≥1", "th": "ครึ่งแรก · 20–42' · เสมอ · DA≥6 · มุมนำ≥1"},
        ],
        "pros": [
            {"en": "Skips the opening and the last minutes of the half", "th": "ตัดช่วงเปิดเกมและนาทีท้ายของครึ่ง"},
        ],
        "cons": [
            {"en": "A corner lead is not a shot", "th": "มุมนำไม่ใช่การยิง"},
        ],
        "best_for": {
            "en": "Level games that are opening up",
            "th": "เกมเสมอที่เริ่มเปิด",
        },
        "avoid_when": {
            "en": "Score is no longer level",
            "th": "สกอร์ไม่เสมอแล้ว",
        },
        "tip": {
            "en": "The corner lead is the finish this preset asks for",
            "th": "มุมนำคือการจบที่เงื่อนไขนี้กำหนด",
        },
    },
    "LA": {
        "tag": "S789 · LA",
        "risk": "medium",
        "summary": {
            "en": "Second half 60–85' · Away DA lead ≥5 in a 10-minute window, with a finish · one signal",
            "th": "ครึ่งหลัง 60–85' · ทีมเยือนนำ DA ≥5 ในหน้าต่าง 10 นาที และมีการจบ · สัญญาณครั้งเดียว",
        },
        "what": {
            "en": "Mirror of Late Home, on the away side",
            "th": "กระจกของเจ้าบ้านท้ายเกม แต่เป็นฝั่งทีมเยือน",
        },
        "triggers": [
            {"en": "LA · 1x", "th": "LA · 1x"},
            {"en": "2H · 60–85' · window 10' · Away DA≥5 · finish", "th": "ครึ่งหลัง · 60–85' · หน้าต่าง 10' · เยือน DA≥5 · มีจบ"},
        ],
        "pros": [
            {"en": "Late away push after the game has settled", "th": "แรงกดเยือนช่วงท้าย หลังรูปเกมนิ่ง"},
        ],
        "cons": [
            {"en": "Entering late may be too slow", "th": "เข้าช้าอาจไม่ทัน"},
        ],
        "best_for": {
            "en": "Away pressure late in the second half",
            "th": "แรงกดเยือนช่วงท้ายครึ่งหลัง",
        },
        "avoid_when": {
            "en": "Away already leads by a wide margin",
            "th": "เยือนนำขาดอยู่แล้ว",
        },
        "tip": {
            "en": "A level score after 70' is the clearer read",
            "th": "สกอร์เสมอหลัง 70' อ่านง่ายกว่าตอนนำ",
        },
    },
    "AR": {
        "tag": "S789 · AR",
        "risk": "high",
        "summary": {
            "en": "Away trailing, DA lead ≥6 and corner lead ≥1 · one signal",
            "th": "ทีมเยือนตามสกอร์ · DA นำ ≥6 และมุมนำ ≥1 · สัญญาณครั้งเดียว",
        },
        "what": {
            "en": "Mirror of Home Rescue. The push needs a corner lead while Away is behind.",
            "th": "กระจกของเจ้าบ้านไล่ตาม ทีมเยือนต้องตามสกอร์และมีมุมนำ",
        },
        "triggers": [
            {"en": "AR · 1x", "th": "AR · 1x"},
            {"en": "Away trailing · DA≥6 · corner lead≥1", "th": "เยือนตาม · DA≥6 · มุมนำ≥1"},
        ],
        "pros": [
            {"en": "Flags a comeback push from the away side", "th": "จับจังหวะทวงคืนของทีมเยือน"},
        ],
        "cons": [
            {"en": "A team that is behind can be countered", "th": "ทีมที่ตามอยู่เสี่ยงโดนสวน"},
        ],
        "best_for": {
            "en": "Away trailing by one and still attacking",
            "th": "เยือนตามหนึ่งลูกแล้วยังบุก",
        },
        "avoid_when": {
            "en": "Trailing by two or more with little time left",
            "th": "ตามสองลูกขึ้นไปและเวลาเหลือน้อย",
        },
        "tip": {
            "en": "Check red cards before treating it as a comeback",
            "th": "เช็กใบแดงก่อนอ่านว่าเป็นเกมทวงคืน",
        },
    },
    "LC": {
        "tag": "S789 · LC",
        "risk": "high",
        "summary": {
            "en": "Minutes 70–88' · DA lead ≥5 and corner lead ≥2 in an 8-minute window · one signal",
            "th": "นาที 70–88' · DA นำ ≥5 และมุมนำ ≥2 ในหน้าต่าง 8 นาที · สัญญาณครั้งเดียว",
        },
        "what": {
            "en": "Late corner pressure. Two corners ahead in the window, with a Dangerous Attack lead.",
            "th": "แรงกดมุมช่วงท้าย ต้องนำมุมอย่างน้อย 2 ในหน้าต่าง พร้อมช่อง Dangerous Attack",
        },
        "triggers": [
            {"en": "LC · 1x", "th": "LC · 1x"},
            {"en": "2H · 70–88' · window 8' · DA≥5 · corner lead≥2", "th": "ครึ่งหลัง · 70–88' · หน้าต่าง 8' · DA≥5 · มุมนำ≥2"},
        ],
        "pros": [
            {"en": "Marks a late set-piece wave", "th": "ชี้คลื่นมุมช่วงท้าย"},
        ],
        "cons": [
            {"en": "Corners are not goals", "th": "มุมไม่ใช่ประตู"},
        ],
        "best_for": {
            "en": "Late corner races",
            "th": "เกมช่วงท้ายที่มุมถี่",
        },
        "avoid_when": {
            "en": "The corner count is flat",
            "th": "มุมไม่ขยับ",
        },
        "tip": {
            "en": "Read it next to CS, which uses the same corner gap earlier in the match",
            "th": "อ่านคู่กับ CS ที่ใช้ช่องมุมแบบเดียวกันแต่ไม่จำกัดช่วงท้าย",
        },
    },
}

_BILINGUAL_KEYS = ("summary", "what", "best_for", "avoid_when", "tip")
_BILINGUAL_LIST_KEYS = ("triggers", "pros", "cons")


def _pick_locale_text(value: Any, lang: str) -> Any:
    """Resolve a bilingual {en, th} value (or pass through plain strings)."""
    if isinstance(value, dict) and ("en" in value or "th" in value):
        picked = value.get(lang) or value.get(DEFAULT_LANG)
        if picked is None and value:
            picked = next(iter(value.values()))
        return picked if picked is not None else ""
    return value


def localize_guide(guide: dict, lang: str | None = None) -> dict:
    """Flatten bilingual guide fields to plain strings for the active locale."""
    if lang is None:
        try:
            lang = get_locale()
        except RuntimeError:
            lang = DEFAULT_LANG
    locale = normalize_lang(lang)
    out = dict(guide)
    for key in _BILINGUAL_KEYS:
        if key in out:
            out[key] = _pick_locale_text(out[key], locale)
    for key in _BILINGUAL_LIST_KEYS:
        items = out.get(key)
        if isinstance(items, list):
            out[key] = [_pick_locale_text(item, locale) for item in items]
    return out


def pack_label(code: str | None, fallback: str = "") -> str:
    """Localized short name for a pack code. Unknown codes keep fallback."""
    entry = LABEL_BY_CODE.get(str(code or ""))
    if not entry:
        return fallback
    try:
        lang = get_locale()
    except RuntimeError:
        lang = DEFAULT_LANG
    picked = _pick_locale_text(entry, normalize_lang(lang))
    return str(picked or fallback)


def normalize_code(raw: Any) -> str:
    text = str(raw or "").strip()
    if not text:
        return ""
    # Keep letter+digit short codes (HP, HPm, H1, OW…)
    cleaned = "".join(ch for ch in text if ch.isalnum())
    if not cleaned:
        return ""
    # Preserve trailing lowercase m for multi (HPm/APm)
    if cleaned.endswith("m") and len(cleaned) >= 3 and cleaned[:-1].isalpha():
        return cleaned[:-1].upper() + "m"
    if cleaned[:-1].isalpha() and cleaned[-1].isdigit():
        return cleaned[:-1].upper() + cleaned[-1]
    return cleaned.upper()[:6]


def resolve_code(name: str | None, rules: dict | None = None) -> str:
    rules = rules or {}
    coded = normalize_code(rules.get("code"))
    if coded:
        return coded
    return CODE_BY_NAME.get(name or "", "") or ""


def short_label(name: str | None, rules: dict | None = None) -> str:
    """Compact badge: prefer Soccer789 code (HP), else abbreviate name."""
    code = resolve_code(name, rules)
    if code:
        return code
    text = " ".join((name or "Cond").split())
    if "(" in text:
        text = text.split("(", 1)[0].strip()
    text = text.replace("·", " ").replace("–", " ").replace("-", " ").strip()
    if len(text) <= 4:
        return text.upper()
    parts = [p for p in text.split() if p and p.lower() not in {"ticker", "s789", "soccer789"}]
    if len(parts) >= 2:
        abbr = "".join(p[0] for p in parts[:4]).upper()
        if 2 <= len(abbr) <= 5:
            return abbr
    return (text[:4] + "").upper()


def presets_for_api() -> list[dict]:
    """Shape expected by Conditions UI /api/conditions presets."""
    out = []
    for p in SOCCER789_PACK:
        out.append(
            {
                "code": p["code"],
                "name": p["name"],
                "description": p["description"],
                "cooldown_minutes": p["cooldown_minutes"],
                "rules": dict(p["rules"]),
            }
        )
    return out
