"""Read-only SNMP inventory for supported OLT families.

This first adapter deliberately uses standard MIBs only. Vendor-specific PON/ONU
fields are added only after validating the exact OLT firmware and MIB revision.
"""
import ipaddress
import re
import shutil
import subprocess

from fastapi import APIRouter, Form, HTTPException

router = APIRouter(prefix="/api/olts", tags=["OLT inventory"])

SUPPORTED = {
    "zte_c320": ("ZTE", "C320"),
    "zte_c620": ("ZTE", "C620"),
    "fiberhome_an5516": ("FiberHome", "AN5516"),
    "huawei_ma5600": ("Huawei", "MA5600"),
    "huawei_ma5800": ("Huawei", "MA5800"),
}

OIDS = {
    "sysDescr": "1.3.6.1.2.1.1.1.0",
    "sysObjectID": "1.3.6.1.2.1.1.2.0",
    "sysUpTime": "1.3.6.1.2.1.1.3.0",
    "sysName": "1.3.6.1.2.1.1.5.0",
    "ifName": "1.3.6.1.2.1.31.1.1.1.1",
    "ifDescr": "1.3.6.1.2.1.2.2.1.2",
    "ifAlias": "1.3.6.1.2.1.31.1.1.1.18",
    "ifOperStatus": "1.3.6.1.2.1.2.2.1.8",
    "entityDescr": "1.3.6.1.2.1.47.1.1.1.1.2",
    "entityName": "1.3.6.1.2.1.47.1.1.1.1.7",
    "entityHardwareRev": "1.3.6.1.2.1.47.1.1.1.1. hw",
    "entityFirmwareRev": "1.3.6.1.2.1.47.1.1.1.1. firmware",
    "entitySerial": "1.3.6.1.2.1.47.1.1.1.1.11",
}

def _walk(exe, host, community, oid):
    if " " in oid:
        return []
    try:
        proc = subprocess.run(
            [exe, "-v", "2c", "-c", community, "-On", "-t", "2", "-r", "1", host, oid],
            capture_output=True, text=True, timeout=18, encoding="utf-8", errors="replace"
        )
    except subprocess.TimeoutExpired:
        return []
    except OSError:
        return []
    if proc.returncode not in (0, 1):
        return []
    return [line.strip() for line in proc.stdout.splitlines() if " = " in line]

def _parse(lines):
    rows = []
    for line in lines:
        left, value = line.split(" = ", 1)
        oid = left.strip()
        value = re.sub(r"^(STRING|INTEGER|Timeticks|OID|Hex-STRING):\\s*", "", value).strip().strip('"')
        rows.append({"oid": oid, "value": value})
    return rows

@router.post("/inventory")
def olt_inventory(
    host: str = Form(...),
    model: str = Form(...),
    community: str = Form(...),
):
    target = host.strip()
    if not re.fullmatch(r"[A-Za-z0-9.-]{1,253}", target):
        raise HTTPException(400, "Informe um IP ou hostname válido.")
    try:
        addr = ipaddress.ip_address(target)
        if not addr.is_private:
            raise HTTPException(400, "Por segurança, informe o IP privado da OLT na rede de gerenciamento.")
    except ValueError:
        if not re.fullmatch(r"(?=.{1,253}$)[A-Za-z0-9](?:[A-Za-z0-9.-]*[A-Za-z0-9])?", target):
            raise HTTPException(400, "Hostname inválido.")
    if model not in SUPPORTED:
        raise HTTPException(400, "Selecione um modelo de OLT suportado.")
    if not community or len(community) > 128 or any(c.isspace() for c in community):
        raise HTTPException(400, "Informe a comunidade SNMPv2c somente leitura.")
    exe = shutil.which("snmpwalk")
    if not exe:
        raise HTTPException(501, "Net-SNMP não encontrado. Instale o snmpwalk no Windows e adicione a pasta bin ao PATH.")
    vendor, family = SUPPORTED[model]
    collected = {}
    for key, oid in OIDS.items():
        if " " in oid:
            continue
        collected[key] = _parse(_walk(exe, target, community, oid))
    sys_descr = collected.get("sysDescr", [])
    sys_name = collected.get("sysName", [])
    sys_obj = collected.get("sysObjectID", [])
    if not sys_descr and not sys_name:
        raise HTTPException(502, "A OLT não respondeu ao SNMP. Confira IP, rota, UDP/161, comunidade e ACL de gerenciamento.")
    interfaces = collected.get("ifName") or collected.get("ifDescr", [])
    entities = collected.get("entityDescr", [])
    return {
        "connector": "SNMPv2c · leitura",
        "host": target,
        "vendor": vendor,
        "model_selected": family,
        "identity": {
            "name": sys_name[0]["value"] if sys_name else "",
            "description": sys_descr[0]["value"] if sys_descr else "",
            "object_id": sys_obj[0]["value"] if sys_obj else "",
            "uptime": collected.get("sysUpTime", [{}])[0].get("value", ""),
        },
        "counts": {"interfaces": len(interfaces), "physical_entities": len(entities)},
        "interfaces": interfaces,
        "physical_entities": entities,
        "raw": collected,
        "limitations": [
            "Esta primeira leitura usa MIBs padrão; placas, PON, ONUs, serial e potência óptica dependem dos MIBs específicos e da versão de firmware da OLT.",
            "Nenhuma configuração ou firmware foi alterado.",
            "A comunidade SNMP não é armazenada pelo aplicativo."
        ],
    }
