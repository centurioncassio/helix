# Architecture Decision Records

Cada decisão de arquitetura fica registrada aqui. Para criar uma nova, copie o [0000-template.md](0000-template.md).

| ADR | Decisão | Status |
|---|---|---|
| [0001](0001-processo-de-engenharia.md) | Processo enxuto com GitHub Issues + Projects | Aceito |
| [0002](0002-fluxo-git.md) | Um PR por issue, squash merge | Aceito |
| [0003](0003-stack-base.md) | Python 3.14 + uv + ruff + mypy --strict + pytest | Aceito |
| [0004](0004-arquitetura-e-processamento.md) | Monólito modular; API + worker; estado do documento como fila | Aceito |
| [0005](0005-conciliacao-tres-vias.md) | Conciliação em três vias; domínio em docs/domain.md | Aceito |
| [0006](0006-banco-e-migracoes.md) | SQLite (WAL) + SQLAlchemy 2 + Alembic | Aceito |
| [0007](0007-geracao-de-documentos.md) | Documentos no padrão oficial: nfelib + DANFE + boleto FEBRABAN próprio | Aceito |
| [0008](0008-extracao.md) | XML via nfelib; PDF/imagem via Gemini multimodal com padrão LLMProvider | Aceito |
| [0009](0009-regras-e-confianca.md) | Confiança = autoconsistência determinística; tolerância de valor zero | Aceito |
| [0010](0010-interface.md) | Streamlit como cliente fino da API | Aceito; será substituído pelo 0016 na #115 |
| [0011](0011-contrato-da-api.md) | FastAPI code-first; OpenAPI versionado; RFC 9457; idempotência | Aceito |
| [0012](0012-testes-eval-e-seguranca-de-ia.md) | Testes por camada; eval offline no CI e ao vivo sob demanda; IA sem poder de decisão | Aceito |
| [0013](0013-ci-supply-chain-logs-e-releases.md) | GitHub Actions com gates; supply chain; logs JSON com correlation id; releases SemVer | Aceito |
| [0014](0014-deploy.md) | Demo pública no Render free, um container, SQLite recriado no boot | Aceito |
| [0015](0015-extracoes-versionadas.md) | Campos extraídos em tabela `extractions` versionada e append-only | Aceito |
| [0016](0016-interface-react.md) | Interface React servida pela própria API | Aceito; em planejamento (#112 a #115) |
