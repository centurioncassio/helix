# ADR-0004 — Arquitetura: monólito modular com o estado do documento como fila

- **Status:** Aceito
- **Data:** 2026-12-05
- **Decisor:** Responsável técnico
- **Issue:** — (decidido no planejamento, passo 4)

## Contexto
Extrair um documento leva segundos e pode falhar (IA fora do ar, limite do free tier). O processamento precisa rodar fora da requisição, sem perder trabalho e sem gerar pagamento duplicado, num prazo de ~1 semana.

## Opções consideradas
| Opção | Prós | Contras |
|---|---|---|
| A. Monólito modular, API + worker; estado do documento no banco como fila | Sem infra extra; retry e auditoria saem da mesma máquina de estados | Fila feita no projeto (poucas linhas, mas é código nosso) |
| B. `BackgroundTasks` dentro da API | Mais simples | Processo caiu = trabalho perdido; sem retry |
| C. Fila dedicada (Celery + Redis; Procrastinate se Postgres) | Robusta, padrão de mercado | Infra e dependência a mais para o porte do projeto |

## Decisão
- Um código, módulos com fronteira clara: **domínio** (puro, sem I/O) → **aplicação** (casos de uso) → **adaptadores** (API, banco, extratores, LLM, UI, exportação).
- Dois processos: **API** (recebe e consulta) e **worker** (processa).
- O worker reivindica documentos em estado não terminal com uma atualização atômica no banco, executa o próximo passo e grava o novo estado na mesma transação.
- Todo passo é **idempotente**; falha transitória → retry com backoff exponencial e limite de tentativas; esgotou → exceção para humano, nunca aprovação.

## Por quê
- A máquina de estados do documento já é exigida pela auditoria: usar a mesma como fila evita duas fontes de verdade.
- Durabilidade de C sem a infra de C, no porte de um lote de demonstração.
- Domínio puro deixa as regras financeiras testáveis sem banco nem rede.

## Consequências
- O modelo de estados (decisão #3, `docs/domain.md`) passa a ser o contrato do worker.
- O mecanismo de reivindicação atômica depende do banco (decisão #4) e precisa de teste com dois workers concorrentes.
- Escalar para muitos workers ou volume alto pediria fila dedicada: fora do escopo, registrado como próximo passo.
