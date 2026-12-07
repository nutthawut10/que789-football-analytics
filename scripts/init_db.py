"""Initialize MySQL schema and seed demo matches."""

from pathlib import Path
import sys

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from app.db import execute_script, get_connection
from app.services.demo_data import seed_demo_matches


def main():
    schema = (ROOT / "scripts" / "schema.sql").read_text(encoding="utf-8")
    print("Applying schema...")
    execute_script(schema)
    print("Schema OK")

    # quick ping
    conn = get_connection()
    with conn.cursor() as cur:
        cur.execute("SHOW TABLES")
        tables = [list(r.values())[0] for r in cur.fetchall()]
    conn.close()
    print("Tables:", ", ".join(tables))

    count = seed_demo_matches(force=True)
    print(f"Seeded {count} demo matches")


if __name__ == "__main__":
    main()
