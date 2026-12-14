# Build do instalador Windows

O instalador é compilado em um runner Windows do GitHub Actions.

1. Abra a aba **Actions** do repositório.
2. Selecione **Build Windows Installer**.
3. Clique em **Run workflow**.
4. Aguarde o job terminar.
5. Baixe o artefato **SL-Firmware-Factory-Windows-Installer**.

Compatibilidade pretendida: Windows 10 22H2 x64 e Windows 11 x64.

Observação: esta automação é a estrutura inicial de build. O script Inno Setup e o caminho de saída precisam estar alinhados e validados no primeiro build; a geração do artefato não significa que o instalador já foi testado em máquinas de produção.
