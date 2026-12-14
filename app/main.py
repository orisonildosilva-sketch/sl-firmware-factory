from pathlib import Path
import os
import sqlite3
import sys
import threading
import webbrowser

import uvicorn
from fastapi import FastAPI
from fastapi.responses import FileResponse, HTMLResponse
from fastapi.staticfiles import StaticFiles

APP_NAME = "SL Firmware Factory"
DATA_DIR = Path(os.environ.get("LOCALAPPDATA", str(Path.home()))) / "SemLimite" / "SLFirmwareFactory"
DATA_DIR.mkdir(parents=True, exist_ok=True)
DB_PATH = DATA_DIR / "sl_firmware_factory.db"

def resource_path(relative: str) -> Path:
    base = Path(getattr(sys, "_MEIPASS", Path(__file__).resolve().parent.parent))
    return base / relative

STATIC_DIR = resource_path("app/static")
app = FastAPI(title=APP_NAME)
app.mount("/static", StaticFiles(directory=str(STATIC_DIR)), name="static")

MANUFACTURERS = ["FiberHome", "ZTE", "Huawei", "Intelbras", "VSOL", "TP-Link"]

def init_db():
    with sqlite3.connect(DB_PATH) as conn:
        conn.execute("""CREATE TABLE IF NOT EXISTS manufacturers (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            name TEXT NOT NULL UNIQUE
        )""")
        conn.execute("""CREATE TABLE IF NOT EXISTS firmware (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            manufacturer TEXT NOT NULL,
            model TEXT,
            version TEXT,
            source_url TEXT,
            file_path TEXT,
            sha256 TEXT,
            notes TEXT,
            created_at TEXT DEFAULT CURRENT_TIMESTAMP
        )""")
        conn.executemany("INSERT OR IGNORE INTO manufacturers(name) VALUES (?)",
                         [(name,) for name in MANUFACTURERS])

@app.on_event("startup")
def startup():
    init_db()

@app.get("/", response_class=HTMLResponse)
def home():
    return FileResponse(STATIC_DIR / "index.html")

@app.get("/api/status")
def status():
    with sqlite3.connect(DB_PATH) as conn:
        count = conn.execute("SELECT COUNT(*) FROM firmware").fetchone()[0]
        manufacturers = [row[0] for row in conn.execute(
            "SELECT name FROM manufacturers ORDER BY name").fetchall()]
    return {"application": APP_NAME, "status": "development", "firmware_records": count,
            "manufacturers": manufacturers, "database": str(DB_PATH)}

@app.get("/api/firmware")
def firmware_list():
    with sqlite3.connect(DB_PATH) as conn:
        conn.row_factory = sqlite3.Row
        rows = conn.execute("SELECT * FROM firmware ORDER BY created_at DESC").fetchall()
    return [dict(row) for row in rows]

if __name__ == "__main__":
    init_db()
    threading.Timer(1.2, lambda: webbrowser.open("http://127.0.0.1:8765")).start()
    uvicorn.run(app, host="127.0.0.1", port=8765, log_level="info")
