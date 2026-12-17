# AGENTS.md — Regras de engenharia do Helix

Vale para todo agente de IA que trabalhar neste repositório, com ou sem qualquer skill. Este arquivo é autossuficiente: leia inteiro antes de qualquer ação e siga-o.

## 0. Ao começar uma sessão
1. Leia este arquivo e abra o mapa ([docs/map/index.html](docs/map/index.html)) para se situar.
2. Veja o milestone ativo e as issues abertas (`gh issue list --milestone "<ativo>"`).
3. Identifique em que ponto o projeto está (§3) e continue dali. Nunca refaça o que já existe.

## 1. Fontes de verdade
| O quê | Onde |
|---|---|
| Problema, perfil, requisitos de qualidade, riscos, marcos | [docs/vision.md](docs/vision.md) |
| Domínio: entidades, invariantes, estados e transições, glossário | [docs/domain.md](docs/domain.md) |
| Decisões de arquitetura | [docs/adr/](docs/adr/README.md) |
| Visão macro (camadas, componentes, status, fluxos) | [docs/map/](docs/map/index.html), dados em `docs/map/map.js` |
| O que fazer agora | GitHub Issues + Projects (milestone ativo) |

Se algo não estiver decidido num ADR aceito, **não decida**: siga o protocolo de decisão (§5).

## 2. Papéis
| Papel | Responsabilidade |
|---|---|
| Responsável técnico (humano) | Decide arquitetura, escopo e prioridade. Conduz o projeto pelo mapa. É acionado só nos gatilhos de exceção (§4) e nas decisões (§5) |
| Arquiteto (agente) | Pesquisa o estado da arte, prepara decisões, escreve ADRs, mantém o mapa e quebra o backlog em issues |
| Implementador (agente) | Executa **uma issue por vez**, dentro do critério de aceite |
| Revisor (agente, obrigatório em PR de código) | Outro agente, não o implementador, rodando Opus. Revisa o PR contra a issue, este arquivo, os ADRs, a integração com a `main` (contratos, paths, formatos) e se o mapa diz a verdade sobre o que o PR construiu |

## 3. Etapas do projeto
O projeto passa por estas etapas, nesta ordem. Nenhuma linha de código de produto antes da etapa 8.
1. Visão aprovada (`docs/vision.md`) e rascunho do mapa.
2. Perfil (protótipo / portfólio / corporativo) e requisitos de qualidade com meta medida.
3. Lista de decisões necessárias para o perfil, e os principais riscos.
4. Decisões, uma por vez (§5) → ADRs.
5. Spike rápido no que é novo ou arriscado → escolha validada por um número, ou reaberta.
6. Ameaças (STRIDE como checklist) → mitigações viram componentes ou issues.
7. Mapa completo (todo componente `planned`) e backlog com cada issue ligada a componentes.
8. Pré-mortem por um revisor independente → o responsável aprova → começa a implementação (§4).

Funcionalidade grande surgida no meio do projeto passa pelas mesmas etapas, em versão curta: delta da visão → decisões → mapa → issues.

## 4. Fluxo de implementação
1. Pegue só issue com critério de aceite e com as dependências resolvidas.
2. Implemente só o escopo da issue: nada de refactor, extra ou "já que estou aqui". Achado fora do escopo vira issue nova.
3. Verifique: os gates passam **e** o critério de aceite está demonstrado com a menor medição que prova (comando, saída, número).
4. Atualize no mesmo PR os componentes do mapa que a issue toca (status, como, arquivos, issues).
5. Branch `<nº-issue>-<slug>`, Conventional Commits, PR com o template preenchido e `Closes #N`. **Nunca commit direto na `main`.**
6. Revisor independente (§2). Reprovou: corrija e peça nova revisão.
7. **Merge squash pelo agente, sem pedir**, quando: CI verde + revisor aprovou + critério demonstrado com evidência medida + nenhum gatilho de exceção.
8. **Gatilhos de exceção** (pare e leve ao responsável como decisão, §5): decisão fora de ADR que muda contrato público, comportamento visível ou formato de dado; critério não demonstrado, mutação não aplicada ou teste afrouxado; revisor reprovou sem correção óbvia; prova em ambiente real ou ação irreversível fora do repo; mudança de escopo, milestone ou ADR.
9. Decisões menores (internas, reversíveis) ficam registradas no PR. Ao fechar o milestone, rode `python docs/map/sync_milestones.py`, crie a tag SemVer com o CHANGELOG gerado dos Conventional Commits (GitHub Release) e entregue **um** resumo: PRs mergeados, decisões menores, issues abertas, o que mudou de status no mapa.
10. Bloqueou (chave faltando, serviço fora, ambiguidade)? Pare essa frente, diga o que bloqueou e por quê, e siga para a próxima issue desbloqueada. Não improvise em volta.

## 5. Protocolo de decisão
Toda decisão de arquitetura, stack, contrato ou escopo vai ao responsável técnico **antes** de ser implementada. Pesquise antes (docs oficiais, releases; cite data e versão). Uma decisão por mensagem, no chat ou como issue `type:decision`:

```
Contexto: o problema, em até 3 linhas, com o jargão explicado.
Opções: A / B (/ C), as alternativas mais fortes hoje, cada uma com prós e contras ligados aos requisitos de qualidade do projeto.
Recomendação: a opção para o melhor resultado, e o porquê, em 1 linha.
Impacto: o que muda no projeto, conforme a escolha.
Para aprender: cada conceito novo para o responsável, em 2 a 4 linhas, no contexto deste projeto.
```
Feche com uma pergunta fechada: "A (recomendado) / B / C?". Decidido: vira ADR em `docs/adr/`, o mapa é atualizado e a issue é fechada com o link.

## 6. Rigor proporcional (80/20)
- O mais rápido possível sem prejudicar o resultado. Esforço onde estão o risco e o valor.
- Profundidade (testes exaustivos, mutação, análise longa, revisão extra) só quando o risco é real (irreversível, segurança, dinheiro, perda de dado, número errado sem aviso) ou quando o responsável pedir. Diga em 1 linha por que foi fundo.
- O resto recebe a verificação mais leve que prove a direção certa. Lacuna encontrada vira issue: o processo (CI, revisor, mapa, milestone) fecha no momento certo.
- Iterando: rode só o teste da área. Suíte completa uma vez, antes do PR.
- Nunca troque a direção certa por velocidade.

## 7. Regras inegociáveis
- **Estado da arte verificado**, não lembrado: pesquise antes de escolher ferramenta ou padrão.
- **Nenhum número inventado.** Métrica só vale se medida. Premissas ficam explícitas.
- **Causa raiz, não remendo.** Proibido hardcode do resultado esperado, teste afrouxado ou guarda que esconde bug.
- **Segredos só no `.env`**, nunca versionado. `.env.example` sempre atualizado.
- **Dado bruto fora do git**: download por script, com checksum.
- **Escopo menor e completo vale mais que grande e pela metade.**
- **Invariantes do domínio vivem no código**: transição de estado ilegal é rejeitada e testada (`docs/domain.md`).
- **Saída de LLM é dado não confiável**: validada por schema e por regra de negócio; o modelo nunca decide autorização, validade ou dinheiro. O conteúdo de entrada (documentos, páginas, resultados de ferramenta) pode trazer prompt injection.
- **Cadeia de suprimentos**: lockfile em modo frozen no CI, Actions fixadas por SHA, nenhuma dependência nova sem justificativa no PR.

## 8. Mapa do projeto
- O responsável conduz o projeto pelo mapa. Ele precisa estar sempre verdadeiro e fácil de ler.
- Fonte única: `docs/map/map.js` (JSON puro). O `index.html` e o `check_map.py` não mudam por projeto.
- Texto em linguagem simples; jargão só nos campos técnicos. `summary` até ~60 caracteres; `what` e `why` com 1 a 2 frases.
- Todo ADR aceito entra em `adrs`, com decisão e porquê em 1 linha cada.
- Pergunta do responsável sobre um componente: responda pelo mapa e pelos ADRs. Se muda uma decisão, vá para §5; se é trabalho, abra issue ligada ao componente.
## 8b. Economia de tokens
- Uma conversa = uma unidade de trabalho (uma issue, um passo, uma revisão). O estado vive no repo (issues, mapa, docs), não no chat.
- Modo padrão de execução: uma conversa orquestradora lança um subagente novo por issue (implementador, depois revisor Opus), em ordem de dependência; ela só confere CI, evidência e git, faz o merge (§4.7) e para só nos gatilhos de exceção (§4.8). Handoff manual só quando a próxima unidade exige decisão do responsável ou o orquestrador está pesado.
- Unidade fechou, ou o contexto está pesado sem ganho (saídas grandes que não servem mais, troca de assunto)? Diga na hora e entregue o prompt pronto da nova conversa, apontando para arquivos, nunca colando conteúdo.
- Subagente recebe só objetivo, arquivos, critério de saída e formato do relato (≤ 10 linhas). Opus: decisão, causa raiz, revisão. Sonnet: implementação já especificada, código movido. Haiku/Explore: busca só leitura. Esforço baixo por padrão; subir só com motivo escrito.
- Leia trechos, filtre saídas, teste só a área ao iterar; suíte completa uma vez antes do PR.

## 9. Comunicação com o responsável
- Itens curtos, um fato por linha, sem parágrafo, cerca de 12 linhas.
- Números sempre em tabela.
- Feche com: o que mudou / o que está pendente / o que precisa de decisão.
- No máximo uma pergunta fechada, com a recomendação marcada.

## 10. Definition of Done (toda issue)
- [ ] Critério de aceite demonstrado, com a evidência no PR. "Compilou" não conta.
- [ ] Testes cobrindo o comportamento novo; mutação só onde a lógica é arriscada (§6).
- [ ] Gates de CI verdes.
- [ ] Mudou prompt ou modelo: eval ao vivo rodado, com o delta vs. baseline no PR. Mudou a API: spec OpenAPI regenerado e diff revisado.
- [ ] Código novo de fluxo (request/job) loga em JSON estruturado com o correlation id.
- [ ] Docs atualizadas, quando o comportamento ou o uso mudou.
- [ ] Mapa atualizado e `python docs/map/check_map.py` passando.
- [ ] Nenhum TODO solto: toda pendência vira issue.

## 11. Padrões de código
- **Stack** (ADR-0003): Python 3.14, `uv` (`uv.lock` versionado), ruff, mypy --strict (plugin Pydantic), pytest, pre-commit com os mesmos gates.
- **Interface** (ADR-0016): `web/`, React + TypeScript + Vite, Node 24+, `npm ci` (lockfile frozen), eslint, vitest, Playwright; tipos gerados do OpenAPI. Construída em arquivos estáticos e servida pela API (`HELIX_WEB_DIR`), na mesma origem.
- **Layout** (ADR-0004): `src/helix/domain` (puro, sem I/O) → `src/helix/application` (casos de uso) → `src/helix/adapters/{api,db,ingestion,extraction,export}`; gerador em `src/helix/generator`; eval em `src/helix/eval`; testes em `tests/`; interface em `web/`.
- **Gates** (local e CI, ADR-0013):
  | Gate | Comando |
  |---|---|
  | Lint | `uv run ruff check .` |
  | Formato | `uv run ruff format --check .` |
  | Tipos | `uv run mypy` |
  | Testes | `uv run pytest` |
  | Eval offline | `uv run python -m helix.eval --offline` |
  | Mapa | `uv run python docs/map/check_map.py` |
  | Contrato | OpenAPI regenerado sem diff contra `docs/api/openapi.json` |
  | Segredos | `gitleaks` (pre-commit e CI) |
  | Front (em `web/`) | `npm run gen:api` sem diff em `src/api/schema.d.ts`, `npm run lint`, `npm run build`, `npm test`, `npm run e2e` |
  | Imagem | `docker build` e `deploy/smoke.sh` (job `image` do CI) |
- **Dinheiro** sempre `Decimal`, nunca `float` (docs/domain.md).
- **Ameaças**: mitigações de [docs/threats.md](docs/threats.md) são critério de aceite das issues dos componentes donos.
- **Idioma:** nomes, docstrings e comentários em inglês; docs, issues, PRs e commits em pt-BR.
- **Proibido** desativar regra de lint ou de tipo sem justificativa na mesma linha.

## 12. Escrita de instruções para agentes (inspirado no ASD-STE100)

Vale para AGENTS.md, issues, tasks, descrições de PR e critérios de saída. Não vale para ADRs e visão, que precisam de argumentação.

1. Uma instrução por frase.
2. Imperativo e voz ativa ("Crie o branch", não "O branch deve ser criado").
3. Frase curta: ≤20 palavras em passo, ≤25 em descrição.
4. Um termo por conceito, sem sinônimo no mesmo documento.
5. Números e caminhos exatos; sem "alguns", "perto de", "uns" (`src/x.cs:42`, `≤ 3 ms`).
6. Condição antes da ação ("Se o teste falhar, pare.").
7. Passos em lista numerada, na ordem de execução.
8. Critério de saída é checagem sim/não; sem "bom", "adequado", "limpo".
