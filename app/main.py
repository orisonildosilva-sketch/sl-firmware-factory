from pathlib import Path
from datetime import datetime, timezone
import hashlib
import ipaddress
import os
import re
import sqlite3
import subprocess
import sys
import threading
import uuid
import webbrowser
from concurrent.futures import ThreadPoolExecutor, as_completed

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
MAC_RE = re.compile(r"^(?:[0-9A-Fa-f]{2}[:-]){5}[0-9A-Fa-f]{2}$")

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
        conn.execute("""CREATE TABLE IF NOT EXISTS devices (
            id INTEGER PRIMARY KEY AUTOINCREMENT, mac_address TEXT NOT NULL UNIQUE,
            ip_address TEXT, manufacturer TEXT, model TEXT, label TEXT, notes TEXT,
            created_at TEXT DEFAULT CURRENT_TIMESTAMP, updated_at TEXT DEFAULT CURRENT_TIMESTAMP)""")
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
        devices = conn.execute("SELECT COUNT(*) FROM devices").fetchone()[0]
        manufacturers = [r["name"] for r in conn.execute("SELECT name FROM manufacturers ORDER BY name")]
    return {"application": APP_NAME, "status": "development", "firmware_records": count,
            "source_records": sources, "device_records": devices, "manufacturers": manufacturers}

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
    destination = UPLOAD_DIR / f"{uuid.uuid4().hex}_{safe_name}"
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

def get_local_networks():
    if os.name != "nt":
        raise HTTPException(501, "A busca automática está implementada para Windows nesta versão.")
    try:
        raw = subprocess.run(["ipconfig"], capture_output=True, text=True, timeout=8,
                             encoding="mbcs", errors="replace").stdout
    except Exception as exc:
        raise HTTPException(500, f"Não foi possível consultar interfaces de rede: {exc}")
    ips = re.findall(r"(?:IPv4 Address|Endereço IPv4)[^:\n]*:\s*([0-9.]+)", raw, re.I)
    masks = re.findall(r"(?:Subnet Mask|Máscara de Sub-rede)[^:\n]*:\s*([0-9.]+)", raw, re.I)
    networks = []
    for ip, mask in zip(ips, masks):
        try:
            iface = ipaddress.IPv4Interface(f"{ip}/{mask}")
            if not iface.ip.is_loopback and not iface.ip.is_link_local and iface.network.num_addresses <= 1024:
                networks.append({"ip": str(iface.ip), "network": iface.network})
        except ValueError:
            continue
    if not networks:
        raise HTTPException(400, "Não encontrei uma rede IPv4 local adequada. Verifique o cabo/Wi-Fi e a configuração IP.")
    return networks

def ping_host(ip):
    try:
        p = subprocess.run(["ping", "-n", "1", "-w", "350", str(ip)],
                           stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, timeout=1.5)
        return p.returncode == 0
    except Exception:
        return False

def read_arp_table():
    try:
        raw = subprocess.run(["arp", "-a"], capture_output=True, text=True, timeout=5,
                             encoding="mbcs", errors="replace").stdout
    except Exception:
        return {}
    found = {}
    for line in raw.splitlines():
        match = re.search(r"\b(\d{1,3}(?:\.\d{1,3}){3})\s+([0-9a-f]{2}(?:[-:][0-9a-f]{2}){5})\b", line, re.I)
        if match:
            mac = match.group(2).replace("-", ":").upper()
            if mac != "FF:FF:FF:FF:FF:FF":
                found[match.group(1)] = mac
    return found

@app.post("/api/network/scan")
def scan_network():
    networks = get_local_networks()
    scanned = set()
    for item in networks:
        hosts = list(item["network"].hosts())
        if len(hosts) > 1022:
            raise HTTPException(400, "A rede é muito grande para varredura automática. Use uma sub-rede menor.")
        scanned.update(str(ip) for ip in hosts)
    with ThreadPoolExecutor(max_workers=64) as pool:
        futures = [pool.submit(ping_host, ip) for ip in scanned]
        for future in as_completed(futures):
            future.result()
    arp = read_arp_table()
    results = []
    for ip, mac in sorted(arp.items(), key=lambda x: tuple(int(v) for v in x[0].split("."))):
        if any(ipaddress.IPv4Address(ip) in n["network"] for n in networks):
            results.append({"ip_address": ip, "mac_address": mac})
    with db() as conn:
        for item in results:
            conn.execute("""INSERT INTO devices(mac_address,ip_address,label,notes)
                VALUES(?,?,?,?) ON CONFLICT(mac_address) DO UPDATE SET
                ip_address=excluded.ip_address, updated_at=CURRENT_TIMESTAMP""",
                (item["mac_address"], item["ip_address"], "Encontrado na rede", "Detectado por varredura local"))
    return {"networks": [{"ip":n["ip"],"cidr":str(n["network"])} for n in networks],
            "count": len(results), "devices": results,
            "message": "Varredura concluída. A tabela ARP mostra dispositivos que responderam ou foram aprendidos pela rede."}

@app.get("/api/devices")
def list_devices(q: str = ""):
    with db() as conn:
        if q.strip():
            term = f"%{q.strip()}%"
            rows = conn.execute("""SELECT * FROM devices WHERE mac_address LIKE ? OR ip_address LIKE ?
                OR label LIKE ? OR model LIKE ? ORDER BY updated_at DESC""",
                (term, term, term, term)).fetchall()
        else:
            rows = conn.execute("SELECT * FROM devices ORDER BY updated_at DESC").fetchall()
    return [dict(r) for r in rows]

@app.post("/api/devices")
def add_device(mac_address: str = Form(...), ip_address: str = Form(""),
               manufacturer: str = Form(""), model: str = Form(""),
               label: str = Form(""), notes: str = Form("")):
    mac = mac_address.strip().replace("-", ":").upper()
    if not MAC_RE.match(mac):
        raise HTTPException(400, "MAC inválido. Use o formato AA:BB:CC:DD:EE:FF.")
    if ip_address.strip():
        try:
            ipaddress.IPv4Address(ip_address.strip())
        except ValueError:
            raise HTTPException(400, "Endereço IPv4 inválido.")
    if manufacturer and manufacturer not in MANUFACTURERS:
        raise HTTPException(400, "Fabricante não cadastrado.")
    with db() as conn:
        conn.execute("""INSERT INTO devices(mac_address,ip_address,manufacturer,model,label,notes)
            VALUES(?,?,?,?,?,?) ON CONFLICT(mac_address) DO UPDATE SET
            ip_address=excluded.ip_address,manufacturer=excluded.manufacturer,model=excluded.model,
            label=excluded.label,notes=excluded.notes,updated_at=CURRENT_TIMESTAMP""",
            (mac, ip_address.strip(), manufacturer, model.strip(), label.strip(), notes.strip()))
    return {"message": "MAC cadastrado/atualizado.", "mac_address": mac}

@app.get("/api/network/interfaces")
def network_interfaces():
    return [{"ip":n["ip"],"cidr":str(n["network"])} for n in get_local_networks()]

if __name__ == "__main__":
    init_db()
    threading.Timer(1.2, lambda: webbrowser.open("http://127.0.0.1:8765")).start()
    uvicorn.run(app, host="127.0.0.1", port=8765, log_level="info")
