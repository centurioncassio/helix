# ADR-0011 — Contrato da API

- **Status:** Aceito
- **Data:** 2026-12-05
- **Decisor:** Arquiteto (agente), pelo padrão do processo; comunicado ao responsável técnico
- **Issue:** — (decidido no planejamento, passo 4)

## Contexto
A API é a única porta para as regras (ADR-0010): recebe documentos, expõe exceções, aplica ações humanas e entrega títulos ao "ERP" simulado. Precisa de contrato estável, erros padronizados e idempotência.

## Opções consideradas
| Opção | Prós | Contras |
|---|---|---|
| FastAPI, OpenAPI gerado do código (code-first) | Pydantic nativo; padrão de mercado; spec sempre igual ao código | Spec só existe se for exportada e versionada |
| Contrato escrito à mão (contract-first) | Contrato revisado antes do código | Duas fontes a manter no prazo curto |

## Decisão
- **FastAPI**, code-first; o spec é exportado para `docs/api/openapi.json` e versionado. O CI regenera e falha em diff não commitado; mudança incompatível exige ADR.
- Prefixo `/api/v1`.
- **Erros:** RFC 9457 (Problem Details) com `type`, `title`, `status`, `detail`, `instance` e o código do achado quando houver.
- **Idempotência:** upload idempotente pelo hash do conteúdo (reenvio devolve o documento original, I1); ações humanas e o envio ao ERP aceitam `Idempotency-Key`.
- **Identidade simulada:** cabeçalho com o usuário do login simulado; autorização (papel, alçada, segregação) decidida no domínio. Declarado como simulado no README e no modelo de ameaças.
- Recursos iniciais: documentos (upload, consulta, correção, rejeição), exceções (fila), títulos (agenda, aprovação, recusa), exportação (CSV) e `erp-sim` (recebe títulos aprovados).

## Por quê
- Spec versionado com diff no CI torna o contrato revisável sem a duplicação do contract-first.
- Problem Details e idempotência são o padrão que um integrador espera.

## Consequências
- Teste de contrato (schemathesis ou equivalente, verificado na fundação) roda contra o spec.
- Detalhe de cada endpoint fica nas issues; o spec versionado é a fonte de verdade.
