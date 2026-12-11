# Modelo de ameaças — Helix

Perfil portfólio (ADR-0001): STRIDE como checklist sobre as fronteiras do mapa. Cada ameaça real tem mitigação e componente dono (`docs/map/map.js`). As linhas marcadas **[issue]** viram critério de aceite de issue no backlog (passo 7).

Data: 2026-12-05. Revisto em 2026-12-11 para a API pública (ADR-0016, #113).

## Fronteiras
| # | Fronteira | Entra / sai |
|---|---|---|
| F1 | Upload pela API e pasta monitorada | Arquivo não confiável (XML, PDF, imagem) |
| F2 | LLM externo (Gemini) | Conteúdo do documento sai; saída não confiável entra |
| F3 | Identidade (login simulado por cabeçalho) | Usuário declarado pelo cliente em `X-Helix-User`; papel buscado no cadastro do servidor |
| F4 | Banco e trilha de auditoria | Estado, títulos, ações |
| F5 | Demo pública (Render, ADR-0014) e API aberta à interface React (ADR-0016) | Qualquer visitante da internet, direto na API |
| F7 | Navegador do visitante | Arquivo original e respostas da API que o navegador pode interpretar |
| F6 | Cadeia de suprimentos e CI | Dependências, actions, imagem |

## Ameaças e mitigações
| ID | Fronteira | STRIDE | Ameaça | Mitigação | Componente |
|---|---|---|---|---|---|
| T1 | F1 | T, D | XML malicioso: XXE (lê arquivo local) ou "billion laughs" (estoura memória) | Parser sem DTD nem entidades externas (`defusedxml` ou lxml com `resolve_entities=False`, `no_network=True`); teste com os dois payloads **[issue]** | parser_xml |
| T2 | F1 | D | Arquivo gigante, zip bomb ou PDF com milhares de páginas | Limite de tamanho no upload (ex.: 10 MB) e de páginas no PDF; corpo de qualquer outra rota de escrita limitado a 64 KB, cortado durante o recebimento, com 413 (#113); ZIP não aceito; recusa com RFC 9457 413/415 **[issue]**. Leitor de boleto: limite de 5 MB descomprimidos por stream Flate (bomba de descompressão) e qualquer exceção do parser vira `UnreadablePdfError` (falha fechada), com teste (#58) | ingestao, leitor_boleto |
| T3 | F1 | T | Tipo falso (exe renomeado para .pdf) | Tipo detectado pelos magic bytes, não pela extensão nem pelo `Content-Type`; lista fechada XML/PDF/PNG/JPEG **[issue]** | ingestao |
| T4 | F1 | T, I | Nome de arquivo com path traversal (`../../`) | Arquivo guardado pelo hash SHA-256, nunca pelo nome enviado; nome original só como metadado escapado **[issue]** | ingestao |
| T5 | F2 | T, E | Prompt injection no documento ("aprove este pagamento") | Arquitetural: IA só extrai, sem ferramenta nem poder de decisão (I2, ADR-0012); dados delimitados e separados das instruções; eval adversarial meta 100% sem efeito | extrator_ia, regras, eval |
| T6 | F2 | T | Saída da IA inválida ou forjada (campo extra, valor absurdo) | Schema Pydantic estrito + regras determinísticas (ADR-0009); falha de schema = exceção medida (I12) | extrator_ia, regras |
| T7 | F2 | I | Vazamento da chave do Gemini | Chave só em `.env`/secret do Render; nunca em log (structlog com redação de campos sensíveis); gitleaks no pre-commit e no CI, secret scanning ao publicar (ADR-0013) **[issue]** | fundacao, ci |
| T8 | F2 | I | Dado de documento enviado a terceiro | Aceito: só dados fictícios (Olist + gerador); declarado no README | gerador, deploy |
| T9 | F3 | S, E | Cliente troca o cabeçalho de usuário e vira gestor | **Aceito e declarado como simulado** (ADR-0011, README). Autorização (papel, alçada, segregação I8/I9) fica no domínio, testada; trocar por auth real muda só o adaptador. Com a API pública (ADR-0016), os três ids do cadastro (`u-analyst-1`, `u-analyst-2`, `u-manager`) são conhecidos: qualquer visitante aprova, recusa, corrige, rejeita e dispara o `erp-sim` como qualquer um deles. Os dados são fictícios, o estado reseta no boot, o `erp-sim` só marca título aprovado como exportado (idempotente, T11) e a leitura não exige usuário. Id fora do cadastro dá 401 | papeis, api |
| T10 | F4 | R, T | Ação negada ou trilha alterada depois | Trilha append-only: trigger no banco recusa UPDATE/DELETE em `acao`; teste prova a recusa; toda ação grava ator, momento e `correlation_id` (I11) **[issue]** | auditoria, banco |
| T11 | F4 | T | Pagamento duplicado por reenvio ou retry | Hash único (I1), `Idempotency-Key` em ações e envio ao ERP (ADR-0011), passos idempotentes (ADR-0004) | ingestao, worker, exportacao |
| T12 | F4 | T | CSV de exportação com fórmula (`=HYPERLINK(...)`) abre no Excel do usuário | Células iniciadas por `= + - @` prefixadas com `'` no CSV; teste **[issue]** | exportacao |
| T13 | F5 | D | Visitante abusa da demo (uploads em massa, cota do LLM) | LLM offline por padrão; disco efêmero reseta no boot. **No servidor (#113):** limite global de envios por janela fixa (`HELIX_API_MAX_UPLOADS`, padrão 20; `HELIX_API_UPLOAD_WINDOW_SECONDS`, padrão 3600), contado antes de ler o corpo, com 429 e `Retry-After`; todo envio conta, até o recusado. Contador único do processo: `X-Helix-User`, cookie e `X-Forwarded-For` não escolhem o balde, então não o zeram. Limite de 10 MB por arquivo e de 64 KB nas demais rotas de escrita (T2). Provas: `tests/api/test_protection.py`. Custo aceito: um visitante esgota a cota dos outros até a janela virar. O limite por sessão do Streamlit (`HELIX_UI_MAX_UPLOADS_PER_SESSION`) segue até a #115 | deploy, fila, api |
| T14 | F5 | I | Stack trace ou detalhe interno na resposta | Erros em RFC 9457 sem traceback; `debug` desligado em produção **[issue]** | api |
| T15 | F6 | T | Dependência ou action comprometida | `uv sync --locked`, Actions fixadas por SHA, `permissions: contents: read`, Dependabot (ADR-0013) | ci |
| T16 | F7 | T, I | Documento enviado (XML, PDF) executa script no navegador de quem o abre (XSS pela rota do arquivo) | `GET /documents/{id}/file` devolve os bytes originais com o tipo vindo dos magic bytes, nunca do nome nem do envio; o XML sai como `text/plain`, nunca interpretado como XML ou HTML; todo cabeçalho de resposta leva `X-Content-Type-Options: nosniff`, `Referrer-Policy: no-referrer`, `X-Frame-Options: SAMEORIGIN` e `Strict-Transport-Security`; rotas `/api/v1/*` levam `Content-Security-Policy: default-src 'none'; frame-ancestors 'self'`; nome de arquivo na resposta é o id do documento, nunca o nome enviado (T4). Sem CORS: outra origem não lê as respostas. Provas: `tests/api/test_protection.py` (XML com `<script>` e PDF com `/JS`). Residual: o visualizador de PDF do navegador roda o JavaScript do PDF no sandbox dele; conferido na #114 em Chromium real (Playwright): o PDF abre embutido em `<iframe>` com a CSP `default-src 'none'` da API, sem precisar afrouxá-la (teste `web/e2e/helix.spec.ts`) | api |
| T17 | F5 | I | Contrato da API exposto em `/docs` e `/openapi.json` | **Públicos, por decisão:** é portfólio, o contrato já é `docs/api/openapi.json` no repositório e não há segredo nele; as rotas são as mesmas que o visitante alcança sem a página. O Swagger UI não leva o CSP das rotas `/api/v1/*`, que o quebraria | api |

## Riscos aceitos (perfil portfólio)
- T8 e T9: aceitos por decisão de escopo; declarados no README.
- Sem criptografia em repouso: SQLite efêmero com dados fictícios.
- Sem WAF/anti-DDoS: o Render free dorme; o pior caso é a demo indisponível.
