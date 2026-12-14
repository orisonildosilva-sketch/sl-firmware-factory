# SL Firmware Factory

Aplicativo local da Sem Limite Telecom para organizar firmware e perfis de ONU.

## Estado atual
Esta é a base inicial de desenvolvimento. A versão atual ainda não pesquisa portais de fabricantes, não altera imagens de firmware e não atualiza ONUs/OLTs. Essas funções serão implementadas e validadas por fabricante e modelo, respeitando assinaturas, licenças e mecanismos oficiais.

## Ambiente
- Windows 10 22H2 x64 e Windows 11 x64
- Python 3.12 para execução em desenvolvimento
- Banco SQLite local

## Fabricantes previstos
FiberHome, ZTE, Huawei, Intelbras, VSOL e TP-Link.

## Desenvolvimento
Consulte [BUILD-WINDOWS.md](BUILD-WINDOWS.md) para gerar o instalador Windows. O instalador final ainda precisa ser compilado e testado em Windows.
