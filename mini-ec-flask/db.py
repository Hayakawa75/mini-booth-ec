from pathlib import Path
import sqlite3

BASE_DIR = Path(__file__).resolve().parent
DB_PATH = BASE_DIR / "shop.db"
SCHEMA_PATH = BASE_DIR / "schema.sql"
SEED_PATH = BASE_DIR / "seed.sql"


def get_connection() -> sqlite3.Connection:
    conn = sqlite3.connect(DB_PATH)
    conn.row_factory = sqlite3.Row
    conn.execute("PRAGMA foreign_keys = ON;")
    return conn


def init_db(seed: bool = True) -> None:
    schema_sql = SCHEMA_PATH.read_text(encoding="utf-8")
    with get_connection() as conn:
        conn.executescript(schema_sql)
        if seed:
            existing = conn.execute("SELECT COUNT(*) AS cnt FROM products").fetchone()["cnt"]
            if existing == 0 and SEED_PATH.exists():
                seed_sql = SEED_PATH.read_text(encoding="utf-8")
                conn.executescript(seed_sql)
        conn.commit()


if __name__ == "__main__":
    init_db(seed=True)
    print(f"Initialized database at: {DB_PATH}")