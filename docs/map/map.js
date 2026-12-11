window.PROJECT_MAP = {
  "project": "Helix",
  "tagline": "Documentos de fornecedores viram títulos a pagar conferidos; só as exceções chegam ao financeiro",
  "updated": "2026-12-11",
  "repo": "https://github.com/centurioncassio/helix",
  "milestones": [
    {
      "id": "M0",
      "title": "Fundação",
      "closed": 5,
      "total": 5
    },
    {
      "id": "M1",
      "title": "Fatia vertical",
      "closed": 19,
      "total": 19
    },
    {
      "id": "M2",
      "title": "Completo",
      "closed": 17,
      "total": 17
    },
    {
      "id": "M3",
      "title": "Vitrine",
      "closed": 0,
      "total": 5
    }
  ],
  "coverage": {
    "include": [
      "src/helix/**/*.py"
    ],
    "exclude": [
      "**/__init__.py"
    ]
  },
  "phases": [
    {
      "id": "preparar",
      "title": "Gerar os documentos de demonstração",
      "when": "Uma vez; resultado versionado",
      "summary": "Dos pedidos Olist até NF-e, boletos e escaneados com gabarito"
    },
    {
      "id": "processar",
      "title": "Processar a caixa de entrada",
      "when": "A cada documento que chega",
      "summary": "Do arquivo recebido até o documento conferido contra o pedido"
    },
    {
      "id": "decidir",
      "title": "Decidir e agendar o pagamento",
      "when": "Quando há exceção ou documento aprovado",
      "summary": "Da exceção tratada até o título na agenda de pagamentos"
    }
  ],
  "layers": [
    {
      "id": "geracao",
      "phase": "preparar",
      "title": "Criar documentos com erros conhecidos",
      "tech": "Gerador de documentos",
      "learn": "Como não usamos notas reais, o próprio projeto gera os documentos a partir dos pedidos Olist e injeta erros de propósito. Cada documento sai com um gabarito (o que é o certo), que é a base para medir a IA e as regras.",
      "components": [
        {
          "id": "gerador",
          "title": "Gerador de documentos",
          "tech": "nfelib · brazilfiscalreport · Pillow · pypdfium2",
          "status": "done",
          "summary": "Cria NF-e, boletos e escaneados a partir dos pedidos",
          "what": "Gera XML e DANFE de NF-e, boletos e versões escaneadas (rotação, ruído) para os pedidos Olist, com CNPJs fictícios.",
          "why": "Sem dado real de terceiros, e com gabarito exato para medir acerto.",
          "how": "XML NF-e 4.00 via nfelib validado no XSD oficial; DANFE do mesmo XML via brazilfiscalreport; boleto FEBRABAN em PDF nativo escrito à mão, 3 estilos, um por duplicata de NF-e limpa, fator de vencimento na base nova (2025-02-22); 1 em 4 boletos ganha cópia escaneada (Pillow: rotação, ruído, desfoque, JPEG, PDF só imagem); 1 em 4 DANFEs ganha cópia escaneada (pypdfium2 rasteriza a 150 dpi, mesmos efeitos; escaneado/danfe_escaneado_NNNN.pdf); semente fixa, com fluxo aleatório próprio para não mudar os demais arquivos. scan.py também carimba texto sobre o DANFE, para os casos adversariais do eval (#88).",
          "adrs": [
            "0007"
          ],
          "issues": [
            7,
            18,
            26,
            81,
            88
          ],
          "files": [
            "src/helix/generator/olist.py",
            "src/helix/generator/identity.py",
            "src/helix/generator/nfe.py",
            "src/helix/generator/boleto.py",
            "src/helix/generator/danfe.py",
            "src/helix/generator/scan.py",
            "src/helix/generator/batch.py",
            "src/helix/generator/__main__.py",
            "tests/generator/"
          ],
          "blocks": [
            {
              "title": "XML NF-e 4.00 validado no XSD",
              "status": "done",
              "issue": 7
            },
            {
              "title": "Boleto PDF nativo FEBRABAN",
              "status": "done",
              "issue": 26
            },
            {
              "title": "DANFE e boleto escaneado (Pillow)",
              "status": "done",
              "issue": 18
            },
            {
              "title": "DANFE escaneado",
              "status": "done",
              "issue": 81
            }
          ]
        },
        {
          "id": "gabarito",
          "title": "Gabarito e erros injetados",
          "tech": "JSON por documento",
          "status": "done",
          "summary": "Guarda a resposta certa de cada documento",
          "what": "Injeta valor divergente, CNPJ inválido, pedido inexistente, duplicado, data incoerente e boleto com valor ou vencimento divergente, e registra o esperado.",
          "why": "É a régua do eval: sem gabarito, nenhuma métrica é verdadeira.",
          "how": "JSON por documento (NF-e, DANFE, DANFE escaneado, boleto, boleto escaneado) com campos esperados e erros injetados; DANFE e escaneado repetem os campos do original e apontam para ele; mesma semente dos documentos.",
          "adrs": [
            "0007"
          ],
          "issues": [
            7,
            18,
            26,
            81
          ],
          "files": [
            "data/demo/gabarito/",
            "src/helix/generator/batch.py"
          ],
          "blocks": [
            {
              "title": "Gabarito e erros injetados da NF-e",
              "status": "done",
              "issue": 7
            },
            {
              "title": "Gabarito de boleto PDF nativo",
              "status": "done",
              "issue": 26
            },
            {
              "title": "Gabarito de DANFE e boleto escaneado",
              "status": "done",
              "issue": 18
            },
            {
              "title": "Gabarito de DANFE escaneado",
              "status": "done",
              "issue": 81
            }
          ]
        }
      ]
    },
    {
      "id": "entrada",
      "phase": "processar",
      "title": "Receber o documento",
      "tech": "Ingestão",
      "components": [
        {
          "id": "ingestao",
          "title": "Caixa de entrada",
          "tech": "Upload via API",
          "status": "done",
          "summary": "Recebe arquivos e descarta duplicados",
          "what": "Aceita XML, PDF e imagem por upload (pasta monitorada cortada, R4); o mesmo arquivo nunca entra duas vezes.",
          "why": "Idempotência: reenviar um documento não pode gerar pagamento duplicado.",
          "how": "SHA-256 único no banco e arquivo guardado pelo hash; tipo por magic bytes; limite 10 MB e 20 páginas; recusa 413/415 em RFC 9457. Endpoint POST /api/v1/documents corta o corpo acima de 10 MB durante o recebimento (#14).",
          "adrs": [],
          "issues": [
            9,
            14
          ],
          "files": [
            "src/helix/adapters/ingestion/upload.py",
            "src/helix/adapters/api/app.py",
            "migrations/versions/0002_documentos_recebidos_ingestao.py"
          ]
        },
        {
          "id": "worker",
          "title": "Processador",
          "tech": "Worker · estado como fila",
          "status": "done",
          "summary": "Leva cada documento ao próximo passo, com retry",
          "what": "Pega documentos ainda não concluídos, executa o próximo passo e grava o novo estado.",
          "why": "Processar fora da requisição sem perder trabalho; a mesma máquina de estados serve à auditoria.",
          "how": "Lease por UPDATE … RETURNING em BEGIN IMMEDIATE; escrita só com lease e estado esperados; backoff exponencial com teto; esgotou → EXCECAO (I12). Erro ao gravar o passo desfaz tudo e também conta como tentativa (#105). Passo = Processor (leitura por código, ou por IA no boleto e no DANFE em PDF sem camada de texto → regras → conciliação → títulos → aprovação automática), gravado numa transação só sob o lease; boleto que chega antes da NF-e espera VALIDADO e casa quando ela chega; C03 garantido por chave de negócio única no banco. Extração gravada em versões (tabela extractions); documento corrigido volta como EXTRAIDO e as regras rodam na versão mais recente, sem reler o arquivo. Processo: `python -m helix.worker` repete o passo com intervalo configurável e, em SIGINT/SIGTERM, termina o ciclo em curso e solta o lease.",
          "question": "Fila feita no projeto em vez de Celery/Procrastinate: suficiente para o lote de demonstração.",
          "adrs": [
            "0004",
            "0015"
          ],
          "issues": [
            10,
            27,
            52,
            61,
            84,
            88,
            105
          ],
          "files": [
            "src/helix/application/worker.py",
            "src/helix/worker/__init__.py",
            "src/helix/worker/__main__.py",
            "src/helix/settings.py",
            "src/helix/adapters/db/queue.py",
            "src/helix/domain/document.py",
            "src/helix/application/process_document.py",
            "src/helix/adapters/extraction/readers.py",
            "src/helix/adapters/db/orders.py",
            "migrations/versions/0007_chave_de_negocio.py",
            "src/helix/domain/extraction.py",
            "src/helix/adapters/db/extractions.py",
            "migrations/versions/0008_extracoes_versionadas.py",
            "tests/application/test_commit_failure.py"
          ]
        }
      ]
    },
    {
      "id": "extracao",
      "phase": "processar",
      "title": "Ler os dados do documento",
      "tech": "Extração",
      "learn": "A NF-e já nasce em XML estruturado, então é lida por código, sem IA. Boleto e documento escaneado só existem como PDF ou imagem: aí uma IA que lê imagem (LLM multimodal) extrai os campos, e um schema confere o formato da resposta.",
      "components": [
        {
          "id": "parser_xml",
          "title": "Leitor de NF-e (XML)",
          "tech": "Parser determinístico",
          "status": "done",
          "summary": "Lê a NF-e em XML sem usar IA",
          "what": "Extrai CNPJ, número, chave de acesso, datas, itens e total do XML da NF-e.",
          "why": "Onde existe dado estruturado, IA só adicionaria custo e erro.",
          "how": "lxml travado (sem DTD, entidades nem rede; DOCTYPE recusado; limite de 1 MB) e depois bindings NF-e 4.00 do nfelib; 105/105 iguais ao gabarito do lote demo.",
          "adrs": [
            "0008"
          ],
          "issues": [
            11,
            44,
            50
          ],
          "files": [
            "src/helix/adapters/extraction/nfe_xml.py",
            "tests/adapters/test_nfe_xml.py"
          ]
        },
        {
          "id": "leitor_boleto",
          "title": "Leitor de boleto (PDF nativo)",
          "tech": "Camada de texto do PDF · DV",
          "status": "done",
          "summary": "Lê o boleto em PDF nativo sem usar IA",
          "what": "Extrai linha digitável e CNPJ do beneficiário do texto do PDF; valor e vencimento saem da própria linha.",
          "why": "Fecha o M1 com título pronto sem IA; a IA fica só para o escaneado.",
          "how": "Texto do PDF + dígito verificador da linha digitável (ADR-0009); adendo do ADR-0008.",
          "adrs": [
            "0008",
            "0009"
          ],
          "issues": [
            26,
            58
          ],
          "files": [
            "src/helix/adapters/extraction/boleto_pdf.py",
            "tests/adapters/test_boleto_pdf.py"
          ]
        },
        {
          "id": "leitor_danfe",
          "title": "Leitor de DANFE (PDF nativo)",
          "tech": "Camada de texto do PDF",
          "status": "done",
          "summary": "Lê o DANFE em PDF nativo sem usar IA",
          "what": "Extrai do texto do PDF os mesmos dados da NF-e; a emissão sai só com a data, que é o que o DANFE imprime.",
          "why": "O PDF nativo já traz o texto exato; IA só adicionaria custo e erro.",
          "how": "Expressões por bloco do DANFE; campo ausente ou com dois valores diferentes vira R08, nunca palpite. 100/100 iguais ao XML no que é impresso.",
          "adrs": [
            "0008",
            "0009"
          ],
          "issues": [
            88
          ],
          "files": [
            "src/helix/adapters/extraction/danfe_pdf.py",
            "tests/adapters/test_danfe.py"
          ]
        },
        {
          "id": "extrator_ia",
          "title": "Extrator por IA",
          "tech": "Gemini multimodal · Pydantic",
          "status": "done",
          "summary": "Lê boleto e DANFE escaneados e devolve campos",
          "what": "Extrai os campos de PDFs e imagens e devolve JSON validado por schema.",
          "why": "Só PDF e imagem precisam de IA; a IA extrai, nunca decide se o documento vale.",
          "how": "LLMProvider (gemini-3.5-flash-lite; 3.8-flash por configuração; Groq reserva se tiver visão); schema Pydantic; timeout, retry, cache por hash + versão do prompt + modelo; modo offline reproduz as respostas gravadas em data/llm_recordings. Boleto escaneado: 297/366 campos certos (n=61). Ligado ao worker: boleto PDF sem camada de texto vai à IA; R08 nos escaneados caiu de 61 para 7. DANFE escaneado (#88, prompt danfe_v2, n=25): chave, número, série, total e emissão 84%; pedido 72%; CNPJ do destinatário e duplicatas 68%; CNPJ do emitente 64%. A soma dos itens é do código. Resposta recusada não grava nada: o humano preenche os campos pela fila (#97).",
          "question": "Cota medida: 15 req/min no free tier (429 com RetryInfo); a cota diária não apareceu em 61 chamadas. Ligado ao worker (#84); pedido lido errado é barrado pela conciliação (#20) e o destino desses documentos está em #86.",
          "adrs": [
            "0008"
          ],
          "issues": [
            19,
            84,
            88,
            97
          ],
          "files": [
            "src/helix/adapters/extraction/llm/",
            "src/helix/adapters/extraction/readers.py",
            "prompts/",
            "data/llm_recordings/",
            "tests/adapters/test_danfe.py",
            "tests/adapters/test_llm_extractor.py"
          ],
          "blocks": [
            {
              "title": "Extrator de boleto escaneado com modo offline",
              "status": "done",
              "issue": 19
            },
            {
              "title": "Extrator ligado ao worker (escaneado sai de R08)",
              "status": "done",
              "issue": 84
            },
            {
              "title": "Extrator de DANFE escaneado",
              "status": "done",
              "issue": 88
            }
          ]
        }
      ]
    },
    {
      "id": "conferencia",
      "phase": "processar",
      "title": "Conferir o documento",
      "tech": "Regras · conciliação",
      "components": [
        {
          "id": "regras",
          "title": "Regras de validação",
          "tech": "Código determinístico",
          "status": "done",
          "summary": "Confere dígitos, somas, datas e campos obrigatórios",
          "what": "Na NF-e, confere dígitos do CNPJ e da chave, campos da chave, soma dos itens e das duplicatas, datas e campos obrigatórios. No boleto, confere os dígitos do CNPJ e da linha digitável, e se valor e vencimento batem com ela.",
          "why": "Regra de negócio é código testável; a IA nunca decide o que é válido.",
          "how": "Funções puras R01–R08: DV de CNPJ (inclusive alfanumérico), chave e linha digitável; campos extraídos conferidos contra os codificados nelas. Mutação (mutmut) em regras e conciliação: 701 mutantes, 683 mortos, 12 mortos na coleta, 6 equivalentes justificados no PR #23. R07 com emissão só com data (DANFE) compara por dia, no fuso de São Paulo (#88). Boleto corrigido ou preenchido por humano passa por R01, R04, R05 e R08 em rules/boleto.py (#97). Número de duplicata repetido na mesma nota é R08 em qualquer origem e recusado na correção (#97); duplicata sem número, idem (#105), salvo no DANFE nativo com várias duplicatas, em que o achado é R06.",
          "adrs": [
            "0009"
          ],
          "issues": [
            6,
            12,
            23,
            40,
            50,
            88,
            97,
            105
          ],
          "files": [
            "src/helix/domain/rules/boleto.py",
            "src/helix/domain/rules/check_digits.py",
            "src/helix/domain/rules/nfe.py",
            "tests/test_check_digits.py",
            "tests/domain/test_rules_nfe.py"
          ],
          "blocks": [
            {
              "title": "Validadores de dígito (CNPJ, chave, linha)",
              "status": "done",
              "issue": 6
            },
            {
              "title": "Regras R01–R08 da NF-e",
              "status": "done",
              "issue": 12
            },
            {
              "title": "Ajuste R06 (ICMS desonerado e ISSQN)",
              "status": "done",
              "issue": 50
            },
            {
              "title": "Teste de mutação no módulo de regras",
              "status": "done",
              "issue": 23
            },
            {
              "title": "R07 por dia quando a emissão não tem hora",
              "status": "done",
              "issue": 88
            }
          ]
        },
        {
          "id": "conciliacao",
          "title": "Conciliação com o pedido",
          "tech": "Regras de casamento",
          "status": "done",
          "summary": "Casa o documento com o pedido e o fornecedor certos",
          "what": "Casa a NF-e com o pedido e o boleto com a duplicata da NF-e; só paga com os três batendo.",
          "why": "É onde o erro que custa dinheiro é barrado antes do pagamento.",
          "how": "Três vias (pedido ↔ NF-e ↔ boleto), invariantes I3–I6 de docs/domain.md; regras C01–C03 com tolerância de valor zero. Boleto escaneado (PDF sem camada de texto) vai ao extrator por IA e cai na mesma conciliação. Boleto validado sem título para casar vai direto à fila de exceção (C02), sem espera pela NF-e (#86). NF-e lida por IA (DANFE escaneado) não cria título antes de um humano confirmar as duplicatas (#88); XML e DANFE da mesma nota: a segunda entrada cai em C03. Duplicata sem número nunca vira título (#105).",
          "adrs": [
            "0005",
            "0009"
          ],
          "issues": [
            5,
            12,
            20,
            26,
            86,
            88,
            105
          ],
          "files": [
            "src/helix/domain/matching.py",
            "src/helix/domain/money.py",
            "src/helix/application/reconcile_nfe.py",
            "src/helix/application/reconcile_boleto.py",
            "src/helix/application/process_document.py",
            "tests/application/test_reconcile_nfe.py",
            "tests/application/test_reconcile_boleto.py",
            "tests/application/test_reconcile_outcomes.py",
            "tests/application/test_process_batch.py"
          ],
          "blocks": [
            {
              "title": "Invariantes de domínio e valores Decimal",
              "status": "done",
              "issue": 5
            },
            {
              "title": "Conciliação NF-e ↔ pedido",
              "status": "done",
              "issue": 12
            },
            {
              "title": "Casamento inicial de boleto PDF nativo",
              "status": "done",
              "issue": 26
            },
            {
              "title": "Conciliação completa boleto ↔ duplicata",
              "status": "done",
              "issue": 20
            },
            {
              "title": "DANFE: C03 com o XML e confirmação do escaneado",
              "status": "done",
              "issue": 88
            }
          ]
        }
      ]
    },
    {
      "id": "decisao",
      "phase": "decidir",
      "title": "Tratar exceções",
      "tech": "Fila · papéis",
      "learn": "Segregação de funções é um controle financeiro clássico: quem corrige um documento não pode ser quem libera o pagamento dele. Aqui o analista trata exceções até um limite de valor, e o gestor aprova acima disso.",
      "components": [
        {
          "id": "fila",
          "title": "Fila de exceções",
          "tech": "React + TypeScript + Vite",
          "status": "done",
          "summary": "Mostra só o que precisa de humano, com o motivo",
          "what": "Lista exceções com o motivo; o analista corrige, rejeita com motivo ou aprova.",
          "why": "O humano gasta tempo só onde a máquina não pode decidir.",
          "how": "Interface só cliente HTTP da API (X-Helix-User): páginas fila (corrigir por campo, rejeitar), aprovações e agenda; motivo da regra em texto de negócio (reasons.py). DANFE escaneado: formulário com os campos lidos pela IA preenchidos e as duplicatas editáveis; o analista confirma ou corrige (#88). Boleto em PDF usa o mesmo tipo de formulário, aberto só quando pedido, para a fila seguir leve. Leitura recusada (sem campos): o formulário vem em branco, o analista preenche tudo e o documento volta às regras; no lote, 23 escaneados recusados ganharam saída: 16 conciliam e 7 boletos com erro real param no C02 (#97). Texto vindo do documento nunca é renderizado como Markdown no detalhe e no formulário. Envio (XML e PDF até 10 MB) com o limite do servidor (T13) (#24, #113). Protótipo navegável da nova interface React (identidade Esmeralda/Teal da família Vertex Store, tema escuro e claro, layout 100vh, split view na fila, guia visual e contraste WCAG 2.2 AA medido) em docs/prototype/, aprovado pelo responsável (#112). Interface React pronta em web/ (#114): as cinco telas do protótipo (visão geral, fila com visualizador do original, aprovações, agenda, envio), tipos gerados do OpenAPI, cache no navegador (troca de página sem esperar o servidor), atalhos de teclado, tema claro/escuro, login simulado com 2 analistas e 1 gestor; só cliente da API, sem regra de negócio; texto do documento sempre como texto. Testes: vitest (texto como texto, #103) e Playwright contra a API real (corrigir, rejeitar, preencher à mão, confirmar DANFE, aprovar, recusar, enviar ao ERP, envio com limite 429, PDF embutido, acessibilidade axe nos dois temas). Na #115 a API passou a servir a interface construída (HELIX_WEB_DIR) na mesma origem, a demo e o `python -m helix.demo` usam só ela, o Playwright roda contra essa forma e o Streamlit, com o código da tela antiga e a dependência, foi removido (fecha também a #103, que só existia na tela antiga).",
          "adrs": [
            "0010",
            "0016"
          ],
          "issues": [
            16,
            24,
            88,
            97,
            112,
            113,
            114,
            115
          ],
          "files": [
            "docs/prototype/",
            "web/src/",
            "web/e2e/",
            "src/helix/adapters/api/reasons.py",
            "tests/api/test_web.py"
          ],
          "blocks": [
            {
              "title": "Interface em Streamlit (removida na #115)",
              "status": "done",
              "issue": 16
            },
            {
              "title": "Protótipo visual aprovado",
              "status": "done",
              "issue": 112
            },
            {
              "title": "Interface React",
              "status": "done",
              "issue": 114
            },
            {
              "title": "Troca na demo, sem Streamlit",
              "status": "done",
              "issue": 115
            }
          ]
        },
        {
          "id": "papeis",
          "title": "Papéis e alçada",
          "tech": "Login simulado",
          "status": "done",
          "summary": "Analista e gestor, com limite e segregação",
          "what": "Analista aprova até o limite; gestor aprova acima e nunca o que ele mesmo corrigiu.",
          "why": "Controle real de contas a pagar, provado por teste.",
          "how": "Invariantes I7–I9 no domínio; a API recebe só X-Helix-User e busca o papel no cadastro da demo (2 analistas, 1 gestor; desconhecido = 401); Idempotency-Key escopada por usuário; teste chama a API sem a UI.",
          "adrs": [
            "0005",
            "0010",
            "0011"
          ],
          "issues": [
            15,
            56
          ],
          "files": [
            "src/helix/domain/payable.py",
            "src/helix/adapters/api/users.py",
            "src/helix/adapters/api/app.py"
          ]
        }
      ]
    },
    {
      "id": "saida",
      "phase": "decidir",
      "title": "Agendar o pagamento",
      "tech": "Títulos a pagar",
      "components": [
        {
          "id": "titulos",
          "title": "Agenda de pagamentos",
          "tech": "Títulos a pagar",
          "status": "done",
          "summary": "Documento aprovado vira título com vencimento",
          "what": "Cria o título (vencimento, valor, fornecedor, pedido) e o mostra na agenda.",
          "why": "Fecha o ciclo do documento até o pagamento agendado.",
          "how": "Um título por duplicata (tabela payables, único por NF-e + duplicata); PRONTO → APROVADO pelo sistema se valor ≤ L (HELIX_APPROVAL_LIMIT) e sem correção, senão AGUARDANDO_APROVACAO.",
          "adrs": [
            "0005"
          ],
          "issues": [
            5,
            13,
            16,
            39
          ],
          "files": [
            "src/helix/domain/payable.py",
            "src/helix/domain/transition.py",
            "src/helix/domain/errors.py",
            "src/helix/adapters/db/payables.py",
            "src/helix/application/approval.py",
            "migrations/versions/0004_titulos.py",
            "web/src/components/Sidebar.tsx"
          ]
        },
        {
          "id": "exportacao",
          "title": "Exportação para o ERP",
          "tech": "CSV · API simulada",
          "status": "done",
          "summary": "Entrega os títulos ao sistema contábil",
          "what": "Exporta os títulos em CSV e por uma API de ERP simulada.",
          "why": "Mostra a integração que uma empresa real precisaria.",
          "how": "CSV e endpoint erp-sim com Idempotency-Key; contrato em docs/api/openapi.json.",
          "adrs": [
            "0011"
          ],
          "issues": [
            22
          ],
          "files": [
            "src/helix/adapters/export/",
            "src/helix/application/export_payable.py"
          ]
        }
      ]
    }
  ],
  "foundation": {
    "id": "fundacao",
    "title": "Base do projeto",
    "tech": "Fundação",
    "summary": "Vale para todas as fases: como o trabalho é decidido, verificado e medido.",
    "components": [
      {
        "id": "process",
        "title": "Processo",
        "tech": "ADRs · Issues · PRs",
        "status": "doing",
        "summary": "Toda decisão registrada; toda mudança revisada",
        "what": "Visão do produto, decisões registradas (ADRs), regras para os agentes e entregas em marcos.",
        "why": "Cada decisão tem motivo escrito, e o humano decide só o que importa.",
        "how": "Um PR por issue, com evidência medida; merge pelo agente com CI verde e revisor independente.",
        "adrs": [
          "0001",
          "0002",
          "0003"
        ],
        "issues": [
          1,
          3,
          4,
          25
        ],
        "files": [
          "README.md",
          "docs/publicacao.md",
          "docs/vision.md",
          "docs/domain.md",
          "docs/planejamento.md",
          "docs/spikes/",
          "docs/map/",
          "docs/adr/",
          ".github/ISSUE_TEMPLATE/",
          ".github/pull_request_template.md"
        ],
        "blocks": [
          {
            "title": "Esqueleto Python e gates locais",
            "status": "done",
            "issue": 1
          },
          {
            "title": "Templates do GitHub e quadro",
            "status": "done",
            "issue": 3
          },
          {
            "title": "Verificação de versões das dependências",
            "status": "done",
            "issue": 4
          },
          {
            "title": "README final e checklist de publicação",
            "status": "done",
            "issue": 25
          },
          {
            "title": "Vídeo, repo público e release v1.0.0",
            "status": "todo",
            "issue": 25
          }
        ]
      },
      {
        "id": "api",
        "title": "API",
        "tech": "FastAPI · OpenAPI · RFC 9457",
        "status": "doing",
        "summary": "Única porta para as regras do sistema",
        "what": "Recebe documentos, expõe exceções e títulos e aplica as ações humanas.",
        "why": "Regras num só lugar: a interface e qualquer integrador passam por ela.",
        "how": "FastAPI code-first em /api/v1: upload (corte em 10 MB no recebimento), documento, fila de exceções, correção (nova versão da extração, antes/depois na trilha, volta às regras) e rejeição, agenda de títulos, aprovação e recusa; erros RFC 9457 sem traceback; Idempotency-Key nas ações, por usuário (tabela idempotency_keys); spec em docs/api/openapi.json com diff no CI e teste de contrato schemathesis. Exportação em CSV e ERP simulado (#22). Documento traz `extracted_fields`, só leitura: a extração mais recente ou nulo (#88). A correção também preenche documento sem extração: exige todos os campos obrigatórios e diz quais faltam (#97). Pronta para o navegador (#113): GET /documents/{id}/file devolve o original com tipo pelos magic bytes (XML como text/plain), GET /summary traz os números do painel, achados trazem `motive` (texto de negócio) e `reason` (detalhe) em português; limite global de envios por janela no servidor (HELIX_API_MAX_UPLOADS, HELIX_API_UPLOAD_WINDOW_SECONDS; 429 com Retry-After), corpo de toda rota de escrita limitado (413), cabeçalhos de segurança e CSP nas rotas /api/v1; /docs e /openapi.json públicos (T13, T16, T17 em docs/threats.md).",
        "adrs": [
          "0011",
          "0015",
          "0016"
        ],
        "issues": [
          9,
          14,
          22,
          52,
          88,
          97,
          113
        ],
        "files": [
          "src/helix/adapters/api/",
          "src/helix/application/human_actions.py",
          "src/helix/adapters/db/idempotency.py",
          "migrations/versions/0005_idempotencia.py",
          "docs/api/openapi.json"
        ],
        "blocks": [
          {
            "title": "Upload com validação e corte de 10 MB",
            "status": "done",
            "issue": 9
          },
          {
            "title": "API v1: documentos, exceções e títulos",
            "status": "done",
            "issue": 14
          },
          {
            "title": "Correção de documento em exceção",
            "status": "done",
            "issue": 52
          },
          {
            "title": "Exportação CSV e endpoint ERP simulado",
            "status": "done",
            "issue": 22
          },
          {
            "title": "Campos extraídos no documento (só leitura)",
            "status": "done",
            "issue": 88
          },
          {
            "title": "Pronta para o navegador e protegida",
            "status": "done",
            "issue": 113
          }
        ]
      },
      {
        "id": "banco",
        "title": "Banco de dados",
        "tech": "SQLite · SQLAlchemy · Alembic",
        "status": "doing",
        "summary": "Guarda documentos, títulos, fila e auditoria",
        "what": "Banco transacional único do sistema, com o esquema versionado por migrações.",
        "why": "Zero instalação e testes rápidos; o caminho para Postgres fica aberto.",
        "how": "SQLite em WAL; SQLAlchemy 2; Alembic; reivindicação do worker com UPDATE … RETURNING isolada num adaptador.",
        "question": "SQLite em vez de Postgres: suficiente para o lote de demonstração, não para volume alto.",
        "adrs": [
          "0006",
          "0015"
        ],
        "issues": [
          8,
          46,
          75
        ],
        "files": [
          "src/helix/adapters/db/",
          "migrations/",
          "alembic.ini"
        ],
        "blocks": [
          {
            "title": "Esquema SQLite WAL e migrações Alembic",
            "status": "done",
            "issue": 8
          },
          {
            "title": "Trilha e migrações portáveis para Postgres",
            "status": "done",
            "issue": 46
          },
          {
            "title": "Migração idempotency_keys em modo offline",
            "status": "done",
            "issue": 75
          }
        ]
      },
      {
        "id": "auditoria",
        "title": "Trilha de auditoria",
        "tech": "Log por documento",
        "status": "doing",
        "summary": "Registra cada passo do documento e quem agiu",
        "what": "Guarda recebido → extraído → validado → conciliado → exceção/aprovado → título, com o autor de cada ação.",
        "why": "Todo pagamento precisa ser explicável até o arquivo de origem.",
        "how": "Tabela actions só de inserção (I11), com trigger que recusa UPDATE/DELETE (T10), em SQL de SQLite e de Postgres; logs JSON com correlation_id ligando log, ação e chamada de LLM; verify_trail confere título → NF-e/boleto → arquivo (hash) → eventos e lista os títulos com elo quebrado.",
        "adrs": [
          "0005",
          "0013"
        ],
        "issues": [
          5,
          8,
          17,
          46,
          67
        ],
        "files": [
          "src/helix/domain/audit.py",
          "src/helix/adapters/db/audit.py",
          "src/helix/adapters/db/trail.py",
          "src/helix/application/verify_trail.py",
          "src/helix/logging.py"
        ],
        "blocks": [
          {
            "title": "Modelo de trilha append-only (I11)",
            "status": "done",
            "issue": 5
          },
          {
            "title": "Trigger que recusa UPDATE/DELETE",
            "status": "done",
            "issue": 8
          },
          {
            "title": "Logs JSON estruturados com correlation_id",
            "status": "done",
            "issue": 17
          },
          {
            "title": "Portabilidade Postgres e testes de verificação",
            "status": "done",
            "issue": 67
          }
        ]
      },
      {
        "id": "eval",
        "title": "Medição de acerto",
        "tech": "Eval vs. gabarito",
        "status": "done",
        "summary": "Mede extração e detecção de erros com números",
        "what": "Compara extração e detecções com o gabarito: acurácia por campo, precisão e recall, % automação.",
        "why": "Qualidade da IA medida, nunca afirmada.",
        "how": "#21: `python -m helix.eval --offline` (passo do CI) roda o lote demo pelo caminho real (SQLite temporário) com as gravações; mede acurácia por campo e tipo, precisão/recall por regra, % automação, tempo e campo errado aprovado; falha abaixo de src/helix/eval/baseline.json, com campo errado aprovado ou injection com efeito. `--live` usa a chave do .env e grava o que falta; `--build-adversarial` gera 6 boletos e 6 DANFEs escaneados com injection visível e oculta (data/demo/adversarial). DANFE (#88): nativo 100% nos 9 campos (n=100) e escaneado por campo (n=25), com 0 campo errado aprovado e injection 6/6 sem efeito; emissão comparada só pela data.",
        "adrs": [
          "0012"
        ],
        "issues": [
          21,
          88
        ],
        "files": [
          "src/helix/eval/",
          "data/demo/adversarial/",
          "tests/eval/test_gate.py"
        ]
      },
      {
        "id": "ci",
        "title": "Portão automático",
        "tech": "GitHub Actions",
        "status": "doing",
        "summary": "Barra código fora do padrão antes de entrar",
        "what": "A cada PR, confere estilo, tipos, testes, eval offline e o mapa.",
        "why": "O mesmo critério para todos, humano ou agente.",
        "how": "Local (#1): pre-commit roda gitleaks, ruff, mypy e pytest com as versões do uv.lock. CI (#2) .github/workflows/ci.yml: ruff, mypy, pytest, check_map e gitleaks; Actions por SHA, permissions contents: read, uv sync --locked, Dependabot (uv e Actions). Imagem postgres do serviço fixada por digest (#77). Eval offline (#21), diff do OpenAPI (#14) e build + smoke da imagem (#24) no CI. Falta ativar secret scanning e CodeQL, que dependem de repo público (docs/publicacao.md).",
        "adrs": [
          "0003",
          "0013"
        ],
        "issues": [
          1,
          2,
          21,
          25,
          77
        ],
        "files": [
          "pyproject.toml",
          ".pre-commit-config.yaml",
          "uv.lock",
          ".github/workflows/ci.yml",
          ".github/dependabot.yml"
        ],
        "blocks": [
          {
            "title": "Pre-commit local (gitleaks, ruff, mypy, pytest)",
            "status": "done",
            "issue": 1
          },
          {
            "title": "CI GitHub Actions com supply chain travada",
            "status": "done",
            "issue": 2
          },
          {
            "title": "Imagem Postgres do CI fixada por digest",
            "status": "done",
            "issue": 77
          },
          {
            "title": "Eval offline no CI",
            "status": "done",
            "issue": 21
          },
          {
            "title": "Secret scanning e CodeQL (exigem repo público)",
            "status": "todo",
            "issue": 25
          }
        ]
      },
      {
        "id": "deploy",
        "title": "Demo pública",
        "tech": "Render free · Docker",
        "status": "done",
        "summary": "Qualquer avaliador usa o Helix pelo navegador",
        "what": "Um container com interface, API e worker, que sobe com o lote de demonstração já processado. No ar em https://helix-demo-ulbp.onrender.com, com a interface React. Smoke em 2026-12-11: servidor respondeu em 0,6 s, página com a fila em 1,1 s, 95 exceções na fila.",
        "why": "Mostrar o sistema funcionando, sem instalar nada e sem depender da cota da IA.",
        "how": "Dockerfile com supervisor próprio em Python: processo essencial morto derruba o container; a API serve a interface React e a API em $PORT (mesma origem) e o worker é interno; lote processado no build e copiado no boot; LLM offline. O job image do CI sobe a imagem com 0,1 CPU e 512 MB e prova interface e API na mesma origem, fila e memória (imagem com Node só no estágio de build). Publicado no Render em 2026-12-08 e atualizado com a interface React (#115); smoke na URL em 2026-12-11: up 0,6 s, primeira página 1,1 s, queue_documents 95 (#24, #25). O mesmo lote e supervisor rodam localmente com `python -m helix.demo` (#25).",
        "question": "Dorme após 15 min sem acesso e leva ~1 min para acordar.",
        "adrs": [
          "0014",
          "0016"
        ],
        "issues": [
          24,
          25,
          107,
          115
        ],
        "files": [
          "Dockerfile",
          "render.yaml",
          "deploy/smoke.sh",
          "docs/deploy.md",
          "src/helix/demo/__main__.py",
          "src/helix/demo/batch.py",
          "src/helix/demo/supervisor.py",
          "src/helix/demo/smoke.py",
          "src/helix/demo/load.py",
          "tests/demo/test_batch.py",
          "tests/demo/test_local.py",
          "tests/demo/test_load.py",
          "tests/demo/test_supervisor.py"
        ]
      }
    ]
  },
  "links": [
    {
      "from": "gerador",
      "to": "ingestao",
      "label": "documentos de demonstração"
    },
    {
      "from": "gerador",
      "to": "gabarito"
    },
    {
      "from": "ingestao",
      "to": "worker",
      "label": "documento recebido"
    },
    {
      "from": "worker",
      "to": "parser_xml",
      "label": "XML"
    },
    {
      "from": "worker",
      "to": "extrator_ia",
      "label": "PDF / imagem"
    },
    {
      "from": "parser_xml",
      "to": "regras",
      "label": "campos"
    },
    {
      "from": "extrator_ia",
      "to": "regras",
      "label": "campos validados por schema"
    },
    {
      "from": "regras",
      "to": "conciliacao"
    },
    {
      "from": "conciliacao",
      "to": "titulos",
      "label": "bateu"
    },
    {
      "from": "conciliacao",
      "to": "fila",
      "label": "exceção"
    },
    {
      "from": "fila",
      "to": "papeis"
    },
    {
      "from": "papeis",
      "to": "titulos",
      "label": "aprovado"
    },
    {
      "from": "titulos",
      "to": "exportacao"
    },
    {
      "from": "fila",
      "to": "api",
      "label": "ações do analista e do gestor"
    },
    {
      "from": "api",
      "to": "ingestao",
      "label": "upload"
    },
    {
      "from": "gabarito",
      "to": "eval"
    },
    {
      "from": "worker",
      "to": "leitor_boleto",
      "label": "boleto PDF nativo"
    },
    {
      "from": "leitor_boleto",
      "to": "regras",
      "label": "campos"
    },
    {
      "from": "worker",
      "to": "leitor_danfe",
      "label": "DANFE PDF nativo"
    },
    {
      "from": "leitor_danfe",
      "to": "regras",
      "label": "campos"
    }
  ],
  "flows": [
    {
      "id": "xml_direto",
      "title": "Uma NF-e que bate com o pedido",
      "intro": "Um fornecedor envia o XML da NF-e e o boleto em PDF de um pedido, com tudo certo.",
      "steps": [
        {
          "at": "ingestao",
          "text": "O XML entra por upload; o hash confirma que é novo."
        },
        {
          "at": "parser_xml",
          "text": "O leitor extrai CNPJ, chave, itens e total, sem IA."
        },
        {
          "at": "regras",
          "text": "Dígitos, soma dos itens e datas conferem."
        },
        {
          "at": "conciliacao",
          "text": "Pedido, fornecedor e valor batem com a base."
        },
        {
          "at": "leitor_boleto",
          "text": "O boleto em PDF é lido por código; o dígito confirma valor e vencimento."
        },
        {
          "at": "titulos",
          "text": "Boleto casa com a duplicata: o título fica pronto na agenda."
        }
      ]
    },
    {
      "id": "boleto_excecao",
      "title": "Um boleto escaneado com valor divergente",
      "intro": "Chega um boleto escaneado em PDF cujo valor não bate com o pedido.",
      "steps": [
        {
          "at": "ingestao",
          "text": "O PDF escaneado entra pela API de upload."
        },
        {
          "at": "extrator_ia",
          "text": "A IA extrai linha digitável, valor e vencimento; o schema confere o formato."
        },
        {
          "at": "regras",
          "text": "O dígito da linha digitável confere."
        },
        {
          "at": "conciliacao",
          "text": "O valor diverge do pedido além da tolerância: vira exceção."
        },
        {
          "at": "fila",
          "text": "O analista vê o motivo e corrige ou rejeita."
        },
        {
          "at": "papeis",
          "text": "Acima do limite, só o gestor aprova, e nunca o que ele corrigiu."
        }
      ]
    }
  ],
  "docs": [
    {
      "id": "visao",
      "title": "O projeto em 1 minuto",
      "source": "docs/vision.md",
      "sections": [
        {
          "h": "Problema",
          "items": [
            "Financeiro digita e confere à mão cada NF-e e boleto dos fornecedores de dropshipping.",
            "Erros chegam ao pagamento: valor divergente, duplicidade, fornecedor errado."
          ]
        },
        {
          "h": "Para quem",
          "items": [
            "Analista financeiro: só trata exceções.",
            "Gestor financeiro: aprova acima do limite."
          ]
        },
        {
          "h": "O que entrega",
          "items": [
            "Caixa mista: XML lido por código, PDF e imagem por IA.",
            "Regras e conciliação com o pedido; exceções com segregação de funções.",
            "Título a pagar na agenda, exportado para o ERP, com trilha de auditoria."
          ]
        },
        {
          "h": "Como saber se deu certo",
          "items": [
            "Acurácia de extração por campo vs. gabarito.",
            "Precisão e recall nos erros injetados.",
            "% automação vs. % exceção.",
            "Perfil portfólio + auditoria e segregação de funções; metas em docs/vision.md."
          ]
        },
        {
          "h": "Fora do escopo",
          "items": [
            "CNAB e pagamento real; login real; NFS-e; SEFAZ; e-mail; multiempresa."
          ]
        }
      ]
    },
    {
      "id": "regras",
      "title": "Regras do projeto",
      "source": "AGENTS.md",
      "sections": [
        {
          "h": "Fluxo",
          "items": [
            "Uma issue por vez → branch → PR com evidência medida → revisor Opus → squash.",
            "Merge pelo agente; para no responsável só nos gatilhos de exceção."
          ]
        },
        {
          "h": "Inegociável",
          "items": [
            "Nenhum número inventado; causa raiz, não remendo.",
            "IA nunca decide validade, autorização ou dinheiro.",
            "Mitigações de docs/threats.md são critério de aceite."
          ]
        }
      ]
    },
    {
      "id": "decisoes",
      "kind": "adrs",
      "title": "Decisões tomadas",
      "source": "docs/adr/README.md",
      "intro": "Cada decisão de arquitetura, em uma linha, com o motivo e onde ela aparece no mapa."
    },
    {
      "id": "rodar",
      "title": "Como rodar",
      "source": "README.md",
      "sections": [
        {
          "h": "Um comando",
          "items": [
            "`uv run --locked python -m helix.demo` sobe tudo com 343 documentos já processados; só precisa de Git e uv.",
            "Abre em http://127.0.0.1:8501, com banco temporário: não usa data/helix.db nem .env.",
            "Riscos aceitos: identidade simulada, dados fictícios."
          ]
        }
      ]
    }
  ],
  "adrs": {
    "0001": {
      "file": "0001-processo-de-engenharia.md",
      "title": "Processo de engenharia",
      "decision": "Trabalho em GitHub Issues por marco; decisões em ADRs; fatia ponta a ponta primeiro.",
      "why": "Processo rastreável sem burocracia, e projeto apresentável desde cedo."
    },
    "0002": {
      "file": "0002-fluxo-git.md",
      "title": "Fluxo Git",
      "decision": "Toda mudança nasce de uma issue e entra na main só por PR, com squash.",
      "why": "O erro do agente para no PR; a main fica sempre funcionando."
    },
    "0003": {
      "file": "0003-stack-base.md",
      "title": "Stack base",
      "decision": "Python 3.14 + uv + ruff + mypy --strict + pytest.",
      "why": "Versão madura com bugfix ativo e verificador de tipos estável para o prazo."
    },
    "0004": {
      "file": "0004-arquitetura-e-processamento.md",
      "title": "Arquitetura e processamento",
      "decision": "Monólito modular; API + worker; o estado do documento no banco é a fila.",
      "why": "Sem infra extra, sem perder trabalho, e uma só máquina de estados para fila e auditoria."
    },
    "0005": {
      "file": "0005-conciliacao-tres-vias.md",
      "title": "Conciliação em três vias",
      "decision": "Título nasce da duplicata da NF-e conciliada e só fica pronto com o boleto casado.",
      "why": "Controle padrão de contas a pagar: barra boleto sem nota e pagamento sem lastro."
    },
    "0006": {
      "file": "0006-banco-e-migracoes.md",
      "title": "Banco e migrações",
      "decision": "SQLite (WAL) + SQLAlchemy 2 + Alembic.",
      "why": "Atende os requisitos sem Docker e mantém o caminho para Postgres."
    },
    "0007": {
      "file": "0007-geracao-de-documentos.md",
      "title": "Geração de documentos",
      "decision": "NF-e via nfelib (XSD oficial), DANFE do mesmo XML, boleto FEBRABAN próprio, escaneado com Pillow.",
      "why": "Fidelidade ao padrão real dá credibilidade às métricas."
    },
    "0008": {
      "file": "0008-extracao.md",
      "title": "Extração",
      "decision": "XML, boleto e DANFE nativos por código; escaneados via Gemini multimodal no padrão LLMProvider, com modo offline.",
      "why": "Menos peças no prazo; IA só onde não há dado estruturado."
    },
    "0009": {
      "file": "0009-regras-e-confianca.md",
      "title": "Regras e confiança",
      "decision": "Extração só é aceita se o código a confirma (DV e campos codificados); DANFE escaneado exige confirmação humana; tolerância de valor zero.",
      "why": "O documento carrega a prova da leitura correta; confiança de LLM não é calibrada."
    },
    "0010": {
      "file": "0010-interface.md",
      "title": "Interface",
      "decision": "Streamlit como cliente fino da API; nenhuma regra na UI. Substituído pelo 0016.",
      "why": "Mais rápido no prazo; com as regras na API, a UI não afeta a correção."
    },
    "0011": {
      "file": "0011-contrato-da-api.md",
      "title": "Contrato da API",
      "decision": "FastAPI code-first; OpenAPI versionado com diff no CI; RFC 9457; idempotência.",
      "why": "Contrato revisável sem duplicação; padrão que um integrador espera."
    },
    "0012": {
      "file": "0012-testes-eval-e-seguranca-de-ia.md",
      "title": "Testes, eval e segurança de IA",
      "decision": "Técnica de teste por camada; eval offline como portão do CI e ao vivo sob demanda; IA sem poder de decisão.",
      "why": "Regressão barrada sem gastar cota; injection neutralizada pela arquitetura."
    },
    "0013": {
      "file": "0013-ci-supply-chain-logs-e-releases.md",
      "title": "CI, supply chain, logs e releases",
      "decision": "GitHub Actions com todos os gates; Actions por SHA e lockfile; logs JSON com correlation id; tag SemVer por milestone.",
      "why": "Padrão de mercado, barato e visível para quem avalia."
    },
    "0014": {
      "file": "0014-deploy.md",
      "title": "Deploy",
      "decision": "Render free com um container; SQLite recriado no boot; LLM offline.",
      "why": "Única opção gratuita que roda o sistema inteiro com URL pública estável."
    },
    "0015": {
      "file": "0015-extracoes-versionadas.md",
      "title": "Extrações versionadas",
      "decision": "Campos extraídos em tabela extractions append-only, uma versão por correção.",
      "why": "Guarda histórico e origem de cada valor e permite corrigir sem reler o arquivo."
    },
    "0016": {
      "file": "0016-interface-react.md",
      "title": "Interface React",
      "decision": "React servido pela própria API, no lugar do Streamlit.",
      "why": "Máxima fluidez num servidor fraco; as regras já vivem na API."
    }
  }
};
