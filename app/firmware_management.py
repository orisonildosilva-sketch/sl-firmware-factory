"""Firmware deployment planning and compatibility checks.

This module deliberately does not issue firmware commands to OLTs/ONUs.
It stores catalog metadata, validates SHA-256 and creates auditable dry-run
tasks until a vendor/model-specific procedure has been verified.
"""
import hashlib
import ipaddress
import os
import re
import sqlite3
from ftplib import FTP, FTP_TLS, all_errors
from pathlib import Path

from fastapi import APIRouter, File, Form, HTTPException, UploadFile

router = APIRouter(prefix="/api/firmware-management", tags=["Firmware management"])
DATA_DIR = Path(os.environ.get("LOCALAPPDATA", str(Path.home()))) / "SemLimite" / "SLFirmwareFactory"
DB_PATH = DATA_DIR / "sl_firmware_factory.db"
FIRMWARE_DIR = DATA_DIR / "firmware"
MAX_UPLOAD = 1024 * 1024 * 1024
ALLOWED_EXTENSIONS = {".bin", ".img", ".rom", ".trx", ".chk", ".dat", ".zip", ".gz", ".tar"}
VENDORS = {"FiberHome", "Huawei", "ZTE", "VSOL", "Intelbras", "TP-Link"}


def connect():
    DATA_DIR.mkdir(parents=True, exist_ok=True)
    FIRMWARE_DIR.mkdir(parents=True, exist_ok=True)
    conn = sqlite3.connect(DB_PATH)
    conn.row_factory = sqlite3.Row
    conn.execute("PRAGMA foreign_keys=ON")
    return conn


def ensure_schema():
    with connect() as conn:
        conn.execute("""CREATE TABLE IF NOT EXISTS firmware_catalog (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            vendor TEXT NOT NULL, model TEXT NOT NULL,
            hardware_revision TEXT NOT NULL DEFAULT '',
            version TEXT NOT NULL, file_name TEXT NOT NULL,
            file_path TEXT NOT NULL, sha256 TEXT NOT NULL UNIQUE,
            size_bytes INTEGER NOT NULL, validation_status TEXT NOT NULL DEFAULT 'Pendente',
            notes TEXT NOT NULL DEFAULT '', created_at TEXT DEFAULT CURRENT_TIMESTAMP
        )""")
        conn.execute("""CREATE TABLE IF NOT EXISTS ftp_profiles (
            id INTEGER PRIMARY KEY AUTOINCREMENT, name TEXT NOT NULL,
            host TEXT NOT NULL, port INTEGER NOT NULL DEFAULT 21,
            username TEXT NOT NULL, remote_dir TEXT NOT NULL DEFAULT '/',
            use_tls INTEGER NOT NULL DEFAULT 0,
            created_at TEXT DEFAULT CURRENT_TIMESTAMP
        )""")
        conn.execute("""CREATE TABLE IF NOT EXISTS firmware_tasks (
            id INTEGER PRIMARY KEY AUTOINCREMENT, name TEXT NOT NULL,
            firmware_id INTEGER NOT NULL, ftp_profile_id INTEGER,
            target_scope TEXT NOT NULL, target_ids TEXT NOT NULL,
            status TEXT NOT NULL DEFAULT 'Validação pendente',
            execution_mode TEXT NOT NULL DEFAULT 'SIMULAÇÃO',
            result_summary TEXT NOT NULL DEFAULT '',
            created_at TEXT DEFAULT CURRENT_TIMESTAMP,
            FOREIGN KEY(firmware_id) REFERENCES firmware_catalog(id),
            FOREIGN KEY(ftp_profile_id) REFERENCES ftp_profiles(id)
        )""")
        conn.execute("""CREATE TABLE IF NOT EXISTS firmware_task_events (
            id INTEGER PRIMARY KEY AUTOINCREMENT, task_id INTEGER NOT NULL,
            event TEXT NOT NULL, details TEXT NOT NULL DEFAULT '',
            created_at TEXT DEFAULT CURRENT_TIMESTAMP,
            FOREIGN KEY(task_id) REFERENCES firmware_tasks(id)
        )""")
        # Additive migrations preserve the existing ONU inventory and its rows.
        columns = {r["name"] for r in conn.execute("PRAGMA table_info(onu_assets)")}
        if columns:
            for name, declaration in (
                ("hardware_revision", "TEXT NOT NULL DEFAULT ''"),
                ("firmware_version", "TEXT NOT NULL DEFAULT ''"),
            ):
                if name not in columns:
                    conn.execute(f"ALTER TABLE onu_assets ADD COLUMN {name} {declaration}")


def sha256_file(path):
    digest = hashlib.sha256()
    with Path(path).open("rb") as source:
        for chunk in iter(lambda: source.read(1024 * 1024), b""):
            digest.update(chunk)
    return digest.hexdigest()


def record_event(conn, task_id, event, details=""):
    conn.execute("INSERT INTO firmware_task_events(task_id,event,details) VALUES(?,?,?)",
                 (task_id, event, details))


@router.get("/firmwares")
def list_firmwares():
    ensure_schema()
    with connect() as conn:
        return [dict(r) for r in conn.execute(
            "SELECT id,vendor,model,hardware_revision,version,file_name,sha256,size_bytes,validation_status,notes,created_at FROM firmware_catalog ORDER BY id DESC"
        )]


@router.post("/firmwares")
async def upload_firmware(
    vendor: str = Form(...), model: str = Form(...), version: str = Form(...),
    hardware_revision: str = Form(""), notes: str = Form(""),
    file: UploadFile = File(...)
):
    ensure_schema()
    if vendor not in VENDORS or not model.strip() or not version.strip():
        raise HTTPException(400, "Fabricante, modelo e versão de destino são obrigatórios.")
    original = Path(file.filename or "").name
    if Path(original).suffix.lower() not in ALLOWED_EXTENSIONS:
        raise HTTPException(400, "Extensão de firmware não permitida.")
    safe_name = re.sub(r"[^A-Za-z0-9._-]", "_", original)
    destination = FIRMWARE_DIR / (os.urandom(12).hex() + "_" + safe_name)
    digest, size = hashlib.sha256(), 0
    try:
        with destination.open("wb") as output:
            while True:
                chunk = await file.read(1024 * 1024)
                if not chunk:
                    break
                size += len(chunk)
                if size > MAX_UPLOAD:
                    raise HTTPException(413, "Arquivo excede 1 GB.")
                digest.update(chunk)
                output.write(chunk)
    except Exception:
        destination.unlink(missing_ok=True)
        raise
    finally:
        await file.close()
    sha = digest.hexdigest()
    try:
        with connect() as conn:
            cur = conn.execute("""INSERT INTO firmware_catalog
                (vendor,model,hardware_revision,version,file_name,file_path,sha256,size_bytes,notes)
                VALUES(?,?,?,?,?,?,?,?,?)""",
                (vendor,model.strip(),hardware_revision.strip(),version.strip(),safe_name,
                 str(destination),sha,size,notes.strip()))
            return {"id":cur.lastrowid,"sha256":sha,"size_bytes":size,
                    "validation_status":"Pendente","message":"Arquivo armazenado e SHA-256 calculado. Compatibilidade ainda não certificada."}
    except sqlite3.IntegrityError:
        destination.unlink(missing_ok=True)
        raise HTTPException(409, "Este arquivo já está cadastrado (SHA-256 duplicado).")


@router.get("/ftp-profiles")
def list_ftp_profiles():
    ensure_schema()
    with connect() as conn:
        return [dict(r) for r in conn.execute(
            "SELECT id,name,host,port,username,remote_dir,use_tls,created_at FROM ftp_profiles ORDER BY name"
        )]


@router.post("/ftp-profiles")
def save_ftp_profile(
    name: str = Form(...), host: str = Form(...), username: str = Form(...),
    remote_dir: str = Form("/"), port: int = Form(21), use_tls: bool = Form(False)
):
    ensure_schema()
    host = host.strip()
    if not name.strip() or not username.strip() or not host or not (1 <= port <= 65535):
        raise HTTPException(400, "Informe nome, servidor, usuário e porta válidos.")
    if any(ch in host for ch in "/\\\\@"):
        raise HTTPException(400, "Host FTP inválido.")
    with connect() as conn:
        cur = conn.execute("""INSERT INTO ftp_profiles(name,host,port,username,remote_dir,use_tls)
            VALUES(?,?,?,?,?,?)""",
            (name.strip(),host,port,username.strip(),remote_dir.strip() or "/",int(use_tls)))
        return {"id":cur.lastrowid,"message":"Perfil salvo. A senha não é armazenada."}


@router.post("/ftp-profiles/{profile_id}/test")
def test_ftp_profile(profile_id: int, password: str = Form(...)):
    ensure_schema()
    with connect() as conn:
        profile = conn.execute("SELECT * FROM ftp_profiles WHERE id=?", (profile_id,)).fetchone()
    if not profile:
        raise HTTPException(404, "Perfil FTP não encontrado.")
    # Credentials are supplied for this test only and are never written to SQLite or logs.
    client = FTP_TLS() if profile["use_tls"] else FTP()
    try:
        client.connect(profile["host"], profile["port"], timeout=8)
        client.login(profile["username"], password)
        if profile["use_tls"]:
            client.prot_p()
        client.cwd(profile["remote_dir"])
        return {"connected":True,"host":profile["host"],"remote_dir":profile["remote_dir"],
                "message":"Conexão e acesso ao diretório confirmados. Nenhum arquivo foi enviado."}
    except all_errors as exc:
        raise HTTPException(502, f"Falha no teste FTP: {type(exc).__name__}")
    finally:
        try:
            client.quit()
        except Exception:
            try:
                client.close()
            except Exception:
                pass


@router.post("/tasks")
def create_task(
    name: str = Form(...), firmware_id: int = Form(...),
    target_scope: str = Form(...), target_ids: str = Form(...),
    ftp_profile_id: int = Form(0)
):
    ensure_schema()
    if target_scope not in {"onu", "pon"}:
        raise HTTPException(400, "Escopo deve ser ONU individual ou porta PON.")
    ftp_profile_id = ftp_profile_id or None
    ids = [x.strip() for x in target_ids.split(",") if x.strip()]
    if not ids or len(ids) > 500 or any(not x.isdigit() for x in ids):
        raise HTTPException(400, "Informe IDs válidos (máximo 500).")
    with connect() as conn:
        firmware = conn.execute("SELECT * FROM firmware_catalog WHERE id=?", (firmware_id,)).fetchone()
        if not firmware:
            raise HTTPException(404, "Firmware não encontrado.")
        if not Path(firmware["file_path"]).is_file():
            raise HTTPException(409, "Arquivo de firmware não está disponível.")
        actual = sha256_file(firmware["file_path"])
        if actual != firmware["sha256"]:
            raise HTTPException(409, "SHA-256 do arquivo diverge do cadastro.")
        if ftp_profile_id and not conn.execute("SELECT 1 FROM ftp_profiles WHERE id=?", (ftp_profile_id,)).fetchone():
            raise HTTPException(404, "Perfil FTP não encontrado.")
        if target_scope == "onu":
            marks = ",".join("?" for _ in ids)
            targets = conn.execute(f"""SELECT n.id,n.model,n.hardware_revision,n.firmware_version,o.vendor,o.model AS olt_model
                FROM onu_assets n JOIN olt_assets o ON o.id=n.olt_id WHERE n.id IN ({marks})""", ids).fetchall()
            if len(targets) != len(set(ids)):
                raise HTTPException(400, "Uma ou mais ONUs não foram encontradas.")
            incompatible = [str(t["id"]) for t in targets if
                t["vendor"].strip().lower() != firmware["vendor"].strip().lower() or
                t["model"].strip().lower() != firmware["model"].strip().lower() or
                (firmware["hardware_revision"] and t["hardware_revision"].strip().lower() != firmware["hardware_revision"].strip().lower())]
            if incompatible:
                raise HTTPException(409, "Compatibilidade não confirmada para ONU(s): " + ", ".join(incompatible))
        else:
            raise HTTPException(501, "Seleção por PON será habilitada após vincular e validar os inventários de portas PON.")
        cur = conn.execute("""INSERT INTO firmware_tasks(name,firmware_id,ftp_profile_id,target_scope,target_ids,status,execution_mode,result_summary)
            VALUES(?,?,?,?,?,'Aguardando validação técnica','SIMULAÇÃO','Nenhum firmware foi transferido; procedimento do fabricante ainda não foi liberado.')""",
            (name.strip(),firmware_id,ftp_profile_id,target_scope,",".join(ids)))
        task_id = cur.lastrowid
        record_event(conn,task_id,"CRIADA","Tarefa em modo de simulação; sem transferência ou reinicialização.")
        return {"id":task_id,"status":"Aguardando validação técnica","execution_mode":"SIMULAÇÃO",
                "message":"Tarefa criada. Nenhum comando foi enviado à OLT/ONU."}


@router.get("/tasks")
def list_tasks():
    ensure_schema()
    with connect() as conn:
        return [dict(r) for r in conn.execute("""SELECT t.*,f.vendor,f.model,f.version
            FROM firmware_tasks t JOIN firmware_catalog f ON f.id=t.firmware_id ORDER BY t.id DESC""")]


@router.get("/tasks/{task_id}/events")
def task_events(task_id: int):
    ensure_schema()
    with connect() as conn:
        if not conn.execute("SELECT 1 FROM firmware_tasks WHERE id=?", (task_id,)).fetchone():
            raise HTTPException(404, "Tarefa não encontrada.")
        return [dict(r) for r in conn.execute(
            "SELECT * FROM firmware_task_events WHERE task_id=? ORDER BY id", (task_id,)
        )]
