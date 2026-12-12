# Que789 — Live Football Analytics

เว็บวิเคราะห์บอลสดสไตล์ [Soccer789](https://docs.soccer789.com/basicchart.md)  
Stack: **Python Flask · MySQL · Bootstrap 5 · Chart.js**

## ฟีเจอร์

- รายการแมตช์สด + สถิติ Attacks / Dangerous Attacks / Shots / Corners / Possession
- Watchlist · กรองลีก · ปัดการ์ดมือถือ · Search ทั้งระบบ · Compare 2 แมตช์
- สรุป 1H/2H · Signal Timeline · badge คุณภาพกราฟ · Share ลิงก์ · marker ประตู
- คู่ Incoming + ราคา pre-match / in-play (1X2 · O/U · BTTS · AH)
- Conditions / Alerts + Soccer789 presets · Quiet hours / cooldown · Telegram Notify
- หน้า API Status (`/status`) ดูโควต้ารายวัน
- โหมด DEMO หรือดึงจาก API-Football จริง

## แหล่งข้อมูล realtime

| แหล่ง | ราคา | สถานะในโปรเจกต์ |
|---|---|---|
| **FotMob (default)** | ฟรี ไม่ต้องมี key | ใช้งานจริงเป็นค่าเริ่มต้น |
| [API-Football](https://www.api-football.com/) Free | $0 / 100 req/day | ตั้ง `API_PLAN=free` + key |
| API-Football Pro | ~$19/เดือน | ค่าเริ่มต้นแบบ budget-aware (~5–6k/day) |

### Optimize การใช้ API-Football

ระบบกันโควต้าเกินด้วย:
- **Daily budget** — `API_DAILY_BUDGET` + reserve สำหรับ archive / Sync Now
- **Skip same-minute** — ไม่เรียก `/fixtures/statistics` ซ้ำถ้านาทีไม่เปลี่ยน
- **Round-robin stats** — หมุนคู่ที่ได้สถิติ ≤ `API_STATS_PER_SYNC` ต่อรอบ
- **Odds TTL** — live cache ยาวขึ้น, summary ไม่ยิง API ซ้ำ
- **Archive cap** — archive จบแมตช์ทีละน้อยต่อ sync

ค่าเริ่มต้น (Pro-safe):
```env
DATA_SOURCE=api-football
API_PLAN=pro
API_FOOTBALL_KEY=your_key
DEMO_MODE=false
SYNC_INTERVAL_SECONDS=60
UI_REFRESH_SECONDS=15
API_STATS_PER_SYNC=4
API_DAILY_BUDGET=6500
ODDS_LIVE_CACHE_SECONDS=90
```

ดูการใช้โควต้าได้ที่ `GET /api/health` → `budget`

## ติดตั้ง

```bash
cd football
pip install -r requirements.txt
copy .env.example .env   # แก้ค่าตามเครื่อง
python scripts/init_db.py
python run.py
```

เปิด http://127.0.0.1:6055

## ตั้งค่า `.env`

```env
MYSQL_HOST=que-home.com
MYSQL_USER=nutthawut10
MYSQL_PASSWORD=********
MYSQL_DATABASE=db_soccer

# ว่างไว้ + DEMO_MODE=true = ใช้ข้อมูลจำลอง
API_FOOTBALL_KEY=
DEMO_MODE=true
SYNC_INTERVAL_SECONDS=45
```

เมื่อได้ API key:

```env
API_FOOTBALL_KEY=your_key_here
DEMO_MODE=false
```

## Endpoints

- `GET /` หน้า Live board
- `GET /history` หน้าประวัติแมตช์ที่จบแล้ว (เก็บใน MySQL)
- `GET /conditions` ตั้งเงื่อนไขแจ้งเตือน
- `GET /alerts` Alerts Lab + Forward Test / win rate
- `GET /match/<id>` หน้ากราฟแมตช์
- `GET /api/matches/live`
- `GET /api/matches/history`
- `GET /api/matches/<id>`
- `POST /api/sync`
- `POST /api/history/backfill`
- `GET/POST/PUT/DELETE /api/conditions`
- `POST /api/conditions/evaluate`
- `GET /api/alerts` · `POST /api/alerts/read`
- `POST /api/forward-test` · `POST /api/forward-test/prepare`
- `GET/POST /api/notify/settings`
- `POST /api/demo/reseed`

เมื่อคู่จบและหลุดจาก live feed ระบบจะ archive เข้า history อัตโนมัติ (สถานะ `FT` + `finished_at`) พร้อมเก็บ snapshots/events ไว้ดูกราฟย้อนหลัง

### Condition Alerts (Soccer789-style)
- หน้า `/conditions` ตั้งเงื่อนไข Dangerous Attack / Shots / นาที / สกอร์
- หน้า `/alerts` ดู Live Alerts + Forward Test ประเมิน win rate จากสถิติจริงเท่านั้น (ตัดข้อมูลสังเคราะห์จาก events)
- ประเมินอัตโนมัติหลังทุก sync
- แสดงแจ้งเตือนบน Live board + badge
- รองรับ Telegram Bot Notify (ตั้งค่าที่หน้า `/conditions` หรือใส่ `TELEGRAM_BOT_TOKEN` + `TELEGRAM_CHAT_ID` ใน `.env`)

### ตั้งค่า Telegram แจ้งเตือน

1. เปิด Telegram → ค้นหา `@BotFather` → ส่ง `/newbot` แล้วตั้งชื่อบอท  
2. คัดลอก **Bot Token** ที่ BotFather ส่งมา  
3. เปิดแชทกับบอทใหม่ แล้วกด **Start** (หรือเชิญบอทเข้ากลุ่ม)  
4. หา **Chat ID**: คุยกับ `@userinfobot` / `@getidsbot` หรือเปิด  
   `https://api.telegram.org/bot<TOKEN>/getUpdates` แล้วดู `chat.id`  
5. วาง Token + Chat ID ที่หน้า Conditions → เปิดสวิตช์ → **ส่งทดสอบ**  

หรือใส่ใน `.env`:

```env
TELEGRAM_BOT_TOKEN=123456:AA...
TELEGRAM_CHAT_ID=987654321
```

## โครงสร้างฐานข้อมูล (`db_soccer`)

- `leagues`, `teams`, `matches`
- `match_snapshots` — สถิติสะสมรายนาที (ใช้วาดกราฟ)
- `match_events`
- `sync_logs`
- `tb_data` — ตารางเดิม (ยังเขียนคู่ตอน sync API)

## Logic อ่านกราฟ (ย่อ)

อ้างอิง: [คู่มือ Soccer789](https://docs.soccer789.com/basicchart.md) และ [Medium](https://medium.com/@soccer789/%E0%B8%84%E0%B8%B9%E0%B9%88%E0%B8%A1%E0%B8%B7%E0%B8%AD%E0%B8%81%E0%B8%B2%E0%B8%A3%E0%B9%83%E0%B8%8A%E0%B9%89%E0%B8%87%E0%B8%B2%E0%B8%99-a656c1bfcc0e)

1. รออย่างน้อย 15 นาทีแรก  
2. ดูช่วง 5, 8 และ 10 นาที — Dangerous Attack ต่างกัน ≥ 5 ถือว่าบุกชัด  
3. ต้องมียิงเข้ากรอบในทิศเดียวกัน (หรือยิงพร้อมมุมนำ) ไม่งั้นถือว่าบุกไม่คม  
4. DA ใกล้กันแต่มีฝั่งเดียวที่ได้ยิงเข้ากรอบ = อ่านฝั่งนั้น  
5. บุกสวน ~10 ครั้งใน ~4 นาที หลังอีกฝั่งคุม 10 นาทีก่อนหน้า = รูปเกมเปลี่ยน ให้ถอนฝั่งเดิม  
6. สลับทิศ ≥ 2 ครั้ง ช่วงละ 4 นาที และห่าง ≥ 5 = คาดเดายาก หลีกเลี่ยง  
7. กราฟบุก: เจ้าบ้านแกน + สีเขียว, ทีมเยือนแกน − สีฟ้า, Diff เส้นประ  
8. กราฟยิงรายนาที: ฟ้า = เข้ากรอบ, ดำ = ไม่เข้ากรอบ, เจ้าบ้าน +, ทีมเยือน −  
