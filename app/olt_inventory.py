"""Read-only SNMP inventory for supported OLT families.

Standard ENTITY-MIB and IF-MIB data is normalized into a generic physical
hierarchy. Vendor-specific PON/ONU fields require validated vendor MIBs.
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
    "ifType": "1.3.6.1.2.1.2.2.1.3",
    "ifAlias": "1.3.6.1.2.1.31.1.1.1.18",
    "ifOperStatus": "1.3.6.1.2.1.2.2.1.8",
    "entityDescr": "1.3.6.1.2.1.47.1.1.1.1.2",
    "entityContainedIn": "1.3.6.1.2.1.47.1.1.1.1.4",
    "entityClass": "1.3.6.1.2.1.47.1.1.1.1.5",
    "entityName": "1.3.6.1.2.1.47.1.1.1.1.7",
    "entityHardwareRev": "1.3.6.1.2.1.47.1.1.1.1.8",
    "entityFirmwareRev": "1.3.6.1.2.1.47.1.1.1.1.9",
    "entityModel": "1.3.6.1.2.1.47.1.1.1.1.10",
    "entityModel": "1.3.6.1.2.1.47.1.1.1.1.10",
    "entitySerial": "1.3.6.1.2.1.47.1.1.1.1.11",
}


def _walk(exe, host, community, oid):
    try:
        proc = subprocess.run(
            [exe, "-v", "2c", "-c", community, "-On", "-t", "2", "-r", "1", host, oid],
            capture_output=True, text=True, timeout=18, encoding="utf-8", errors="replace"
        )
    except (subprocess.TimeoutExpired, OSError):
        return []
    if proc.returncode not in (0, 1):
        return []
    return [line.strip() for line in proc.stdout.splitlines() if " = " in line]


def _parse(lines):
    rows = []
    for line in lines:
        if " = " not in line:
            continue
        left, value = line.split(" = ", 1)
        value = re.sub(r"^(?:STRING|INTEGER|Timeticks|OID|Hex-STRING|Gauge32|Counter32):\\s*", "", value).strip().strip('"')
        rows.append({"oid": left.strip(), "value": value})
    return rows


def _indexed_values(rows):
    """Convert numeric OID suffixes into stable table index/value pairs."""
    indexed = {}
    for row in rows:
        match = re.search(r"\\.(\\d+)$", row.get("oid", ""))
        if match:
            indexed[int(match.group(1))] = row.get("value", "")
    return indexed


def _build_topology(collected):
    """Build a generic ENTITY-MIB parent/child tree and IF-MIB interface list."""
    entity_fields = {
        "description": "entityDescr",
        "name": "entityName",
        "contained_in": "entityContainedIn",
        "class": "entityClass",
        "hardware_revision": "entityHardwareRev",
        "firmware_revision": "entityFirmwareRev",
        "model": "entityModel",
        "serial_number": "entitySerial",
    }
    entities = {}
    for field, key in entity_fields.items():
        for index, value in _indexed_values(collected.get(key, [])).items():
            entities.setdefault(index, {"index": index})[field] = value
    for item in entities.values():
        try:
            parent = int(item.get("contained_in", "0"))
        except (TypeError, ValueError):
            parent = 0
        item["parent_index"] = parent or None
        item["children"] = []
    for item in entities.values():
        parent = item["parent_index"]
        if parent in entities:
            entities[parent]["children"].append(item["index"])
    interfaces = {}
    interface_fields = {
        "name": "ifName",
        "description": "ifDescr",
        "alias": "ifAlias",
        "type": "ifType",
        "oper_status": "ifOperStatus",
    }
    for field, key in interface_fields.items():
        for index, value in _indexed_values(collected.get(key, [])).items():
            interfaces.setdefault(index, {"index": index})[field] = value
    return {
        "components": sorted(entities.values(), key=lambda x: x["index"]),
        "interfaces": sorted(interfaces.values(), key=lambda x: x["index"]),
    }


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
    collected = {key: _parse(_walk(exe, target, community, oid)) for key, oid in OIDS.items()}
    sys_descr = collected.get("sysDescr", [])
    sys_name = collected.get("sysName", [])
    sys_obj = collected.get("sysObjectID", [])
    if not sys_descr and not sys_name:
        raise HTTPException(502, "A OLT não respondeu ao SNMP. Confira IP, rota, UDP/161, comunidade e ACL de gerenciamento.")
    topology = _build_topology(collected)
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
        "counts": {
            "interfaces": len(topology["interfaces"]),
            "physical_entities": len(topology["components"]),
            "physical_components_with_parent": sum(1 for x in topology["components"] if x["parent_index"]),
        },
        "topology": topology,
        "interfaces": topology["interfaces"],
        "physical_entities": topology["components"],
        "raw": collected,
        "limitations": [
            "A hierarquia usa ENTITY-MIB e IF-MIB padrão; o fabricante pode não expor todos os slots, placas ou portas.",
            "Portas PON, ONUs, serial específico e potência óptica dependem dos MIBs específicos e da versão de firmware.",
            "Nenhuma configuração ou firmware foi alterado.",
            "A comunidade SNMP não é armazenada pelo aplicativo."
        ],
    }
