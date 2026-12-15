"""Persistent read-only asset registry for OLTs and ONUs/ONTs."""
import ipaddress
import os
import re
import sqlite3
from pathlib import Path

from fastapi import APIRouter, Form, HTTPException

router = APIRouter(prefix="/api/assets", tags=["Asset registry"])
DATA_DIR = Path(os.environ.get("LOCALAPPDATA", str(Path.home()))) / "SemLimite" / "SLFirmwareFactory"
DB_PATH = DATA_DIR / "sl_firmware_factory.db"
VENDORS = {"ZTE", "Huawei", "FiberHome", "VSOL", "Intelbras", "TP-Link"}
MAC_RE = re.compile(r"^(?:[0-9A-Fa-f]{2}[:-]){5}[0-9A-Fa-f]{2}$")

def connect():
    DATA_DIR.mkdir(parents=True, exist_ok=True)
    conn = sqlite3.connect(DB_PATH)
    conn.row_factory = sqlite3.Row
    return conn

def ensure_schema():
    with connect() as conn:
        conn.execute("""CREATE TABLE IF NOT EXISTS olt_assets (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            name TEXT NOT NULL,
            vendor TEXT NOT NULL,
            model TEXT NOT NULL,
            management_ip TEXT NOT NULL UNIQUE,
            pop TEXT NOT NULL DEFAULT '',
            firmware_version TEXT NOT NULL DEFAULT '',
            notes TEXT NOT NULL DEFAULT '',
            created_at TEXT DEFAULT CURRENT_TIMESTAMP,
            updated_at TEXT DEFAULT CURRENT_TIMESTAMP
        )""")
        conn.execute("""CREATE TABLE IF NOT EXISTS onu_assets (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            olt_id INTEGER NOT NULL,
            serial_number TEXT NOT NULL,
            mac_address TEXT NOT NULL DEFAULT '',
            model TEXT NOT NULL DEFAULT '',
            pon_port TEXT NOT NULL DEFAULT '',
            ip_address TEXT NOT NULL DEFAULT '',
            status TEXT NOT NULL DEFAULT 'Não verificado',
            rx_power_dbm TEXT NOT NULL DEFAULT '',
            customer_ref TEXT NOT NULL DEFAULT '',
            notes TEXT NOT NULL DEFAULT '',
            created_at TEXT DEFAULT CURRENT_TIMESTAMP,
            updated_at TEXT DEFAULT CURRENT_TIMESTAMP,
            FOREIGN KEY(olt_id) REFERENCES olt_assets(id) ON DELETE RESTRICT,
            UNIQUE(olt_id, serial_number)
        )""")
        conn.execute("""CREATE TABLE IF NOT EXISTS asset_audit (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            action TEXT NOT NULL,
            asset_type TEXT NOT NULL,
            asset_id INTEGER NOT NULL,
            summary TEXT NOT NULL,
            created_at TEXT DEFAULT CURRENT_TIMESTAMP
        )""")

def private_ip(value):
    try:
        address = ipaddress.ip_address(value.strip())
    except ValueError:
        raise HTTPException(400, "Endereço IP inválido.")
    if not address.is_private:
        raise HTTPException(400, "Use o IP privado da rede de gerenciamento.")
    return str(address)

@router.get("/olts")
def list_olts():
    ensure_schema()
    with connect() as conn:
        rows = conn.execute("""SELECT o.*, COUNT(n.id) AS onu_count
            FROM olt_assets o LEFT JOIN onu_assets n ON n.olt_id=o.id
            GROUP BY o.id ORDER BY o.pop, o.name""").fetchall()
        return [dict(row) for row in rows]

@router.post("/olts")
def add_olt(
    name: str = Form(...), vendor: str = Form(...), model: str = Form(...),
    management_ip: str = Form(...), pop: str = Form(""),
    firmware_version: str = Form(""), notes: str = Form("")
):
    ensure_schema()
    name, model = name.strip(), model.strip()
    if not name or not model:
        raise HTTPException(400, "Nome e modelo são obrigatórios.")
    if vendor not in VENDORS:
        raise HTTPException(400, "Fabricante não suportado.")
    ip = private_ip(management_ip)
    with connect() as conn:
        try:
            cur = conn.execute("""INSERT INTO olt_assets
                (name,vendor,model,management_ip,pop,firmware_version,notes)
                VALUES(?,?,?,?,?,?,?)""",
                (name,vendor,model,ip,pop.strip(),firmware_version.strip(),notes.strip()))
        except sqlite3.IntegrityError:
            raise HTTPException(409, "Já existe uma OLT cadastrada com este IP.")
        asset_id = cur.lastrowid
        conn.execute("INSERT INTO asset_audit(action,asset_type,asset_id,summary) VALUES(?,?,?,?)",
                     ("CADASTRO","OLT",asset_id,f"{vendor} {model} · {name} · {ip}"))
    return {"id": asset_id, "message": "OLT cadastrada no inventário."}

@router.get("/onus")
def list_onus(olt_id: int = 0):
    ensure_schema()
    with connect() as conn:
        if olt_id:
            rows = conn.execute("""SELECT n.*,o.name AS olt_name,o.management_ip
                FROM onu_assets n JOIN olt_assets o ON o.id=n.olt_id
                WHERE n.olt_id=? ORDER BY n.pon_port,n.serial_number""",(olt_id,)).fetchall()
        else:
            rows = conn.execute("""SELECT n.*,o.name AS olt_name,o.management_ip
                FROM onu_assets n JOIN olt_assets o ON o.id=n.olt_id
                ORDER BY o.name,n.pon_port,n.serial_number""").fetchall()
        return [dict(row) for row in rows]

@router.post("/onus")
def add_onu(
    olt_id: int = Form(...), serial_number: str = Form(...),
    mac_address: str = Form(""), model: str = Form(""),
    pon_port: str = Form(""), ip_address: str = Form(""),
    status: str = Form("Não verificado"), rx_power_dbm: str = Form(""),
    customer_ref: str = Form(""), notes: str = Form("")
):
    ensure_schema()
    serial = serial_number.strip()
    if not serial or len(serial) > 128:
        raise HTTPException(400, "Informe o número de série da ONU/ONT.")
    mac = mac_address.strip().replace("-", ":").upper()
    if mac and not MAC_RE.fullmatch(mac):
        raise HTTPException(400, "MAC address inválido.")
    ip = private_ip(ip_address) if ip_address.strip() else ""
    if status not in {"Online","Offline","Não autorizado","Não verificado","Sinal baixo","Atenção"}:
        raise HTTPException(400, "Status inválido.")
    with connect() as conn:
        if not conn.execute("SELECT 1 FROM olt_assets WHERE id=?",(olt_id,)).fetchone():
            raise HTTPException(404, "OLT não encontrada. Cadastre a OLT primeiro.")
        try:
            cur = conn.execute("""INSERT INTO onu_assets
                (olt_id,serial_number,mac_address,model,pon_port,ip_address,status,rx_power_dbm,customer_ref,notes)
                VALUES(?,?,?,?,?,?,?,?,?,?)""",
                (olt_id,serial,mac,model.strip(),pon_port.strip(),ip,status,rx_power_dbm.strip(),customer_ref.strip(),notes.strip()))
        except sqlite3.IntegrityError:
            raise HTTPException(409, "Este número de série já está cadastrado nesta OLT.")
        asset_id=cur.lastrowid
        conn.execute("INSERT INTO asset_audit(action,asset_type,asset_id,summary) VALUES(?,?,?,?)",
                     ("CADASTRO","ONU",asset_id,f"Serial {serial} · OLT #{olt_id}"))
    return {"id":asset_id,"message":"ONU/ONT cadastrada no inventário."}

@router.get("/audit")
def list_audit(limit: int = 100):
    ensure_schema()
    limit=max(1,min(limit,500))
    with connect() as conn:
        rows=conn.execute("SELECT * FROM asset_audit ORDER BY id DESC LIMIT ?",(limit,)).fetchall()
        return [dict(row) for row in rows]
