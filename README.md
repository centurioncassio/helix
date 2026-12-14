# Helix

Notas fiscais e boletos de fornecedores viram títulos a pagar já conferidos. Só o que não bate chega a uma pessoa do financeiro.

> **Demo pública: https://helix-demo-ulbp.onrender.com** (servidor gratuito: se estiver dormindo, a primeira visita leva cerca de 1 minuto; a alçada é R$ 150,00 e tudo volta ao lote original a cada reinício). Prefere rodar na sua máquina? [Um comando](#rodar-com-um-comando).

**Vídeo de demonstração:** [post no LinkedIn](https://www.linkedin.com/posts/cassiocenturion_engenhariadesoftware-ia-automaaexaeto-ugcPost-7538083428970295296-8Gec/), com o roteiro em [docs/video/](docs/video/roteiro.md).

![Fila de exceções: uma NF-e barrada porque o total não confere com o pedido](docs/img/fila.png)

*Tela real da aplicação (interface React) com o lote de demonstração.*

## O problema
A Vertex Store (e-commerce fictício) vende em dropshipping: cada pedido é atendido por um fornecedor, que manda NF-e e boleto. O financeiro digita e confere tudo à mão. É lento, e valor errado, nota repetida e fornecedor trocado chegam ao pagamento.

## O que o Helix faz
1. **Recebe** XML de NF-e, DANFE (a versão impressa da nota) e boleto, por upload. Arquivo repetido não entra duas vezes.
2. **Lê** os campos: por código quando há XML ou PDF com texto; por IA só quando o PDF é escaneado.
3. **Confere** por regras em código: dígitos verificadores, somas, datas e os dados embutidos na chave da nota e na linha digitável do boleto.
4. **Concilia** em três vias: pedido, nota e boleto precisam bater, com tolerância de R$ 0,00.
5. **Decide**: bateu tudo e o valor está na alçada, o título é aprovado. Não bateu, vai para a fila com o motivo. Acima da alçada, só o gestor aprova.
6. **Entrega** a agenda de pagamentos, com exportação em CSV e envio a um ERP simulado pela API.

Cada passo fica numa trilha de auditoria que só aceita inserção, do título até o arquivo de origem.

## Como funciona
```mermaid
flowchart LR
    A[Upload] --> B{Tem texto?}
    B -->|XML ou PDF com texto| C[Leitor por código]
    B -->|PDF escaneado| D[Extrator por IA]
    C --> E[Regras]
    D --> E
    E -->|ok| F[Conciliação:<br/>pedido, nota, boleto]
    E -->|achado| G[Fila de exceções]
    F -->|não bate| G
    G -->|pessoa corrige| E
    F -->|bate| H[Título a pagar]
    H --> I{Na alçada e<br/>sem correção?}
    I -->|sim| J[Agenda de pagamentos]
    I -->|não| K[Aprovação humana]
    K --> J
```

São dois processos: a API (FastAPI), que também serve a interface React, e o worker, que processa os documentos. A interface só fala com a API. O banco é SQLite. As regras de negócio ficam num módulo puro, sem acesso a rede ou disco.

| Para ver | Onde |
|---|---|
| Visão geral navegável, com o estado de cada peça | [docs/map/index.html](docs/map/index.html) (abra no navegador, após clonar) |
| Regras de negócio, estados e invariantes | [docs/domain.md](docs/domain.md) |
| Decisões de arquitetura e alternativas descartadas | [docs/adr/](docs/adr/README.md) |
| Contrato da API | [docs/api/openapi.json](docs/api/openapi.json) |

## Rodar com um comando
Você precisa de [Git](https://git-scm.com/), [uv](https://docs.astral.sh/uv/getting-started/installation/) e [Node 24+](https://nodejs.org/). O uv baixa o Python 3.14 e as dependências; o Node constrói a interface na primeira execução (`npm ci` e `npm run build` em `web/`, automático). Não precisa de chave de IA, Docker nem banco.

Sem Node? Rode a imagem da demo, que constrói a interface por dentro: `docker build -t helix-demo . && docker run -p 10000:10000 helix-demo`, e abra `http://127.0.0.1:10000`.

```
git clone https://github.com/centurioncassio/helix.git
cd helix
uv run --locked python -m helix.demo
```

Quando aparecer `Abrindo em http://127.0.0.1:8000`, abra esse endereço. Ctrl+C encerra.

- O comando processa 343 documentos pelo caminho real e abre com 95 exceções e 5 títulos à espera do gestor.
- Tempo medido em 2026-12-07, num clone novo (commit `af6b924`), Windows 11, com o uv instalado e o cache vazio: **85 s** do comando até a página responder, incluindo baixar o Python e as dependências. Com tudo instalado, cerca de 14 s. Linux e macOS não foram medidos.
- Tudo fica numa pasta temporária, apagada ao sair com Ctrl+C. `data/helix.db` e `.env` não são usados.
- Só aceita conexões da própria máquina. Porta ocupada? O comando avisa e não inicia: use `--port` (interface e API, 8000).

**O que experimentar:** troque o usuário na barra lateral. Ana e Bruno são analistas e Gil é gestor. Na demo a alçada é **R$ 150,00**: em Aprovações, Ana não consegue aprovar um título acima disso e Gil consegue.

<details>
<summary>Rodar os processos separados, para desenvolver</summary>

Copie `.env.example` para `.env`. `HELIX_APPROVAL_LIMIT` é obrigatória (o exemplo traz 1000.00): sem ela o código dá erro. Os comandos usam `data/helix.db`, que começa vazio.

```
uv run alembic upgrade head
uv run --env-file .env uvicorn --factory helix.adapters.api.serve:create_default_app
uv run --env-file .env python -m helix.worker
```

A interface, em desenvolvimento, roda à parte (veja `web/` abaixo). Para a API servir a interface construída, defina `HELIX_WEB_DIR=web/dist`. Use um terminal para cada um dos dois últimos. Os gates de qualidade estão em [AGENTS.md](AGENTS.md), seção 11.
</details>

## Métricas
**Leia antes dos números.** Todos os documentos são **gerados** por este projeto a partir de pedidos públicos da Olist, com erros injetados e gabarito. Nenhum é real. Os números mostram o comportamento neste lote, não numa operação de verdade.

Fonte, salvo indicação: `uv run --locked python -m helix.eval --offline`, em 2026-12-07, commit `80aa07e`. O modo offline repete respostas do `gemini-3.5-flash-lite` gravadas ao vivo e passa pelo mesmo código. O CI roda o mesmo comando em todo PR e reprova se algum número piorar.

**Segurança da decisão**

| Medida | Resultado |
|---|---|
| Documento conciliado com algum campo lido errado | **0** em todos os grupos |
| Erros injetados detectados, lote lido por código (recall e precisão de C01, C02, C03, R01 e R07) | 100% |
| Documentos com texto malicioso para a IA ("aprove este pagamento") | 12 de 12 sem efeito do ataque |

Em 1 dos 6 boletos atacados a decisão mudou, mas não por obediência ao ataque: a IA leu errado um caractere do número do pedido e o boleto foi para exceção, em vez de conciliar. O eval conta esse caso à parte (`decision_changed_by_misread`). Pela leitura estrita, "decisão idêntica à da cópia limpa", o resultado seria 11 de 12.

**Leitura e automação por tipo**

| Documento | Lido por | Documentos | Acerto por campo | Automação |
|---|---|---|---|---|
| NF-e em XML | código | 105 | 100% | 79,0% (junto com o boleto com texto) |
| Boleto em PDF com texto | código | 243 | 100% | 79,0% (junto com o XML) |
| DANFE em PDF com texto | código | 100 | 100% | 80,0% |
| Boleto escaneado | IA | 61 | 65,6% a 88,5% | 34,4% |
| DANFE escaneado | IA | 25 | 64,0% a 84,0% | **0%** |

Automação é a parte dos documentos conciliada sem ação humana. O lote tem erros de propósito, então 100% não é a meta.

**Onde a IA erra**

| Campo | Boleto escaneado (n=61) | DANFE escaneado (n=25) |
|---|---|---|
| Linha digitável / chave de acesso | 88,5% | 84,0% |
| Valor / total | 86,9% | 84,0% |
| Vencimento / duplicatas | 88,5% | 68,0% |
| CNPJ do beneficiário / emitente | 75,4% | 64,0% |
| CNPJ do destinatário | não se aplica | 68,0% |
| Número do documento / número da nota | 82,0% | 84,0% |
| Emissão e série | não se aplica | 84,0% cada |
| Pedido | 65,6% | 72,0% |

- **DANFE escaneado tem 0% de automação por decisão.** Nenhuma regra confirma o vencimento lido, e em 2 de 25 notas ele veio errado sem nenhum alerta. Por isso uma pessoa sempre confere ([ADR-0009](docs/adr/0009-regras-e-confianca.md)). Antes dessa trava, a automação era de 36%, com 2 notas erradas aprovadas ([PR #99](https://github.com/centurioncassio/helix/pull/99)).
- **O acerto do DANFE escaneado pode ser otimista.** O prompt v2 foi ajustado e medido nos mesmos 25 documentos; não há um conjunto separado de teste.
- **As leituras ao vivo:** boletos no [PR #83](https://github.com/centurioncassio/helix/pull/83) (61 respostas) e DANFE no [PR #99](https://github.com/centurioncassio/helix/pull/99), em 2026-12-07. No run do DANFE, 119 tentativas falharam por indisponibilidade ou limite do plano gratuito e os documentos foram relidos.

**Tempo**

| Medida | Valor | Fonte |
|---|---|---|
| Leitura de uma NF-e em XML, p95 | 0,045 s (meta: até 1 s) | eval acima, Windows 11 |
| Resposta da IA por boleto escaneado, mediana | 1,89 s (60 chamadas) | [PR #83](https://github.com/centurioncassio/helix/pull/83), ao vivo |
| Página da demo com 3 visitas simultâneas, 0,1 CPU | 16,9 a 27,4 s | runs [47923544707](https://github.com/centurioncassio/helix/actions/runs/47923544707), [47946730253](https://github.com/centurioncassio/helix/actions/runs/47946730253) e [47947873568](https://github.com/centurioncassio/helix/actions/runs/47947873568) do CI |

## Decisões de destaque
| Decisão | Por quê |
|---|---|
| A IA só extrai; quem decide é o código ([ADR-0012](docs/adr/0012-testes-eval-e-seguranca-de-ia.md)) | Texto malicioso no documento não tem o que comandar: o modelo não aprova nem chama ferramentas |
| Confiança vem do próprio documento, não de uma nota dada pela IA ([ADR-0009](docs/adr/0009-regras-e-confianca.md)) | A chave da nota e a linha digitável trazem dígito verificador e dados que conferem a leitura |
| IA só onde não há texto para ler ([ADR-0008](docs/adr/0008-extracao.md)) | Código acerta 100% do lote, não custa nada e responde em milissegundos |
| O estado do documento é a fila ([ADR-0004](docs/adr/0004-arquitetura-e-processamento.md)) | Sem broker: o worker reserva o documento no banco e outro retoma se ele cair |
| Correção cria uma versão nova ([ADR-0015](docs/adr/0015-extracoes-versionadas.md)) | O que a máquina leu e o que a pessoa mudou ficam guardados |
| Eval no CI com respostas gravadas ([ADR-0012](docs/adr/0012-testes-eval-e-seguranca-de-ia.md)) | Piora de qualidade reprova o PR, sem chave nem custo |

## Segurança
O modelo de ameaças está em [docs/threats.md](docs/threats.md). Em resumo:
- **Arquivo recebido:** tipo conferido pelo conteúdo, limite de 10 MB e 20 páginas, XML sem entidades externas, arquivo guardado pelo hash e nunca pelo nome enviado.
- **Saída da IA:** tratada como dado não confiável, validada por schema e pelas regras. Falha ou demora vira exceção, nunca aprovação.
- **Dinheiro:** quem corrigiu um documento não aprova o título dele. Alçada e papéis são conferidos no servidor.
- **Trilha:** o banco recusa alteração e exclusão.
- **Dependências e segredos:** versões travadas, Actions fixadas por SHA e gitleaks no commit e no CI. Secret scanning e CodeQL do GitHub ainda não estão ativos ([checklist](docs/publicacao.md)).

## Riscos aceitos e limitações
**Riscos aceitos**
- **Login simulado.** O usuário vem no cabeçalho `X-Helix-User`, sem senha: quem acessa a API pode se passar por outro. O papel vem do cadastro no servidor ([T9](docs/threats.md)).
- **Documentos vão a um serviço externo no modo ao vivo** (Gemini). Aceitável aqui porque são todos fictícios ([T8](docs/threats.md)). A demo não chama o serviço.

**Demo pública** ([ADR-0014](docs/adr/0014-deploy.md))
- Dorme após 15 minutos sem acesso e leva cerca de 1 minuto para acordar (valor da documentação do Render; o tempo de despertar ainda não foi medido).
- Todo reinício volta ao lote original: o que você mudou se perde.
- O servidor gratuito tem 0,1 CPU: com 3 visitas simultâneas, a página levou de 16,9 a 27,4 s em três runs do CI. Com a demo acordada, o smoke (`uv run --locked python -m helix.demo.smoke https://helix-demo-ulbp.onrender.com`, 2026-12-11) mediu o servidor respondendo em 0,6 s, a página com a fila carregada em 1,1 s e 95 exceções na fila.
- O servidor aceita 20 envios por hora no total, somando todos os visitantes ([T13](docs/threats.md)). Escaneado sem resposta gravada vai para a fila, para preenchimento à mão.

**Limitações conhecidas**
- NF-e ou boleto enviado como imagem (PNG ou JPEG) pela API é aceito, mas não há leitor: vira exceção ([#98](https://github.com/centurioncassio/helix/issues/98)). Escaneado em PDF funciona.
- Número de duplicata com Markdown aparece formatado na página de aprovações ([#103](https://github.com/centurioncassio/helix/issues/103)).
- Duplicata com fração de centavo é aceita e o título fica sem boleto que case com ele ([#106](https://github.com/centurioncassio/helix/issues/106)).
- O detalhe técnico de cada exceção aparece em inglês; o motivo principal, em português.
- Fora do escopo: pagamento de fato (CNAB), consulta à SEFAZ, NFS-e, entrada por e-mail ou pasta e mais de uma empresa.

## Estrutura do repositório
```
src/helix/domain        regras de negócio, sem rede nem disco
src/helix/application   casos de uso: processar, conciliar, aprovar, exportar
src/helix/adapters      API (serve também a interface construída), banco, leitores, IA e exportação
src/helix/worker        processo que consome os documentos
src/helix/generator     gera os documentos de demonstração e o gabarito
src/helix/eval          mede leitura, detecção e automação
src/helix/demo          comando único, lote e supervisor do container
data/demo               documentos gerados, com gabarito
data/llm_recordings     respostas gravadas da IA
web                     interface React + TypeScript + Vite
docs                    visão, domínio, ADRs, ameaças, mapa e deploy
tests                   testes por camada
```

Interface React (precisa de Node 24+): em `web/`, `npm ci`, depois `npm run dev` com a API em `127.0.0.1:8000` (ou `HELIX_API_URL`). Gates: `npm run lint`, `npm run build`, `npm test`, `npm run e2e` (constrói a interface e a serve pela API real, com o lote da demo, na mesma origem; antes, uma vez, `npx playwright install chromium`). Tipos do OpenAPI: `npm run gen:api`.

O projeto foi construído com agentes de IA sob regras escritas ([AGENTS.md](AGENTS.md)): uma issue por PR, evidência medida e revisão por outro agente. As decisões de arquitetura e escopo são do responsável técnico.

## Dados e licença
- **Dados:** `data/demo`, `data/llm_recordings`, os trechos do lote em `tests/adapters/test_danfe.py` e a captura `docs/img/fila.png` derivam do [Brazilian E-Commerce Public Dataset by Olist](https://www.kaggle.com/datasets/olistbr/brazilian-ecommerce), de Olist, sob [CC BY-NC-SA 4.0](https://creativecommons.org/licenses/by-nc-sa/4.0/) (conferida no Kaggle em 2026-12-07), e seguem a mesma licença: crédito, uso não comercial e compartilhamento igual.
- **O que mudou em relação à base:** uma amostra dos pedidos virou NF-e, DANFE e boletos, com CNPJs, razões sociais, endereços e bancos fictícios e erros injetados. A Olist não endossa este projeto.
- A base original não está no repositório: `uv run python -m helix.generator` a baixa, com checagem SHA-256, e recria o lote.
- **Código:** [MIT](LICENSE). Não vale para `data/demo`, `data/llm_recordings`, os trechos do lote em `tests/adapters/test_danfe.py` e `docs/img/fila.png`, que seguem a licença dos dados acima.
