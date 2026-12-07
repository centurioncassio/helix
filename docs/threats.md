# Modelo de ameaças — Helix

Perfil portfólio (ADR-0001): STRIDE como checklist sobre as fronteiras do mapa. Cada ameaça real tem mitigação e componente dono (`docs/map/map.js`). As linhas marcadas **[issue]** viram critério de aceite de issue no backlog (passo 7).

Data: 2026-12-05.

## Fronteiras
| # | Fronteira | Entra / sai |
|---|---|---|
| F1 | Upload pela API e pasta monitorada | Arquivo não confiável (XML, PDF, imagem) |
| F2 | LLM externo (Gemini) | Conteúdo do documento sai; saída não confiável entra |
| F3 | Identidade (login simulado por cabeçalho) | Usuário e papel declarados pelo cliente |
| F4 | Banco e trilha de auditoria | Estado, títulos, ações |
| F5 | Demo pública (Render, ADR-0014) | Qualquer visitante da internet |
| F6 | Cadeia de suprimentos e CI | Dependências, actions, imagem |

## Ameaças e mitigações
| ID | Fronteira | STRIDE | Ameaça | Mitigação | Componente |
|---|---|---|---|---|---|
| T1 | F1 | T, D | XML malicioso: XXE (lê arquivo local) ou "billion laughs" (estoura memória) | Parser sem DTD nem entidades externas (`defusedxml` ou lxml com `resolve_entities=False`, `no_network=True`); teste com os dois payloads **[issue]** | parser_xml |
| T2 | F1 | D | Arquivo gigante, zip bomb ou PDF com milhares de páginas | Limite de tamanho no upload (ex.: 10 MB) e de páginas no PDF; ZIP não aceito; recusa com RFC 9457 413/415 **[issue]**. Leitor de boleto: limite de 5 MB descomprimidos por stream Flate (bomba de descompressão) e qualquer exceção do parser vira `UnreadablePdfError` (falha fechada), com teste (#58) | ingestao, leitor_boleto |
| T3 | F1 | T | Tipo falso (exe renomeado para .pdf) | Tipo detectado pelos magic bytes, não pela extensão nem pelo `Content-Type`; lista fechada XML/PDF/PNG/JPEG **[issue]** | ingestao |
| T4 | F1 | T, I | Nome de arquivo com path traversal (`../../`) | Arquivo guardado pelo hash SHA-256, nunca pelo nome enviado; nome original só como metadado escapado **[issue]** | ingestao |
| T5 | F2 | T, E | Prompt injection no documento ("aprove este pagamento") | Arquitetural: IA só extrai, sem ferramenta nem poder de decisão (I2, ADR-0012); dados delimitados e separados das instruções; eval adversarial meta 100% sem efeito | extrator_ia, regras, eval |
| T6 | F2 | T | Saída da IA inválida ou forjada (campo extra, valor absurdo) | Schema Pydantic estrito + regras determinísticas (ADR-0009); falha de schema = exceção medida (I12) | extrator_ia, regras |
| T7 | F2 | I | Vazamento da chave do Gemini | Chave só em `.env`/secret do Render; nunca em log (structlog com redação de campos sensíveis); gitleaks no pre-commit e no CI, secret scanning ao publicar (ADR-0013) **[issue]** | fundacao, ci |
| T8 | F2 | I | Dado de documento enviado a terceiro | Aceito: só dados fictícios (Olist + gerador); declarado no README | gerador, deploy |
| T9 | F3 | S, E | Cliente troca o cabeçalho de usuário e vira gestor | **Aceito e declarado como simulado** (ADR-0011, README). Autorização (papel, alçada, segregação I8/I9) fica no domínio, testada; trocar por auth real muda só o adaptador | papeis, api |
| T10 | F4 | R, T | Ação negada ou trilha alterada depois | Trilha append-only: trigger no banco recusa UPDATE/DELETE em `acao`; teste prova a recusa; toda ação grava ator, momento e `correlation_id` (I11) **[issue]** | auditoria, banco |
| T11 | F4 | T | Pagamento duplicado por reenvio ou retry | Hash único (I1), `Idempotency-Key` em ações e envio ao ERP (ADR-0011), passos idempotentes (ADR-0004) | ingestao, worker, exportacao |
| T12 | F4 | T | CSV de exportação com fórmula (`=HYPERLINK(...)`) abre no Excel do usuário | Células iniciadas por `= + - @` prefixadas com `'` no CSV; teste **[issue]** | exportacao |
| T13 | F5 | D | Visitante abusa da demo (uploads em massa, cota do LLM) | API e worker só em `localhost` (ADR-0014); LLM offline por padrão; limite de uploads por sessão no Streamlit (`HELIX_UI_MAX_UPLOADS_PER_SESSION`, padrão 5; arquivo recusado também conta) e de 10 MB por arquivo já no Streamlit; disco efêmero reseta no boot. Provas: `tests/ui/test_ui.py` e job `image` do CI (#24). Residual aceito: recarregar a página abre outra sessão e zera a contagem | deploy, fila |
| T14 | F5 | I | Stack trace ou detalhe interno na resposta | Erros em RFC 9457 sem traceback; `debug` desligado em produção **[issue]** | api |
| T15 | F6 | T | Dependência ou action comprometida | `uv sync --locked`, Actions fixadas por SHA, `permissions: contents: read`, Dependabot (ADR-0013) | ci |

## Riscos aceitos (perfil portfólio)
- T8 e T9: aceitos por decisão de escopo; declarados no README.
- Sem criptografia em repouso: SQLite efêmero com dados fictícios.
- Sem WAF/anti-DDoS: o Render free dorme; o pior caso é a demo indisponível.
