# ADR-0013 — CI, cadeia de suprimentos, logs e releases

- **Status:** Aceito
- **Data:** 2026-12-05
- **Decisor:** Arquiteto (agente), pelo padrão do processo; comunicado ao responsável técnico
- **Issue:** — (decidido no planejamento, passo 4)

## Contexto
Decisões de entrega reversíveis e cobertas pelo padrão do processo (skill pro-engineering, `references/stacks.md`). Ferramentas exatas e versões verificadas na fundação (M0).

## Opções consideradas
| Tema | Escolha | Alternativa descartada |
|---|---|---|
| CI | GitHub Actions | Outro CI: sem ganho, repo já no GitHub |
| Logs | JSON estruturado (structlog ou logging + formatter JSON) | Texto livre: não correlaciona com a auditoria |
| Releases | Tag SemVer + CHANGELOG gerado dos Conventional Commits (git-cliff ou release-please) | CHANGELOG à mão: diverge do histórico |

## Decisão
- **CI** (todo PR): ruff check, ruff format --check, mypy --strict, pytest, eval offline, `check_map.py`, diff do OpenAPI, build da imagem de deploy + smoke test (o CI tem Docker; a máquina local não precisa).
- **Cadeia de suprimentos:** `uv sync --locked`; Actions fixadas por SHA; `permissions: contents: read` por padrão; Dependabot para pip/uv e Actions; secret scanning com push protection e CodeQL ativados quando o repositório ficar público (gratuitos em repo público); enquanto privado, gitleaks no pre-commit e no CI.
- **Logs:** JSON com `correlation_id` = id do documento (worker) ou da requisição (API); o mesmo id liga log, trilha de auditoria e chamada de LLM.
- **Releases:** ao fechar cada milestone, tag `vX.Y.Z` + CHANGELOG gerado + GitHub Release; M1 = v0.1.0.

## Por quê
- Padrão de mercado, barato e visível para quem avalia; nada exige decisão de arquitetura.

## Consequências
- O gate de imagem no CI substitui o Docker local para provar o deploy.
- Ao tornar o repo público (checklist de divulgação), ativar secret scanning e CodeQL é item obrigatório.
