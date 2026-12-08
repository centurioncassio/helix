# Guia visual — Nova interface do Helix (família Vertex Store)

Referência para a implementação em React + TypeScript + Vite ([ADR-0016](../adr/0016-interface-react.md), issue #112 → #114).
Mesma família arquitetônica do **Lumen** (tipografia, piso 13 px, superfícies translúcidas, tema escuro/claro), mas com **assinatura própria financeira** (Esmeralda/Teal, matriz de pontos e indicador lateral nos KPIs) para distinguir claramente os produtos irmãos da Vertex Store:
- **Lumen** (BI / Dados): Ciano elétrico + Índigo, grade 44×44 px.
- **Helix** (Contas a Pagar / Financeiro): **Esmeralda/Teal** + Azul-petróleo, matriz de pontos 24×24 px.

Protótipo navegável: [index.html](index.html) (abra diretamente no navegador, sem servidor).

## 1. Cores e tokens CSS

Tema **escuro** é o padrão; o usuário alterna para **claro** pela barra lateral ou pela tecla `T`.

| Token | Escuro (`[data-theme="dark"]`) | Claro (`[data-theme="light"]`) | Uso |
|---|---|---|---|
| `--bg` | `#04090d` | `#edf4f3` | Fundo base (glows suaves + matriz de pontos 24×24 px) |
| `--surface` | `rgba(11, 22, 30, 0.86)` | `rgba(255, 255, 255, 0.92)` | Cartões, painéis, barras de filtro |
| `--surface-elevated` | `rgba(17, 32, 44, 0.94)` | `rgba(255, 255, 255, 0.99)` | Inputs, hover de tabela, visualizador |
| `--sidebar` | `rgba(7, 14, 20, 0.97)` | `rgba(246, 250, 250, 0.97)` | Barra lateral fixa (`252px`) |
| `--border` | `rgba(148, 163, 184, 0.16)` | `rgba(15, 23, 42, 0.12)` | Divisórias e bordas padrão |
| `--border-strong` | `rgba(45, 212, 191, 0.42)` | `rgba(15, 118, 110, 0.42)` | Item selecionado, hover de card, badge |
| `--text` | `#f1f5f9` | `#0f172a` | Texto principal e valores |
| `--text-secondary` | `#cbd5e1` | `#334155` | Rótulos, subtítulos e cabeçalhos de tabela |
| `--muted` | `#9fb4c7` | `#475569` | Metadados, dicas de campo e legendas |
| `--accent` | `#2dd4bf` | `#0f766e` | Destaque primário (Esmeralda/Teal), códigos |
| `--accent-2` | `#38bdf8` | `#0369a1` | Destaque secundário e gradiente da marca |
| `--btn-primary-bg` / `text` | `#2dd4bf` / `#041014` | `#0f766e` / `#ffffff` | Ação principal (salvar, aprovar, enviar) |
| `--good` / `--good-bg` | `#4ade80` / `rgba(34, 197, 94, 0.14)` | `#166534` / `rgba(21, 128, 61, 0.12)` | Aprovado, conciliado automático |
| `--warn` / `--warn-bg` | `#fbbf24` / `rgba(245, 158, 11, 0.14)` | `#9a3412` / `rgba(180, 83, 9, 0.12)` | Exceção, aguardando aprovação, campo a revisar |
| `--bad` / `--bad-bg` | `#fda4af` / `rgba(244, 63, 94, 0.16)` | `#9f1239` / `rgba(190, 18, 60, 0.12)` | Rejeitado, recusado, erro de validação |

## 2. Contraste medido (WCAG 2.2 AA)

Critério WCAG 2.2 AA para texto normal: **≥ 4,50:1**. Medido por script diretamente sobre os tokens de `docs/prototype/index.html` (cores com transparência compositadas sobre `--bg` / `--surface` / `--sidebar`):

| Par texto / fundo | Escuro | Claro | AA (≥ 4,50:1) |
|---|---:|---:|---|
| `--text` / `--bg` | 18,26:1 | 16,01:1 | PASS |
| `--text` / `--surface` | 16,97:1 | 17,70:1 | PASS |
| `--text` / `--surface-elevated` | 15,32:1 | 17,85:1 | PASS |
| `--text` / `--accent-soft` (nav ativo) | 13,53:1 | 14,59:1 | PASS |
| `--text-secondary` / `--surface` | 12,52:1 | 10,27:1 | PASS |
| `--text-secondary` / `--surface-elevated` | 11,30:1 | 10,35:1 | PASS |
| `--muted` / `--surface` | 8,70:1 | 7,51:1 | PASS |
| `--muted` / `--surface-elevated` | 7,85:1 | 7,58:1 | PASS |
| `--muted` / `--sidebar` | 9,08:1 | 7,21:1 | PASS |
| `--accent` / `--surface` | 9,99:1 | 5,43:1 | PASS |
| `--accent` / `--surface-elevated` | 9,01:1 | 5,47:1 | PASS |
| `--accent-2` / `--surface` | 8,68:1 | 5,88:1 | PASS |
| `--good` / `--good-bg` (pill) | 8,49:1 | 6,02:1 | PASS |
| `--good` / `--surface` (KPI) | 10,67:1 | 7,07:1 | PASS |
| `--warn` / `--warn-bg` (pill) | 8,94:1 | 6,13:1 | PASS |
| `--warn` / `--surface` (KPI) | 11,14:1 | 7,25:1 | PASS |
| `--bad` / `--bad-bg` (pill / botão destrutivo) | 8,50:1 | 6,47:1 | PASS |
| `--btn-primary-text` / `--btn-primary-bg` | 10,36:1 | 5,47:1 | PASS |

**Resumo:** 18/18 pares aprovados nos dois temas (mínimo **7,85:1** no escuro e **5,43:1** no claro; 0 falhas).

## 3. Tipografia

Piso mínimo de leitura: **13 px (`0.8125rem`)** em toda a interface.

| Papel | Família | Pesos | Tamanhos |
|---|---|---|---|
| Marca (`HELIX`, subtítulo) | `Orbitron`, `Space Grotesk`, sans-serif | 600, 800 | `1.62rem` (logo), `0.8125rem` (subtítulo, tracking `0.11em`) |
| Display (títulos, KPIs, painéis) | `Space Grotesk`, `Inter`, sans-serif | 500, 600, 700 | `1.35–1.70rem` (página), `1.20–1.62rem` (KPI), `1rem` (painel) |
| Corpo (labels, tabelas, formulários) | `Inter`, `Segoe UI`, system-ui | 400, 500, 600, 700 | `0.90rem` (nav), `0.85–0.875rem` (corpo/botões), `0.8125rem` (piso) |
| Monoespaçada (CNPJ, chave, valores, atalhos) | `JetBrains Mono`, ui-monospace | 500, 600 | `0.8125–0.85rem`, sempre com `font-variant-numeric: tabular-nums` |

## 4. Espaçamento e regra sem barra de rolagem (`100vh`)

| Elemento | Valor | Observação |
|---|---|---|
| Shell desktop (`> 960px`) | `height: 100vh; overflow: hidden` | Sem barra de rolagem global da página |
| Barra lateral | `252px` fixa (`100vh`) | Empilha no topo abaixo de `960px` |
| Área principal | Padding `1rem 1.65rem 1.1rem`, gap `0.85rem` | Cabeçalho compacto em 1 linha |
| Faixa de KPIs | Grid de 5 colunas, indicador lateral esquerdo `3.5px` | 3 colunas em `≤ 1180px` |
| Fila (split view) | Lista `300px` + detalhe `1fr` (`flex: 1; min-height: 0`) | Só a lista ou o viewer rolam internamente quando necessário; ações sempre fixas no rodapé |
| Agenda | Cabeçalho da tabela `sticky`, scroll interno só na tabela | Filtros e exportação sempre visíveis |
| Raios de borda | `--radius-sm: 8px`, `--radius-md: 12px`, `--radius-lg: 15px`, pills `999px` | Anel de foco `3px` em `--accent` (`:focus-visible`) |

## 5. Princípios de usabilidade ("zero atrito", para a #114)

- **Foco imediato no que importa:** na Fila, quando há erro em 1–2 campos (ex.: R01, R06, R05, C01), só os campos divergentes aparecem abertos e o primeiro já recebe foco automático; os demais ficam sob `"Ver todos os campos"`. DANFE escaneada abre direto nas **Duplicatas**; leitura recusada abre o formulário completo em branco.
- **Orientação explícita ("O que fazer agora"):** banner no topo do detalhe diz a ação recomendada em português simples, junto do código da regra e detalhe em texto puro.
- **Zero digitação de nome de campo:** todos os formatos (XML, DANFE, boleto) usam campos rotulados em português ao lado do documento original.
- **Rejeição e Recusa em modal:** não empurram o formulário nem geram rolagem; trazem motivos prontos em 1 clique + campo livre obrigatório (I10).
- **Segregação e alçada visíveis:** na tela de Aprovações, cartões bloqueados por I8 ou I9 explicam o motivo e, na demo com login simulado, oferecem atalho de 1 clique para trocar para o usuário elegível (a regra real segue na API).

## 6. Atalhos de teclado

Ativos fora de campos de texto (`input`, `textarea`, `select`), exceto `Esc` e `Ctrl+Enter`.

| Atalho | Ação |
|---|---|
| `1` – `5` | Navega entre Visão geral, Fila de exceções, Aprovações, Agenda e Envio |
| `J` / `K` ou `↓` / `↑` | Seleciona a próxima / anterior exceção na fila (com foco no campo divergente) |
| `/` | Foca a busca da tela atual (Fila ou Agenda) |
| `Ctrl` + `Enter` | Salva/confirma a correção do documento aberto na fila |
| `R` | Abre o modal de rejeição (motivo obrigatório) na fila |
| `T` | Alterna entre tema escuro e tema claro |
| `?` | Abre ou fecha o modal de atalhos |
| `Esc` | Fecha modais abertos |
