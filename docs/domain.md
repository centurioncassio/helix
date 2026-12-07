# Domínio — Helix

Fonte de verdade das regras de negócio. Toda invariante aqui vive no código do módulo de domínio (puro, sem I/O) e tem teste. Mudou uma regra? Muda aqui primeiro, no mesmo PR.

## Glossário
| Termo | Significado |
|---|---|
| Fornecedor | Seller da base Olist que atende o pedido em dropshipping e fatura a Vertex. Identificado por CNPJ fictício |
| Pedido | Pedido Olist (`orders` + `order_items`) atendido por um fornecedor; valor esperado = soma de preço + frete dos itens daquele fornecedor |
| Documento | Arquivo recebido: **NF-e** (XML, DANFE em PDF ou escaneada) ou **boleto** (PDF ou escaneado) |
| Duplicata | Parcela a pagar declarada na NF-e (grupo `cobr/dup`: número, vencimento, valor) |
| Achado | Resultado de uma regra de validação ou conciliação que falhou, com código e motivo em linguagem de negócio |
| Exceção | Documento que precisa de decisão humana, com os achados que a causaram |
| Título a pagar | Obrigação nascida de uma duplicata, paga por um boleto |
| Alçada (L) | Valor limite configurável: acima dele, só o gestor aprova |
| Conciliação em três vias | Pedido ↔ NF-e ↔ boleto batem; condição para pagar |

## Entidades
| Entidade | Campos essenciais | Observação |
|---|---|---|
| Documento | id, tipo (NF-e/boleto), formato (XML/PDF/imagem), hash SHA-256 do conteúdo, estado, tentativas | Hash único: o mesmo arquivo nunca vira dois documentos |
| Extração | documento, campos extraídos, origem (parser/LLM), versão do prompt/modelo | Saída de LLM só entra após validação de schema |
| NF-e (dados) | CNPJ emitente, CNPJ destinatário, número, série, chave de acesso, emissão, itens, total, duplicatas, nº do pedido | Emissão com data e hora no XML; só data no DANFE, que não imprime a hora |
| Boleto (dados) | linha digitável, CNPJ beneficiário, valor, vencimento, nº do documento/pedido | |
| Achado | documento, código da regra, severidade, motivo | Toda exceção tem ≥ 1 achado |
| Título | id, fornecedor, pedido, NF-e, duplicata, boleto (quando casado), valor, vencimento, estado | Um título por duplicata, identificado pela nota e pelo número da duplicata |
| Ação | entidade, tipo (corrigir/rejeitar/aprovar/recusar), usuário, papel, motivo, antes/depois, quando | Imutável (só inserção) |
| Usuário | id, nome, papel (analista/gestor) | Login simulado |

Dinheiro sempre em `Decimal` (ou centavos inteiros); nunca `float`.

## Invariantes
| # | Regra |
|---|---|
| I1 | Hash de conteúdo é único: arquivo repetido é registrado como reenvio do original e não cria documento nem título |
| I2 | Decisão de validade é só do código determinístico; a saída da IA é dado a validar, nunca decisão |
| I3 | Um título nasce somente de uma duplicata de NF-e conciliada com o pedido (fornecedor + pedido + valor dentro da tolerância) |
| I4 | Soma das duplicatas da NF-e = total da NF-e |
| I5 | Título só fica **pronto** com boleto casado: mesmo fornecedor (CNPJ beneficiário), valor e vencimento da duplicata dentro da tolerância |
| I6 | Um boleto casa com no máximo um título, e um título com no máximo um boleto |
| I7 | Título pronto, sem exceção e com valor ≤ L → aprovado pelo sistema; valor > L → exige aprovação do gestor |
| I8 | Analista aprova só valor ≤ L; gestor aprova qualquer valor |
| I9 | Segregação: quem corrigiu um documento não aprova o título que depende dele |
| I10 | Rejeitar ou recusar exige motivo |
| I11 | Toda transição de estado gera uma Ação (sistema ou usuário) na trilha; a trilha nunca é alterada |
| I12 | Falha de extração, de processamento ou de gravação, esgotadas as tentativas → exceção; nada vira aprovado por falha ou timeout |

Regras (R01–R08, C01–C03), tolerância de valor zero e confiança por autoconsistência: [ADR-0009](adr/0009-regras-e-confianca.md).

## Máquina de estados — Documento
```mermaid
stateDiagram-v2
    [*] --> RECEBIDO
    RECEBIDO --> EXTRAIDO: extração ok
    RECEBIDO --> RECEBIDO: falha transitória (retry com backoff)
    RECEBIDO --> EXCECAO: tentativas esgotadas
    EXTRAIDO --> EXTRAIDO: falha transitória (retry)
    EXTRAIDO --> VALIDADO: regras ok
    EXTRAIDO --> EXCECAO: achado de validação
    VALIDADO --> CONCILIADO: casou com pedido (NF-e) ou título (boleto)
    VALIDADO --> EXCECAO: achado de conciliação
    EXCECAO --> EXTRAIDO: analista corrige campos (revalida)
    EXCECAO --> REJEITADO: analista rejeita com motivo
    CONCILIADO --> [*]
    REJEITADO --> [*]
```
- Boleto validado que não casa com nenhum título vai imediatamente a EXCECAO (C02); não há prazo nem casamento por CNPJ+parcela+valor (decisão #86).
- EXCECAO --> EXTRAIDO também pelo sistema (ator: worker, ao criar títulos novos), só para boleto cuja única exceção é o C02 "sem título" e que passa a ter título candidato (beneficiário, pedido, parcela); depois o fluxo normal revalida e concilia. Qualquer outro documento em EXCECAO (outro motivo, ou NF-e) só sai por correção do analista ou rejeição.
- NF-e lida por IA (DANFE escaneado) vai sempre a EXCECAO (`CONFIRMATION_REQUIRED`), mesmo com as regras ok: só sai com a correção que declara as duplicatas, alteradas ou não, e depois revalida e concilia (ADR-0009).
- Leitura recusada (schema da IA, campo obrigatório ausente, dígito inválido) deixa o documento em EXCECAO sem extração. A saída é a mesma correção, com **todos** os campos obrigatórios: incompleta é recusada e nada é gravado. A extração nasce com origem humana; DANFE preenchido assim, com as duplicatas, já está confirmado (#97).
- Campo corrigido ou preenchido por humano passa pelas mesmas regras do campo lido: NF-e R01–R03, R06–R08; boleto R01, R04, R05 e R08; depois a conciliação.
- Número de duplicata é único na nota, comparado como está gravado (`1` ≠ `001`). Repetido na leitura: EXCECAO com R08 e nenhum título. Repetido na correção, ou com valor negativo: recusado e nada é gravado (ADR-0009).
- Duplicata sem número (ausente, vazio ou só espaços) segue o mesmo caminho: EXCECAO e nenhum título na leitura, recusada na correção. O achado é R08; no DANFE nativo com várias duplicatas e uma sem número é R06, porque a linha sem número não é lida e a soma não fecha (ADR-0009). O sistema nunca inventa o número (#105).
- Erro ao gravar o passo do worker conta como tentativa, como a falha do próprio passo: tudo do passo é desfeito e, esgotadas as tentativas, EXCECAO (I12, #105). Perda do lease não conta: o documento já é de outro worker.
- Reivindicação pelo worker usa campos de lease (quem e até quando), não um estado extra.

## Máquina de estados — Título
```mermaid
stateDiagram-v2
    [*] --> AGUARDANDO_BOLETO: duplicata de NF-e conciliada
    AGUARDANDO_BOLETO --> PRONTO: boleto casado (três vias)
    PRONTO --> APROVADO: sistema, valor ≤ L e sem exceção
    PRONTO --> AGUARDANDO_APROVACAO: valor > L ou houve correção
    AGUARDANDO_APROVACAO --> APROVADO: aprovador com alçada e sem conflito (I8, I9)
    AGUARDANDO_APROVACAO --> RECUSADO: recusa com motivo
    APROVADO --> EXPORTADO: enviado ao ERP / CSV
    RECUSADO --> [*]
    EXPORTADO --> [*]
```
- APROVADO = agendado na agenda de pagamentos pelo vencimento.
- Transição fora destes diagramas é rejeitada pelo domínio e tem teste.
