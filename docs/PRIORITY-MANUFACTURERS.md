# Fabricantes prioritários — SL Firmware Finder

## Escopo inicial confirmado
Ordem de prioridade para implementação:
1. Huawei
2. FiberHome
3. ZTE
4. VSOL
5. Intelbras

TP-Link permanece previsto para uma etapa posterior.

## Recursos exigidos para todos os fabricantes
- Pesquisa de páginas oficiais de suporte/download.
- Cadastro manual de URL oficial e referência do produto.
- Importação manual de firmware recebido legitimamente.
- Registro de modelo exato e revisão de hardware.
- Registro de versão, data, notas de versão e origem.
- Cálculo SHA-256 e detecção de arquivo duplicado.
- Histórico de consulta e alterações.
- Estado explícito de compatibilidade e evidência documental.
- Alertas de nova versão quando houver fonte pública consultável ou mecanismo oficial autorizado.

## Diferenças por portal
A integração será implementada por adaptadores independentes. Um fabricante pode oferecer downloads públicos, outro exigir autenticação, e outro disponibilizar apenas documentação ou suporte por portal. Não presumir que todos oferecem API pública ou permitem automação de download.

## Segurança e integridade
- Não contornar login, CAPTCHA, paywall, licença ou controle de acesso.
- Não remover nem falsificar assinaturas digitais.
- Não alterar bootloader, secure boot ou mecanismos de validação.
- Não marcar arquivo como compatível sem correspondência de modelo e revisão de hardware.
- Exigir aprovação explícita antes de qualquer uso de firmware em equipamento.

## Próxima entrega de desenvolvimento
Criar no aplicativo:
1. tela de fabricantes e fontes;
2. formulário de cadastro manual de firmware;
3. importação local de arquivo;
4. cálculo SHA-256;
5. histórico e comparação de versões;
6. busca por modelo/revisão;
7. estado de validação e evidências.
