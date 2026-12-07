<div align="center">

<img src="docs/images/hero-banner.png" alt="Que789 Football Analytics Hero Banner" width="100%" style="max-width: 960px; border-radius: 16px;" />

# Que789 Football Analytics

**Real-Time Football Momentum Analytics, Condition Alerts & Forward-Testing Platform**  
**แพลตฟอร์มวิเคราะห์บอลสดแบบเรียลไทม์ กราฟแรงบุก ระบบแจ้งเตือนเงื่อนไข และทดสอบย้อนหลัง (Forward Test)**

[![Python](https://img.shields.io/badge/Python-3.10+-3776AB?style=flat-square&logo=python&logoColor=white)](https://www.python.org/)
[![Flask](https://img.shields.io/badge/Flask-3.x-000000?style=flat-square&logo=flask&logoColor=white)](https://flask.palletsprojects.com/)
[![MySQL](https://img.shields.io/badge/MySQL-8.0-4479A1?style=flat-square&logo=mysql&logoColor=white)](https://www.mysql.com/)
[![Bootstrap 5](https://img.shields.io/badge/Bootstrap-5-7952B3?style=flat-square&logo=bootstrap&logoColor=white)](https://getbootstrap.com/)
[![Chart.js](https://img.shields.io/badge/Chart.js-4.x-FF6384?style=flat-square&logo=chartdotjs&logoColor=white)](https://www.chartjs.org/)
[![License: MIT](https://img.shields.io/badge/License-MIT-10B981?style=flat-square)](LICENSE)

[English](#-overview) · [ภาษาไทย](#-ภาพรวมโปรเจกต์) · [Installation](#-installation--configuration) · [API Endpoints](#-api-endpoints)

</div>

---

## 🌐 Overview

**Que789 Football Analytics** is a Soccer789-inspired live football analytics web application built with **Python Flask**, **MySQL**, **Bootstrap 5**, and **Chart.js**. It tracks live match momentum (Attacks, Dangerous Attacks, Shots, Corners, Possession), pre-match and in-play odds (1X2, Over/Under, BTTS, Asian Handicap), custom Soccer789-style alert conditions with **Telegram Bot** notifications, and a **Forward Test Lab** that evaluates strategy win rates strictly on real archived match statistics.

## 🇹🇭 ภาพรวมโปรเจกต์

**Que789 Football Analytics** คือเว็บแอปพลิเคชันวิเคราะห์บอลสดสไตล์ Soccer789 พัฒนาด้วย **Python Flask**, **MySQL**, **Bootstrap 5** และ **Chart.js** รองรับการติดตามแรงบุกแบบเรียลไทม์ (Attacks, Dangerous Attacks, Shots, Corners, Possession), ราคาบอล pre-match / in-play (1X2, O/U, BTTS, AH), ระบบสร้างเงื่อนไขแจ้งเตือนพร้อมส่งเข้า **Telegram Bot** และหน้า **Alerts Lab / Forward Test** ที่ประเมินอัตราชนะ (Win Rate) จากสถิติแมตช์จริงที่เก็บย้อนหลังในฐานข้อมูล MySQL

<div align="center">
  <img src="docs/images/dashboard-preview.png" alt="Que789 Live Football Dashboard Preview" width="100%" style="max-width: 960px; border-radius: 14px;" />
</div>

---

## ✨ Key Features / ฟีเจอร์หลัก

| Area | English | ภาษาไทย |
|---|---|---|
| **Live Match Board** | Real-time match feed with Attacks, Dangerous Attacks, Shots, Corners, Possession, league filters, global search, mobile card swipe & Watchlist. | กระดานแมตช์สดพร้อมสถิติ Attacks / Dangerous Attacks / Shots / Corners / Possession กรองลีก ค้นหาทั้งระบบ ปัดการ์ดบนมือถือ และ Watchlist |
| **Momentum Charts** | Interactive Chart.js 1H/2H split curves, goal markers, signal timeline, chart quality badge, shareable links & side-by-side 2-match comparison. | กราฟแรงบุก Chart.js แยกครึ่งแรก/ครึ่งหลัง พร้อม marker ประตู Signal Timeline แบดจ์คุณภาพกราฟ แชร์ลิงก์ และเปรียบเทียบ 2 แมตช์พร้อมกัน |
| **Pre-Match & In-Play Odds** | Incoming fixtures with cached pre-match and live odds across 1X2, Over/Under, BTTS, and Asian Handicap markets. | แสดงคู่แข่งขันที่กำลังจะเตะพร้อมราคา pre-match และ in-play (1X2, สูง/ต่ำ, BTTS, แฮนดิแคป) |
| **Condition Alerts & Telegram** | Custom rule builder + Soccer789 presets, quiet hours, alert cooldown, live board badges & Telegram Bot notifications. | ตั้งเงื่อนไขแจ้งเตือนเองหรือใช้ Preset สไตล์ Soccer789 รองรับ Quiet Hours, Cooldown, แสดงผลบนบอร์ด และแจ้งเตือนผ่าน Telegram Bot |
| **Forward Test Lab** | Evaluates condition win rates against real archived MySQL snapshots only (excluding synthetic event-only data). | ทดสอบและประเมิน Win Rate ของเงื่อนไขย้อนหลังจากสถิติจริงเท่านั้น (ตัดข้อมูลสังเคราะห์ออก) |
| **API Budget Optimizer** | Supports **FotMob (free default)**, **API-Football (Free/Pro)**, and **Demo Mode** with daily quota guard, same-minute skip, round-robin stats & odds TTL caching. | รองรับ **FotMob (ฟรีเป็นค่าเริ่มต้น)**, **API-Football (Free/Pro)** และ **Demo Mode** พร้อมระบบคุมโควต้ารายวัน ข้ามนาทีซ้ำ หมุนดึงสถิติ และแคชราคา |
| **Bilingual i18n** | Built-in Thai & English language catalog across UI templates and client scripts. | รองรับสลับภาษาไทยและอังกฤษในตัวทั้งฝั่งเทมเพลตและสคริปต์ |

---

## 🏗️ Tech Stack & Architecture / เทคโนโลยีและสถาปัตยกรรม

- **Backend:** Python 3.10+, Flask 3, APScheduler (background sync & alert evaluation), PyMySQL, python-dotenv, Requests
- **Database:** MySQL (`leagues`, `teams`, `matches`, `match_snapshots`, `match_events`, `sync_logs`, `tb_data`)
- **Frontend:** Jinja2 Templates, Bootstrap 5, Chart.js, Vanilla Modular JS, Custom Dark Analytics CSS
- **Data Providers:**
  - **FotMob** — Free, zero-key default real-time source
  - **API-Football v3** — Budget-aware Free (100 req/day) & Pro (~7,500 req/day) presets
  - **Demo Mode** — Seeded realistic match simulations for offline testing

---

## 📁 Project Structure / โครงสร้างโปรเจกต์

```text
que789-football-analytics/
├── app/
│   ├── __init__.py            # Flask app factory & scheduler bootstrap
│   ├── config.py              # Environment config & Free/Pro API plan presets
│   ├── db.py                  # MySQL connection pool & helpers
│   ├── timeutil.py            # Timezone utilities (Asia/Bangkok default)
│   ├── i18n/                  # Thai / English translation catalog
│   ├── routes/
│   │   ├── views.py           # HTML page routes (/, /history, /conditions, /alerts, /match/<id>, /compare, /status, /guide)
│   │   └── api.py             # REST JSON APIs for live data, sync, conditions, alerts & forward-test
│   ├── services/              # Analyzer, API budget, API-Football, FotMob, odds, signals, forward_test, watchlist, demo_data
│   ├── static/                # CSS, modular JS, brand logos & favicons
│   └── templates/             # Bootstrap 5 Jinja2 views
├── docs/images/               # Hero banner & dashboard preview assets
├── scripts/
│   ├── schema.sql             # MySQL database schema
│   ├── init_db.py             # Database initializer
│   └── ...                    # Forward-test & smoke-test utilities
├── .env.example               # Safe environment variable template
├── requirements.txt           # Python dependencies
├── run.py                     # Application entry point (port 6055)
└── LICENSE                    # MIT License
```

---

## 🚀 Installation & Configuration / การติดตั้งและการตั้งค่า

### 1. Clone & Install Dependencies / โคลนโปรเจกต์และติดตั้งไลบรารี

```bash
git clone https://github.com/nutthawut10/que789-football-analytics.git
cd que789-football-analytics
python -m venv .venv
# Windows: .venv\Scripts\activate  |  macOS/Linux: source .venv/bin/activate
pip install -r requirements.txt
```

### 2. Configure Environment / ตั้งค่าไฟล์ `.env`

Copy `.env.example` to `.env` and fill in your local credentials:

```bash
cp .env.example .env
```

```env
SECRET_KEY=change-me-to-a-strong-random-secret

MYSQL_HOST=localhost
MYSQL_PORT=3306
MYSQL_USER=your_mysql_user
MYSQL_PASSWORD=your_password
MYSQL_DATABASE=db_soccer

# Data source: fotmob (free) | api-football | demo
DATA_SOURCE=fotmob
DEMO_MODE=false

# Optional: API-Football v3
API_FOOTBALL_KEY=
API_PLAN=pro

# Optional: Telegram Bot Notifications
TELEGRAM_BOT_TOKEN=
TELEGRAM_CHAT_ID=
```

### 3. Initialize Database & Run / สร้างตารางฐานข้อมูลและเริ่มรัน

```bash
python scripts/init_db.py
python run.py
```

Open your browser at **http://127.0.0.1:6055**

---

## 🔌 API Endpoints

- `GET /` — Live Match Board
- `GET /history` — Archived Finished Matches (MySQL)
- `GET /conditions` — Condition Builder & Telegram Settings
- `GET /alerts` — Alerts Lab & Forward Test Win Rate
- `GET /match/<id>` — Match Momentum Chart & Intel
- `GET /compare` — Side-by-Side 2-Match Comparison
- `GET /status` — API Quota & Sync Status
- `GET /api/matches/live` · `GET /api/matches/history` · `GET /api/matches/<id>`
- `POST /api/sync` · `POST /api/history/backfill` · `GET /api/health`
- `GET/POST/PUT/DELETE /api/conditions` · `POST /api/conditions/evaluate`
- `GET /api/alerts` · `POST /api/alerts/read` · `GET/POST /api/notify/settings`
- `POST /api/forward-test` · `POST /api/forward-test/prepare`

---

## 🔐 Security Practices / แนวทางด้านความปลอดภัย

- **Zero hardcoded secrets:** All database passwords, `SECRET_KEY`, `API_FOOTBALL_KEY`, and `TELEGRAM_BOT_TOKEN` are loaded strictly from `.env` via `python-dotenv`.
- **`.env` excluded from Git:** `.gitignore` ignores `.env`, `.env.*`, local SQLite files, logs, and `__pycache__/`; only `.env.example` with safe placeholders is tracked.
- **Safe production defaults:** Flask debug mode is disabled by default in `run.py` to avoid exposing interactive tracebacks on network interfaces.

---

## 📄 License / ลิขสิทธิ์

This project is licensed under the **MIT License** — see the [LICENSE](LICENSE) file for details.
