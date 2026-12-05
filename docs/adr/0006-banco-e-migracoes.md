# ADR-0006 — Banco transacional: SQLite + SQLAlchemy + Alembic

- **Status:** Aceito
- **Data:** 2026-12-05
- **Decisor:** Responsável técnico
- **Issue:** — (decidido no planejamento, passo 4)

## Contexto
Documentos, títulos, trilha de auditoria e a fila do worker (ADR-0004) precisam de banco transacional. Docker não está instalado na máquina de desenvolvimento (verificado em 2026-12-05). Escala: não relevante (lote de demonstração).

## Opções consideradas
| Opção | Prós | Contras |
|---|---|---|
| A. SQLite (WAL) + SQLAlchemy 2 + Alembic | Zero instalação; testes rápidos sem Docker; deploy gratuito trivial | Um escritor por vez; menos "corporativo" |
| B. PostgreSQL (19, lançado 2026-11-19) via Docker Compose + Testcontainers | Padrão corporativo; fila com `SKIP LOCKED` | Exige Docker Desktop (WSL2) e Postgres gerenciado no deploy; risco ao prazo |
| C. PostgreSQL nativo no Windows | Sem Docker | Instalação manual; ambiente local diferente do CI |

## Decisão
- SQLite em modo WAL, acesso via SQLAlchemy 2 (versão verificada na fundação), esquema versionado com Alembic.
- Reivindicação do worker: `UPDATE … RETURNING` atômico em transação `BEGIN IMMEDIATE`, com lease (quem, até quando).
- Nenhum SQL específico de SQLite fora do mecanismo de reivindicação, isolado num adaptador.

## Por quê
- Atende todos os requisitos de qualidade aprovados sem infra extra, dentro do prazo.
- SQLAlchemy + Alembic mantêm o caminho para Postgres aberto: troca de URL + adaptador de reivindicação.

## Consequências
- Teste obrigatório: dois workers concorrentes nunca processam o mesmo documento.
- Testes de integração rodam contra SQLite real (arquivo temporário), nunca mock.
- Volume alto ou muitos workers → migrar para Postgres: registrado como próximo passo no README.
