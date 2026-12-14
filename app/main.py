from pathlib import Path
from datetime import datetime, timezone
import hashlib
import os
import re
import sqlite3
import sys
import threading
import uuid
import webbrowser

import uvicorn
from fastapi import FastAPI, File, Form, HTTPException, UploadFile
from fastapi.responses import FileResponse, HTMLResponse
from fastapi.staticfiles import StaticFiles

APP_NAME = "SL Firmware Factory"
DATA_DIR = Path(os.environ.get("LOCALAPPDATA", str(Path.home()))) / "SemLimite" / "SLFirmwareFactory"
UPLOAD_DIR = DATA_DIR / "firmware"
DATA_DIR.mkdir(parents=True, exist_ok=True)
UPLOAD_DIR.mkdir(parents=True, exist_ok=True)
DB_PATH = DATA_DIR / "sl_firmware_factory.db"
MAX_FILE_SIZE = 1024 * 1024 * 1024
ALLOWED_EXTENSIONS = {".bin", ".img", ".rom", ".trx", ".chk", ".dat", ".zip", ".gz", ".tar"}

def resource_path(relative: str) -> Path:
    base = Path(getattr(sys, "_MEIPASS", Path(__file__).resolve().parent.parent))
    return base / relative

STATIC_DIR = resource_path("app/static")
app = FastAPI(title=APP_NAME)
app.mount("/static", StaticFiles(directory=str(STATIC_DIR)), name="static")
MANUFACTURERS = ["Huawei", "FiberHome", "ZTE", "VSOL", "Intelbras", "TP-Link"]

def db():
    conn = sqlite3.connect(DB_PATH)
    conn.row_factory = sqlite3.Row
    return conn

def init_db():
    with db() as conn:
        conn.execute("""CREATE TABLE IF NOT EXISTS manufacturers (
            id INTEGER PRIMARY KEY AUTOINCREMENT, name TEXT NOT NULL UNIQUE)""")
        conn.execute("""CREATE TABLE IF NOT EXISTS firmware (
            id INTEGER PRIMARY KEY AUTOINCREMENT, manufacturer TEXT NOT NULL,
            model TEXT NOT NULL, hardware_revision TEXT, version TEXT NOT NULL,
            source_url TEXT, file_name TEXT, file_path TEXT, sha256 TEXT,
            notes TEXT, status TEXT NOT NULL DEFAULT 'Não verificado',
            created_at TEXT DEFAULT CURRENT_TIMESTAMP)""")
        conn.execute("""CREATE TABLE IF NOT EXISTS sources (
            id INTEGER PRIMARY KEY AUTOINCREMENT, manufacturer TEXT NOT NULL,
            name TEXT NOT NULL, url TEXT NOT NULL, source_type TEXT NOT NULL DEFAULT 'Portal oficial',
            notes TEXT, created_at TEXT DEFAULT CURRENT_TIMESTAMP,
            UNIQUE(manufacturer, url))""")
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
    with db() as conn:
        count = conn.execute("SELECT COUNT(*) FROM firmware").fetchone()[0]
        sources = conn.execute("SELECT COUNT(*) FROM sources").fetchone()[0]
        manufacturers = [r["name"] for r in conn.execute("SELECT name FROM manufacturers ORDER BY name")]
    return {"application": APP_NAME, "status": "development", "firmware_records": count,
            "source_records": sources, "manufacturers": manufacturers}

@app.get("/api/firmware")
def list_firmware():
    with db() as conn:
        return [dict(r) for r in conn.execute("SELECT * FROM firmware ORDER BY id DESC")]

@app.get("/api/sources")
def list_sources():
    with db() as conn:
        return [dict(r) for r in conn.execute("SELECT * FROM sources ORDER BY manufacturer, name")]

@app.post("/api/sources")
def add_source(manufacturer: str = Form(...), name: str = Form(...), url: str = Form(...),
               notes: str = Form("")):
    if manufacturer not in MANUFACTURERS:
        raise HTTPException(400, "Fabricante não cadastrado.")
    if not re.match(r"^https://", url.strip(), re.I):
        raise HTTPException(400, "Informe uma URL HTTPS oficial.")
    try:
        with db() as conn:
            cur = conn.execute("INSERT INTO sources(manufacturer,name,url,notes) VALUES(?,?,?,?)",
                               (manufacturer, name.strip(), url.strip(), notes.strip()))
            return {"id": cur.lastrowid, "message": "Fonte cadastrada."}
    except sqlite3.IntegrityError:
        raise HTTPException(409, "Esta fonte já está cadastrada.")

@app.post("/api/firmware")
async def add_firmware(manufacturer: str = Form(...), model: str = Form(...),
                       hardware_revision: str = Form(""), version: str = Form(...),
                       source_url: str = Form(""), notes: str = Form(""),
                       file: UploadFile = File(...)):
    if manufacturer not in MANUFACTURERS:
        raise HTTPException(400, "Fabricante não cadastrado.")
    if not model.strip() or not version.strip():
        raise HTTPException(400, "Modelo e versão são obrigatórios.")
    suffix = Path(file.filename or "").suffix.lower()
    if suffix not in ALLOWED_EXTENSIONS:
        raise HTTPException(400, "Formato não permitido. Consulte a lista de formatos aceitos.")
    safe_name = re.sub(r"[^A-Za-z0-9._-]", "_", Path(file.filename or "firmware").name)
    stored_name = f"{uuid.uuid4().hex}_{safe_name}"
    destination = UPLOAD_DIR / stored_name
    digest = hashlib.sha256()
    size = 0
    try:
        with destination.open("wb") as target:
            while True:
                chunk = await file.read(1024 * 1024)
                if not chunk:
                    break
                size += len(chunk)
                if size > MAX_FILE_SIZE:
                    raise HTTPException(413, "Arquivo excede o limite de 1 GB.")
                digest.update(chunk)
                target.write(chunk)
    except Exception:
        destination.unlink(missing_ok=True)
        raise
    finally:
        await file.close()
    sha = digest.hexdigest()
    with db() as conn:
        duplicate = conn.execute("SELECT id FROM firmware WHERE sha256=?", (sha,)).fetchone()
        if duplicate:
            destination.unlink(missing_ok=True)
            raise HTTPException(409, f"Arquivo duplicado do registro #{duplicate['id']} (SHA-256 igual).")
        cur = conn.execute("""INSERT INTO firmware
            (manufacturer,model,hardware_revision,version,source_url,file_name,file_path,sha256,notes,status)
            VALUES(?,?,?,?,?,?,?,?,?,'Pendente de validação')""",
            (manufacturer, model.strip(), hardware_revision.strip(), version.strip(),
             source_url.strip(), safe_name, str(destination), sha, notes.strip()))
    return {"id": cur.lastrowid, "file_name": safe_name, "size": size, "sha256": sha,
            "status": "Pendente de validação",
            "message": "Firmware armazenado. Compatibilidade ainda precisa ser confirmada."}

if __name__ == "__main__":
    init_db()
    threading.Timer(1.2, lambda: webbrowser.open("http://127.0.0.1:8765")).start()
    uvicorn.run(app, host="127.0.0.1", port=8765, log_level="info")
