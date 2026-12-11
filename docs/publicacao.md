# Checklist de publicação

Passos do responsável, em ordem. Os itens **BLOQUEIO** precisam de decisão antes de tornar o repositório público. Os agentes executaram só a varredura do passo 1, o deploy (#24, #115) e o smoke; o resto é do responsável.

## 1. Histórico do git
Varredura de 2026-12-07, na `main` em `80aa07e`, com todas as branches e os heads dos PRs do GitHub:

| Busca | Resultado |
|---|---|
| gitleaks (binário do pre-commit, v8.30.1), `gitleaks git --log-opts="--all"` | 152 commits, nenhum vazamento |
| gitleaks nos arquivos atuais, `gitleaks dir` | nenhum vazamento |
| `.env` versionado, chave do Google, CPF, caminho de usuário, e-mail pessoal no conteúdo | 0 |
| **E-mail pessoal do responsável nos campos autor e committer** | **19 de 71 commits da `main`; 109 de 164 no total** |

Não coberto: conteúdo de PDFs e commits que não estão em nenhuma branch nem PR.

- [ ] Repita a varredura no dia da publicação: `gitleaks git --redact --log-opts="--all" .`

### BLOQUEIO 1: e-mail pessoal nos commits
Com o repositório público, qualquer pessoa lê esse e-mail.

| Opção | O que faz | O que não resolve |
|---|---|---|
| A. Aceitar | Nada muda | O e-mail fica público em todos esses commits e nos próximos |
| **B. Usar o noreply do GitHub daqui em diante (recomendada se o e-mail já é público)** | Commits novos saem sem o e-mail pessoal | Os 19 commits da `main` e os heads de PR continuam com ele |
| C. Reescrever o histórico antes de publicar (recomendada se o e-mail não é público) | Troca o e-mail em todos os commits das branches | Exige force push e muda os SHAs citados em docs e PRs. Os heads de PR (`refs/pull`) são somente leitura e podem manter os commits antigos, assim como as páginas em cache |

Na opção C, o GitHub diz que o suporte só remove dado sensível quando o risco não se resolve de outra forma ([documentação](https://docs.github.com/en/authentication/keeping-your-account-and-data-secure/removing-sensitive-data-from-a-repository), lida em 2026-12-07). Publicar num repositório novo, só com o histórico limpo, evita os heads de PR, mas perde issues e PRs, que são parte da vitrine.

Passos da opção B (e também da C, para os commits novos):
1. No GitHub, **Settings → Emails**: marque "Keep my email addresses private" e copie o endereço `...@users.noreply.github.com` mostrado ali.
2. No repositório: `git config user.email "<endereço noreply copiado>"`.
3. Confira no próximo commit: `git log -1 --format="%ae %ce"`.

As contagens da tabela são de 2026-12-07 e crescem a cada commit de branch; refaça-as no dia da publicação.

- [x] Decisão do responsável (2026-12-07): **B**. O `user.email` do repositório local já usa o noreply; os 19 commits antigos da `main` ficam como estão.
- [ ] Em outra máquina ou clone, repita o passo 2

### BLOQUEIO 2: licença do código
Sem um arquivo `LICENSE`, quem vê o código não tem permissão para usar, copiar ou modificar.

| Opção | Efeito |
|---|---|
| **MIT (recomendada)** | Curta e conhecida; permite uso com crédito |
| Apache-2.0 | Como a MIT, com cláusula de patentes |
| Sem licença | O código pode ser lido, mas não reutilizado |

A licença escolhida vale só para o código. `data/demo` e `data/llm_recordings` continuam em CC BY-NC-SA 4.0, e o `LICENSE` ou o README deve dizer isso.

- [x] Decisão do responsável (2026-12-07): **MIT**. Arquivo [LICENSE](../LICENSE) e README atualizados.

### Dados da Olist
Licença conferida em 2026-12-07 na API pública do Kaggle: **CC BY-NC-SA 4.0**, autora Olist. O lote é material adaptado. O [texto da licença](https://creativecommons.org/licenses/by-nc-sa/4.0/legalcode.en) permite redistribuir, com estas condições:

| Exigência | Situação |
|---|---|
| Crédito ao autor, link da base e da licença | No README |
| Dizer que houve modificação | No README |
| Mesma licença no material adaptado | No README |
| Uso não comercial | Atendido como portfólio. Vender ou usar o lote em serviço pago não é permitido |
| Base original fora do git | Baixada por script, `data/raw/` ignorado |

## 2. Deploy
- [x] Demo no ar em https://helix-demo-ulbp.onrender.com, com a interface React (#115). Smoke em 2026-12-11: `{"up_seconds": 0.6, "first_page_seconds": 1.1, "queue_documents": 95}`.
- [x] URL no README.
- [ ] Opcional: medir o tempo de despertar (20 min sem visita e sem merge na `main`, depois o smoke) e pôr no README.

## 3. Tornar público
Os bloqueios 1 e 2 foram decididos em 2026-12-07.

- [ ] Releia issues, PRs e logs do Actions: ao publicar, o histórico e os logs do Actions ficam visíveis a todos, qualquer pessoa pode fazer fork e as push rulesets são desativadas ([documentação](https://docs.github.com/en/repositories/managing-your-repositorys-settings-and-features/managing-repository-settings/setting-repository-visibility), lida em 2026-12-07).
- [ ] **Settings → General → Danger Zone → Change visibility → Public**.
- [ ] Abra o repositório numa janela anônima e rode o comando único do README a partir de um clone novo.

## 4. Secret scanning e CodeQL
O que exige repositório público, pela documentação do GitHub lida em 2026-12-07:

| Recurso | Repositório público | Repositório privado de conta pessoal |
|---|---|---|
| [Secret scanning](https://docs.github.com/en/code-security/secret-scanning/introduction/about-secret-scanning) | Grátis e automático | Só no GitHub Enterprise |
| [CodeQL, configuração padrão](https://docs.github.com/en/code-security/code-scanning/enabling-code-scanning/configuring-default-setup-for-code-scanning) | Disponível, com Actions ativo | Exige GitHub Code Security |

- [ ] **Settings → Advanced Security**: confira o secret scanning. Ative a push protection, se aparecer desligada (a página consultada não trata dela).
- [ ] Na mesma tela, **CodeQL analysis → Set up → Default → Enable CodeQL**.
- [ ] Espere a primeira análise e trate os alertas.
- [ ] Capture as duas telas e anexe na #25: é critério de aceite.

## 5. Vídeo (2 a 3 minutos)
Grave com `uv run --locked python -m helix.demo`: não depende da internet nem do servidor gratuito. Reinicie o comando antes de cada tomada para voltar ao lote original.

| Tempo | Tela | Fala |
|---|---|---|
| 0:00–0:20 | README, topo | "O financeiro confere nota e boleto de fornecedor à mão, e erro vira pagamento errado. O Helix confere sozinho e só chama uma pessoa quando algo não bate." |
| 0:20–0:40 | Terminal com o comando e o resumo do lote | "Um comando. São 343 documentos gerados por mim, com erros de propósito: 248 conciliados e 95 para uma pessoa olhar." |
| 0:40–1:05 | Fila de exceções, `nfe_0000.xml` | "Esta nota veio com total de 262,11 e o pedido esperava 233,42. O motivo aparece na tela, e o analista corrige ou rejeita." |
| 1:05–1:35 | Fila, um `danfe_escaneado_…` com os campos lidos | "Nota escaneada é lida por IA, e a IA erra. Por isso ela nunca vira pagamento sozinha: uma pessoa confere as duplicatas. A automação aqui é 0%, por decisão." |
| 1:35–2:00 | Aprovações com Ana, tentando aprovar; depois com Gil | "Acima da alçada, R$ 150 na demo, a analista é recusada e o gestor aprova. E quem corrigiu não aprova." |
| 2:00–2:15 | Agenda de pagamentos | "O que foi aprovado está na agenda, com trilha até o arquivo de origem." |
| 2:15–2:40 | Métricas do README | "Zero documento conciliado com campo errado, medido contra gabarito. São documentos gerados, e as limitações estão escritas no README." |
| 2:40–2:50 | Mapa do projeto | "As decisões e o estado de cada peça estão no repositório." |

- [ ] Esconda favoritos, notificações e outras abas antes de gravar.
- [ ] Publique o vídeo e ponha o link no topo do README.

## 6. Release v1.0.0
- [ ] Feche a #24 e a #25 com a evidência e rode `python docs/map/sync_milestones.py`.
- [ ] Crie a tag `v1.0.0` na `main` com CI verde e a GitHub Release com o CHANGELOG gerado dos commits ([ADR-0013](adr/0013-ci-supply-chain-logs-e-releases.md)).
