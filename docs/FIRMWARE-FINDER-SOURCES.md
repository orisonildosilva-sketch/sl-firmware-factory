# SL Firmware Finder — fontes e regras de validação

## Objetivo
Registrar fontes oficiais por fabricante e produto. O Finder deve distinguir:
- página oficial de produto/suporte;
- página de download autenticada;
- arquivo de firmware efetivamente publicado;
- documentação de compatibilidade;
- fonte ainda não validada.

## Fontes identificadas

| Fabricante | Fonte | Situação |
|---|---|---|
| Intelbras | https://www.intelbras.com/pt-br/ajuda-download | Portal oficial de ajuda e downloads; a página específica do produto deve ser selecionada. |
| Intelbras / FiberHome | https://manuais.intelbras.com.br/manual-roteadores-fiberhome-intelbras/ | Portal oficial de manuais e versões para a linha coberta. |
| Intelbras | https://guiasmanuais.intelbras.com.br/R1/pt-BR/compatibilizacao_pt-BR.html | Guia oficial de compatibilização ONU R1 com diferentes famílias de OLT. |
| ZTE | A cadastrar após validação do portal oficial e disponibilidade por modelo. | Pendente |
| FiberHome | A cadastrar após validação do portal oficial e disponibilidade por modelo. | Pendente |
| Huawei | A cadastrar após validação do portal oficial e disponibilidade por modelo. | Pendente |
| VSOL | A cadastrar após validação do portal oficial e disponibilidade por modelo. | Pendente |
| TP-Link | A cadastrar após validação do portal oficial e disponibilidade por modelo. | Pendente |

## Regras obrigatórias
1. Não contornar login, autenticação, paywall, licença ou controle de acesso.
2. Não baixar automaticamente arquivos quando os termos do portal não permitirem.
3. Registrar URL da página de origem, data/hora da consulta e nome do arquivo.
4. Calcular SHA-256 após obter o arquivo.
5. Exigir fabricante, modelo exato e revisão de hardware antes de marcar compatibilidade.
6. Registrar versão atual, versão candidata e notas oficiais de release quando disponíveis.
7. Não remover, substituir ou falsificar assinaturas digitais ou mecanismos de secure boot.
8. Não recomendar downgrade ou flash se não houver procedimento oficial documentado.
9. Estado de compatibilidade deve ser um destes: Confirmada pelo fabricante, Documentada para combinação específica, Não confirmada ou Incompatível.
10. Arquivos de origem comunitária ou de terceiros devem ficar claramente separados das fontes oficiais.

## Próxima implementação
- Tabela de fontes e produtos monitorados.
- Cadastro de fabricante/modelo/revisão de hardware.
- Captura de metadados e links oficiais.
- Download manual assistido quando exigido pelo portal.
- Hash SHA-256 e histórico de versões.
- Tela de revisão antes de qualquer arquivo entrar no repositório aprovado.

## Observação sobre OLT
A compatibilidade com a ZTE C620 deve ser validada por combinação específica de OLT, versão de software, ONU, revisão de hardware e perfil OMCI. Não generalizar guias de C3xx ou C610 para C620 sem confirmação documental.
