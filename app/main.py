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
import json
import tempfile
import urllib.request
import urllib.parse
import uuid
import webbrowser
import shutil
import xml.etree.ElementTree as ET
from concurrent.futures import ThreadPoolExecutor, as_completed

import uvicorn
from fastapi import FastAPI, File, Form, HTTPException, UploadFile
from fastapi.responses import FileResponse, HTMLResponse
from fastapi.staticfiles import StaticFiles
from olt_inventory import router as olt_inventory_router
from asset_registry import router as asset_registry_router
from firmware_management import router as firmware_management_router

APP_NAME = "SL Firmware Factory"
APP_VERSION = "0.7.0"
UPDATE_MANIFEST_URL = "https://raw.githubusercontent.com/orisonildosilva-sketch/sl-firmware-factory-updates/main/latest.json"
UPDATE_RELEASE_PREFIX = "https://github.com/orisonildosilva-sketch/sl-firmware-factory-updates/releases/download/"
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
app.include_router(olt_inventory_router)
app.include_router(asset_registry_router)
app.include_router(firmware_management_router)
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
    return {"application": APP_NAME, "status": "development", "version": APP_VERSION, "firmware_records": count,
            "source_records": sources, "device_records": devices, "manufacturers": manufacturers}


def read_update_manifest():
    request = urllib.request.Request(UPDATE_MANIFEST_URL, headers={"User-Agent": "SL-Firmware-Factory-Updater/1"})
    try:
        with urllib.request.urlopen(request, timeout=12) as response:
            raw = response.read(128 * 1024)
        manifest = json.loads(raw.decode("utf-8"))
    except Exception as exc:
        raise HTTPException(502, f"Não foi possível consultar o servidor de atualizações: {exc}")
    if manifest.get("application") != APP_NAME:
        raise HTTPException(502, "Manifesto de atualização inválido.")
    return manifest

@app.get("/api/updates/check")
def check_updates():
    manifest = read_update_manifest()
    latest = str(manifest.get("version", ""))
    if not re.fullmatch(r"\\d+\\.\\d+\\.\\d+", latest):
        raise HTTPException(502, "Versão publicada inválida.")
    current_parts = tuple(int(x) for x in APP_VERSION.split("."))
    latest_parts = tuple(int(x) for x in latest.split("."))
    available = latest_parts > current_parts and manifest.get("published") is True
    return {"current_version": APP_VERSION, "latest_version": latest,
            "update_available": available, "published": manifest.get("published") is True,
            "release_notes": str(manifest.get("release_notes", "")),
            "package_url": manifest.get("package_url") if available else None,
            "sha256": manifest.get("sha256") if available else None}

@app.post("/api/updates/install")
def install_update():
    if os.name != "nt":
        raise HTTPException(501, "A instalação automática está disponível somente no Windows.")
    manifest = read_update_manifest()
    latest = str(manifest.get("version", ""))
    if not re.fullmatch(r"\\d+\\.\\d+\\.\\d+", latest) or tuple(map(int, latest.split("."))) <= tuple(map(int, APP_VERSION.split("."))):
        raise HTTPException(400, "Não há uma versão mais recente para instalar.")
    if manifest.get("published") is not True:
        raise HTTPException(409, "A atualização ainda não foi publicada.")
    url = manifest.get("package_url")
    digest_expected = str(manifest.get("sha256", "")).lower()
    if not isinstance(url, str) or not url.startswith(UPDATE_RELEASE_PREFIX) or not re.fullmatch(r"[a-f0-9]{64}", digest_expected):
        raise HTTPException(502, "Pacote ou hash de atualização inválido.")
    parsed = urllib.parse.urlparse(url)
    if parsed.scheme != "https" or parsed.netloc != "github.com":
        raise HTTPException(502, "Origem do pacote não autorizada.")
    installer_path = Path(tempfile.gettempdir()) / f"SL_Firmware_Factory_Update_{latest}.exe"
    digest = hashlib.sha256()
    total = 0
    try:
        request = urllib.request.Request(url, headers={"User-Agent": "SL-Firmware-Factory-Updater/1"})
        with urllib.request.urlopen(request, timeout=60) as response, installer_path.open("wb") as target:
            while True:
                chunk = response.read(1024 * 1024)
                if not chunk:
                    break
                total += len(chunk)
                if total > 300 * 1024 * 1024:
                    raise ValueError("O instalador excede o limite de 300 MB.")
                digest.update(chunk)
                target.write(chunk)
        if digest.hexdigest() != digest_expected:
            installer_path.unlink(missing_ok=True)
            raise HTTPException(400, "A validação SHA-256 falhou. A instalação foi cancelada.")
        subprocess.Popen([str(installer_path), "/VERYSILENT", "/SUPPRESSMSGBOXES", "/NORESTART", "/CLOSEAPPLICATIONS", "/RESTARTAPPLICATIONS"])
        threading.Timer(1.5, lambda: os._exit(0)).start()
        return {"message": "Atualização validada. O instalador será iniciado e o programa será fechado."}
    except HTTPException:
        raise
    except Exception as exc:
        installer_path.unlink(missing_ok=True)
        raise HTTPException(502, f"Falha ao baixar ou iniciar a atualização: {exc}")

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

def run_powershell_json(command, timeout=12):
    """Run a read-only Windows network query and decode its JSON output."""
    try:
        proc = subprocess.run(
            ["powershell.exe", "-NoProfile", "-NonInteractive", "-ExecutionPolicy", "Bypass", "-Command", command],
            capture_output=True, text=True, timeout=timeout, encoding="utf-8", errors="replace"
        )
        if proc.returncode != 0 or not proc.stdout.strip():
            return []
        data = json.loads(proc.stdout.strip())
        return data if isinstance(data, list) else [data]
    except Exception:
        return []


def get_local_networks():
    if os.name != "nt":
        raise HTTPException(501, "A busca automática está disponível somente no Windows.")
    networks = []
    # Query Windows IP interfaces directly instead of pairing localized ipconfig lines.
    rows = run_powershell_json(
        "Get-NetIPAddress -AddressFamily IPv4 -AddressState Preferred | "
        "Where-Object { $_.IPAddress -notlike '127.*' -and $_.IPAddress -notlike '169.254.*' } | "
        "Select-Object IPAddress,PrefixLength,InterfaceAlias | ConvertTo-Json -Compress"
    )
    for row in rows:
        try:
            iface = ipaddress.IPv4Interface(f"{row['IPAddress']}/{int(row['PrefixLength'])}")
            if iface.ip.is_loopback or iface.ip.is_link_local or iface.network.num_addresses > 1024:
                continue
            networks.append({"ip": str(iface.ip), "network": iface.network,
                             "interface": str(row.get("InterfaceAlias", "Interface"))})
        except (KeyError, ValueError, TypeError):
            continue
    # Fallback for Windows installations where the NetTCPIP PowerShell module is unavailable.
    if not networks:
        try:
            raw = subprocess.run(["ipconfig"], capture_output=True, text=True, timeout=8,
                                 encoding="mbcs", errors="replace").stdout
            ips = re.findall(r"(?:IPv4 Address|Endereço IPv4)[^:\\n]*:\\s*([0-9.]+)", raw, re.I)
            masks = re.findall(r"(?:Subnet Mask|Máscara de Sub-rede)[^:\\n]*:\\s*([0-9.]+)", raw, re.I)
            for ip, mask in zip(ips, masks):
                iface = ipaddress.IPv4Interface(f"{ip}/{mask}")
                if not iface.ip.is_loopback and not iface.ip.is_link_local and iface.network.num_addresses <= 1024:
                    networks.append({"ip": str(iface.ip), "network": iface.network, "interface": "ipconfig"})
        except Exception:
            pass
    # De-duplicate interfaces that report the same subnet.
    unique = {}
    for item in networks:
        unique[(item["ip"], str(item["network"]))] = item
    networks = list(unique.values())
    if not networks:
        raise HTTPException(400, "Não encontrei uma rede IPv4 local adequada. Verifique a conexão e o endereço IP do computador.")
    return networks


def ping_host(ip):
    try:
        subprocess.run(["ping", "-n", "1", "-w", "700", str(ip)],
                       stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, timeout=2)
        # Ping is used to populate the Windows neighbor/ARP cache; a device need not answer ICMP.
        return True
    except Exception:
        return False


def read_arp_table():
    found = {}
    # Get-NetNeighbor reads the Windows IPv4 neighbor cache, including entries not printed
    # by arp.exe on some Windows builds/locales.
    rows = run_powershell_json(
        "Get-NetNeighbor -AddressFamily IPv4 | "
        "Where-Object { $_.State -notin @('Incomplete','Unreachable') -and $_.LinkLayerAddress -match '^([0-9A-Fa-f]{2}[:-]){5}[0-9A-Fa-f]{2}$' } | "
        "Select-Object IPAddress,LinkLayerAddress | ConvertTo-Json -Compress",
        timeout=8
    )
    for row in rows:
        try:
            ip = str(ipaddress.IPv4Address(row["IPAddress"]))
            mac = str(row["LinkLayerAddress"]).replace("-", ":").upper()
            if MAC_RE.match(mac) and mac != "FF:FF:FF:FF:FF:FF":
                found[ip] = mac
        except (KeyError, ValueError, TypeError):
            continue
    # Merge arp.exe as a compatibility fallback.
    try:
        raw = subprocess.run(["arp", "-a"], capture_output=True, text=True, timeout=5,
                             encoding="mbcs", errors="replace").stdout
        for line in raw.splitlines():
            match = re.search(r"\\b(\\d{1,3}(?:\\.\\d{1,3}){3})\\s+([0-9a-f]{2}(?:[-:][0-9a-f]{2}){5})\\b", line, re.I)
            if match:
                mac = match.group(2).replace("-", ":").upper()
                if MAC_RE.match(mac) and mac != "FF:FF:FF:FF:FF:FF":
                    found[match.group(1)] = mac
    except Exception:
        pass
    return found


@app.post("/api/network/scan")
def scan_network():
    networks = get_local_networks()
    scanned = set()
    for item in networks:
        hosts = list(item["network"].hosts())
        if len(hosts) > 1022:
            raise HTTPException(400, f"A rede {item['network']} é grande demais para varredura automática. Use uma sub-rede menor.")
        scanned.update(str(ip) for ip in hosts)
    # Populate the neighbor cache with a concurrent sweep, then collect Windows neighbor entries.
    with ThreadPoolExecutor(max_workers=96) as pool:
        list(pool.map(ping_host, scanned))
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
    return {"networks": [{"ip":n["ip"],"cidr":str(n["network"]), "interface": n["interface"]} for n in networks],
            "count": len(results), "devices": results,
            "message": "Varredura concluída usando o cache de vizinhos IPv4 do Windows e a tabela ARP."}


@app.post("/api/network/discover")
def discover_network(target: str = Form("")):
    """Read-only discovery of a private IPv4 range; Nmap is optional."""
    if os.name != "nt":
        raise HTTPException(501, "A descoberta automática está disponível no Windows.")
    if target.strip():
        try:
            network = ipaddress.ip_network(target.strip(), strict=False)
        except ValueError:
            raise HTTPException(400, "Informe uma faixa IPv4 válida, por exemplo 192.168.10.0/24.")
        if not isinstance(network, ipaddress.IPv4Network) or not network.is_private:
            raise HTTPException(400, "Informe somente uma faixa IPv4 privada da sua rede.")
        if network.num_addresses > 4096:
            raise HTTPException(400, "Limite de 4096 endereços por varredura. Divida em sub-redes menores.")
        networks = [{"ip": "", "network": network, "interface": "Faixa informada"}]
    else:
        networks = get_local_networks()
    found = {}
    nmap = shutil.which("nmap")
    method = "Nmap + ARP" if nmap else "Windows ARP"
    if nmap:
        for item in networks:
            try:
                proc = subprocess.run([nmap, "-sn", "-n", "-oX", "-", str(item["network"])],
                                      capture_output=True, text=True, timeout=180)
                if proc.returncode not in (0, 1):
                    continue
                root = ET.fromstring(proc.stdout)
                for host in root.findall("host"):
                    state = host.find("status")
                    if state is not None and state.get("state") != "up":
                        continue
                    ip = next((a.get("addr") for a in host.findall("address") if a.get("addrtype") == "ipv4"), None)
                    mac = next((a.get("addr") for a in host.findall("address") if a.get("addrtype") == "mac"), "")
                    if ip:
                        found[ip] = {"ip_address": ip, "mac_address": mac.upper()}
            except (subprocess.TimeoutExpired, ET.ParseError, OSError):
                continue
    else:
        for item in networks:
            hosts = list(item["network"].hosts())
            with ThreadPoolExecutor(max_workers=96) as pool:
                list(pool.map(ping_host, hosts))
    for ip, mac in read_arp_table().items():
        try:
            if any(ipaddress.IPv4Address(ip) in n["network"] for n in networks):
                found.setdefault(ip, {"ip_address": ip, "mac_address": mac})
                if not found[ip].get("mac_address"):
                    found[ip]["mac_address"] = mac
        except ValueError:
            pass
    results = sorted(found.values(), key=lambda x: tuple(int(v) for v in x["ip_address"].split(".")))
    with db() as conn:
        for item in results:
            mac = item.get("mac_address", "")
            if mac and MAC_RE.match(mac):
                conn.execute("""INSERT INTO devices(mac_address,ip_address,label,notes)
                    VALUES(?,?,?,?) ON CONFLICT(mac_address) DO UPDATE SET
                    ip_address=excluded.ip_address, updated_at=CURRENT_TIMESTAMP""",
                    (mac, item["ip_address"], "Descoberto pelo SL Network Scanner", "Origem: " + method))
    return {"networks": [{"cidr": str(n["network"]), "interface": n["interface"]} for n in networks],
            "count": len(results), "mac_count": sum(bool(x.get("mac_address")) for x in results),
            "method": method, "nmap_available": bool(nmap), "devices": results}


def http_json(url, payload=None, headers=None, auth=None, timeout=12):
    data = json.dumps(payload).encode("utf-8") if payload is not None else None
    request = urllib.request.Request(url, data=data, headers=headers or {}, method="POST" if data else "GET")
    if auth:
        import base64
        token = base64.b64encode((auth[0] + ":" + auth[1]).encode()).decode()
        request.add_header("Authorization", "Basic " + token)
    try:
        with urllib.request.urlopen(request, timeout=timeout) as response:
            raw = response.read(2 * 1024 * 1024)
        return json.loads(raw.decode("utf-8")) if raw else {}
    except Exception as exc:
        raise HTTPException(502, f"Falha na consulta ao equipamento/servidor: {exc}")

@app.post("/api/network/mikrotik")
def scan_mikrotik(host: str = Form(...), username: str = Form(...), password: str = Form(...)):
    base = host.strip().rstrip("/")
    if not base.startswith("https://"):
        raise HTTPException(400, "Use a URL HTTPS da API REST do MikroTik, por exemplo https://192.168.88.1.")
    if len(password) < 1 or not username.strip():
        raise HTTPException(400, "Informe usuário e senha de leitura.")
    headers = {"Accept": "application/json"}
    endpoints = {
        "identity": "/rest/system/identity",
        "resource": "/rest/system/resource",
        "arp": "/rest/ip/arp",
        "leases": "/rest/ip/dhcp-server/lease",
        "bridge_hosts": "/rest/interface/bridge/host"
    }
    data = {}
    for key, path in endpoints.items():
        try:
            data[key] = http_json(base + path, headers=headers, auth=(username.strip(), password), timeout=15)
        except HTTPException:
            if key in ("identity", "resource"):
                raise
            data[key] = []
    devices = {}
    for source in ("arp", "leases", "bridge_hosts"):
        rows = data.get(source) or []
        if isinstance(rows, dict): rows = [rows]
        for row in rows:
            mac = str(row.get("mac-address") or row.get("mac") or "").replace("-", ":").upper()
            ip = str(row.get("address") or row.get("active-address") or row.get("ip-address") or "")
            if not MAC_RE.match(mac): continue
            item = devices.setdefault(mac, {"mac_address": mac, "ip_address": ip, "source": "MikroTik"})
            item["vlan"] = row.get("vlan-id") or row.get("vid") or item.get("vlan", "")
            item["port"] = row.get("on-interface") or row.get("interface") or row.get("bridge-port") or item.get("port", "")
            item["hostname"] = row.get("host-name") or row.get("comment") or item.get("hostname", "")
    identity = data.get("identity") or {}
    name = identity.get("name", "MikroTik") if isinstance(identity, dict) else "MikroTik"
    return {"connector": "MikroTik REST", "device_name": name, "model": (data.get("resource") or {}).get("board-name", ""),
            "count": len(devices), "devices": list(devices.values()),
            "note": "Consultas somente de leitura. Para dados de VLAN/porta completos, habilite bridge host table e permissões read."}

@app.post("/api/network/zabbix")
def scan_zabbix(url: str = Form(...), token: str = Form(...)):
    endpoint = url.strip().rstrip("/")
    if not endpoint.startswith("https://") or not endpoint.endswith("api_jsonrpc.php"):
        raise HTTPException(400, "Informe a URL HTTPS completa terminando em api_jsonrpc.php.")
    if not token.strip():
        raise HTTPException(400, "Informe um token API do Zabbix com permissão de leitura.")
    def call(method, params):
        payload = {"jsonrpc":"2.0","method":method,"params":params,"id":1}
        result = http_json(endpoint, payload, {"Content-Type":"application/json-rpc","Authorization":"Bearer "+token.strip()}, timeout=20)
        if result.get("error"):
            raise HTTPException(502, "Zabbix: " + str(result["error"].get("data") or result["error"].get("message") or "erro na API"))
        return result.get("result", [])
    hosts = call("host.get", {"output":["hostid","host","name","status"],"selectInterfaces":["ip","dns","type","main"],"selectInventory":["type","type_full","model","vendor","serialno_a"]})
    devices=[]
    for host in hosts:
        inv=host.get("inventory") or {}
        for iface in host.get("interfaces") or []:
            ip=iface.get("ip") or ""
            if ip and ip != "127.0.0.1":
                devices.append({"ip_address":ip,"mac_address":"","hostname":host.get("name") or host.get("host"),
                                "model":inv.get("model") or inv.get("type_full") or "",
                                "manufacturer":inv.get("vendor") or "", "source":"Zabbix",
                                "host_id":host.get("hostid")})
    return {"connector":"Zabbix API","count":len(devices),"devices":devices,
            "note":"Inventário obtido dos hosts e interfaces cadastrados no Zabbix; MAC depende do inventário SNMP/host."}

@app.post("/api/network/snmp")
def scan_snmp(host: str = Form(...), community: str = Form(...), version: str = Form("2c")):
    target=host.strip()
    if not re.fullmatch(r"[A-Za-z0-9.:-]+", target):
        raise HTTPException(400, "Informe um IP ou hostname válido.")
    if version not in ("2c",):
        raise HTTPException(400, "Nesta versão, o scanner SNMP aceita somente SNMPv2c.")
    exe=shutil.which("snmpwalk")
    if not exe:
        raise HTTPException(501, "snmpwalk não encontrado. Instale o Net-SNMP no Windows e adicione a pasta bin ao PATH.")
    if not community.strip() or len(community)>128:
        raise HTTPException(400, "Informe a comunidade SNMP de leitura.")
    oids={"system": "1.3.6.1.2.1.1.1.0", "name":"1.3.6.1.2.1.1.5.0",
          "ports":"1.3.6.1.2.1.2.2.1.2", "fdb":"1.3.6.1.2.1.17.4.3.1.1",
          "fdb_port":"1.3.6.1.2.1.17.4.3.1.2"}
    result={}
    for key,oid in oids.items():
        try:
            proc=subprocess.run([exe,"-v",version,"-c",community.strip(),"-On","-t","2","-r","1",target,oid],
                                capture_output=True,text=True,timeout=25)
            result[key]=proc.stdout.splitlines() if proc.returncode in (0,1) else []
        except subprocess.TimeoutExpired:
            result[key]=[]
    macs=[]
    for line in result["fdb"]:
        match=re.search(r"\.1\.3\.6\.1\.2\.1\.17\.4\.3\.1\.1\.((?:\d+\.){5}\d+)\s*=\s*Hex-STRING:\s*((?:[0-9A-Fa-f]{2}\s*){6})",line)
        if match:
            mac=":".join(re.findall(r"[0-9A-Fa-f]{2}",match.group(2))).upper()
            macs.append({"mac_address":mac,"ip_address":"","source":"SNMP","switch_ip":target})
    return {"connector":"SNMPv2c","switch_ip":target,"system":result["system"],"system_name":result["name"],
            "ports":result["ports"],"count":len(macs),"devices":macs,
            "note":"Tabela FDB do bridge MIB. O mapeamento MAC→porta/VLAN depende de Q-BRIDGE-MIB e suporte do fabricante."}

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
