# ADR-0015 — Campos extraídos em tabela `extractions` versionada

- **Status:** Aceito
- **Data:** 2026-12-05
- **Decisor:** Responsável técnico
- **Issue:** #60

## Contexto
A correção de documento (#52) precisa gravar os campos extraídos e devolver o documento às regras. Hoje esses campos não são gravados: o worker relê o arquivo bruto a cada passo. A entidade Extração (docs/domain.md) não tinha onde morar.

## Opções consideradas
| Opção | Prós | Contras |
|---|---|---|
| A. Tabela `extractions` versionada | Histórico e origem (parser/LLM, versão de prompt/modelo) que o domínio exige; prepara o extrator por IA (#19) | Uma tabela e uma migração a mais |
| B. Coluna JSON `extracted_fields` em `documents` | Mais simples | Perde histórico e origem; refazer na #19 |

## Decisão
- Tabela `extractions`: `document_id`, `version`, `fields` (JSON), `source` (`parser` \| `llm` \| `human`), versão de prompt/modelo (quando LLM), `created_at`, `created_by`. Chave única `(document_id, version)`; append-only.
- O worker grava a extração e as regras leem a versão mais recente, sem reler o arquivo bruto.
- A correção grava uma nova versão (`source = human`), registra antes/depois na trilha e devolve o documento à fila (`PENDING_STATES` passa a incluir EXTRAIDO).

## Consequências
- A migração 0008 vem depois da 0007.
- A #52 depende desta decisão.
- A trilha título → NF-e → documento → extração passa a ser consultável, o que ajuda a #17.
