# Guia visual — Nova interface do Helix (família Lumen)

Referência para a implementação em React + TypeScript + Vite ([ADR-0016](../adr/0016-interface-react.md), issue #112 → #114).
Identidade derivada do **Lumen** (Vertex Store), adaptada ao fluxo operacional de contas a pagar.

Protótipo navegável: [index.html](index.html) (abra diretamente no navegador, sem servidor).

## 1. Cores e tokens CSS

Tema **escuro** é o padrão; o usuário alterna para **claro** pela barra lateral ou pela tecla `T`.

| Token | Escuro (`[data-theme="dark"]`) | Claro (`[data-theme="light"]`) | Uso |
|---|---|---|---|
| `--bg` | `#050811` | `#eef3f9` | Fundo base (com radial glows + grade 44×44 px) |
| `--surface` | `rgba(13, 20, 36, 0.84)` | `rgba(255, 255, 255, 0.90)` | Cartões, painéis, barras de filtro |
| `--surface-elevated` | `rgba(20, 31, 54, 0.92)` | `rgba(255, 255, 255, 0.98)` | Inputs, hover de tabela, visualizador |
| `--sidebar` | `rgba(8, 12, 24, 0.96)` | `rgba(248, 250, 253, 0.96)` | Barra lateral fixa (`260px`) |
| `--border` | `rgba(148, 163, 184, 0.16)` | `rgba(15, 23, 42, 0.12)` | Divisórias e bordas padrão |
| `--border-strong` | `rgba(56, 189, 248, 0.40)` | `rgba(3, 105, 161, 0.42)` | Item selecionado, hover de card, badge |
| `--text` | `#f1f5f9` | `#0f172a` | Texto principal e valores |
| `--text-secondary` | `#cbd5e1` | `#334155` | Rótulos, subtítulos e cabeçalhos de tabela |
| `--muted` | `#9fb0c9` | `#475569` | Metadados, dicas de campo e legendas |
| `--accent` | `#38bdf8` | `#0369a1` | Destaque primário, eyebrow, códigos |
| `--accent-2` | `#a5b4fc` | `#4338ca` | Destaque secundário e gradiente da marca |
| `--btn-primary-bg` / `text` | `#38bdf8` / `#050811` | `#0369a1` / `#ffffff` | Ação principal (salvar, aprovar, enviar) |
| `--good` / `--good-bg` | `#4ade80` / `rgba(34, 197, 94, 0.14)` | `#166534` / `rgba(21, 128, 61, 0.12)` | Aprovado, conciliado automático |
| `--warn` / `--warn-bg` | `#fbbf24` / `rgba(245, 158, 11, 0.14)` | `#9a3412` / `rgba(180, 83, 9, 0.12)` | Exceção, aguardando aprovação, campo a revisar |
| `--bad` / `--bad-bg` | `#fda4af` / `rgba(244, 63, 94, 0.16)` | `#9f1239` / `rgba(190, 18, 60, 0.12)` | Rejeitado, recusado, erro de validação |

## 2. Contraste medido (WCAG 2.2 AA)

Critério WCAG 2.2 AA para texto normal: **≥ 4,50:1**. Medido por script diretamente sobre os tokens de `docs/prototype/index.html` (cores com transparência compositadas sobre `--bg` / `--surface` / `--sidebar`):

| Par texto / fundo | Escuro | Claro | AA (≥ 4,50:1) |
|---|---:|---:|---|
| `--text` / `--bg` | 18,27:1 | 16,00:1 | PASS |
| `--text` / `--surface` | 17,05:1 | 17,67:1 | PASS |
| `--text` / `--surface-elevated` | 15,32:1 | 17,85:1 | PASS |
| `--text` / `--accent-soft` (nav ativo) | 13,15:1 | 14,41:1 | PASS |
| `--text-secondary` / `--surface` | 12,58:1 | 10,25:1 | PASS |
| `--text-secondary` / `--surface-elevated` | 11,30:1 | 10,35:1 | PASS |
| `--muted` / `--surface` | 8,48:1 | 7,50:1 | PASS |
| `--muted` / `--surface-elevated` | 7,61:1 | 7,58:1 | PASS |
| `--muted` / `--sidebar` | 8,85:1 | 7,25:1 | PASS |
| `--accent` / `--surface` | 8,72:1 | 5,87:1 | PASS |
| `--accent` / `--surface-elevated` | 7,83:1 | 5,93:1 | PASS |
| `--accent-2` / `--surface` | 9,37:1 | 7,82:1 | PASS |
| `--good` / `--good-bg` (pill) | 8,61:1 | 6,01:1 | PASS |
| `--good` / `--surface` (KPI) | 10,72:1 | 7,06:1 | PASS |
| `--warn` / `--warn-bg` (pill) | 8,94:1 | 6,12:1 | PASS |
| `--warn` / `--surface` (KPI) | 11,19:1 | 7,23:1 | PASS |
| `--bad` / `--bad-bg` (pill / botão destrutivo) | 8,51:1 | 6,46:1 | PASS |
| `--btn-primary-text` / `--btn-primary-bg` | 9,34:1 | 5,93:1 | PASS |

**Resumo:** 18/18 pares aprovados nos dois temas (mínimo **7,61:1** no escuro e **5,87:1** no claro; 0 falhas).

## 3. Tipografia

Piso mínimo de leitura: **13 px (`0.8125rem`)** em toda a interface, igual ao Lumen.

| Papel | Família | Pesos | Tamanhos |
|---|---|---|---|
| Marca (`HELIX`, subtítulo) | `Orbitron`, `Space Grotesk`, sans-serif | 600, 800 | `1.72rem` (logo), `0.8125rem` (subtítulo, tracking `0.15em`) |
| Display (títulos, KPIs, painéis) | `Space Grotesk`, `Inter`, sans-serif | 500, 600, 700 | `1.5–2.05rem` (página), `1.3–1.85rem` (KPI), `1.06rem` (painel) |
| Corpo (labels, tabelas, formulários) | `Inter`, `Segoe UI`, system-ui | 400, 500, 600, 700 | `0.92rem` (nav), `0.875rem` (corpo/botões), `0.8125rem` (piso) |
| Monoespaçada (CNPJ, chave, valores, atalhos) | `JetBrains Mono`, ui-monospace | 500, 600 | `0.8125–0.85rem`, sempre com `font-variant-numeric: tabular-nums` |

## 4. Espaçamento, raios e layout

| Elemento | Valor | Observação |
|---|---|---|
| Barra lateral | `260px` fixa (`sticky`, `100vh`) | Empilha no topo abaixo de `960px` |
| Área principal | Padding `1.35rem 2rem 2rem`, gap vertical `1.15rem` | Sem largura máxima artificial em telas largas |
| Faixa de KPIs | Grid de 5 colunas, gap `0.95rem` | 3 colunas em `≤ 1200px`, 2 colunas em `≤ 960px` |
| Fila (split view) | Lista `330px` (scroll próprio) + detalhe `1fr` | Dentro do detalhe: documento original (`1.05fr`) + campos (`1fr`); empilha em `≤ 1200px` |
| Raios de borda | `--radius-sm: 8px`, `--radius-md: 12px`, `--radius-lg: 16px`, pills `999px` | Consistente entre inputs, cards e botões |
| Anel de foco | `3px` em `--accent` (`:focus-visible`) | Visível em navegação por teclado |

## 5. Princípios de fluxo (para a implementação #114)

- **Zero digitação de nome de campo:** todos os documentos (NF-e XML, DANFE nativa/escaneada, boleto nativo/escaneado) usam formulário rotulado em português, com destaque nos campos ligados ao achado da regra.
- **Documento original ao lado dos campos:** na fila, o analista confere o arquivo (XML formatado com linha destacada ou PDF/imagem renderizado com zoom) sem trocar de aba.
- **Linguagem de negócio em pt-BR:** código da regra (`R01–R08`, `C01–C03`, `CONFIRMATION_REQUIRED`) sempre acompanhado da explicação de negócio e do detalhe em texto puro (nunca renderizado como HTML/Markdown vindo do documento).
- **Segregação e alçada visíveis:** na tela de Aprovações, botões bloqueados por I8 (alçada) ou I9 (mesmo autor da correção) explicam o porquê na própria interface, mas a regra real continua garantida na API.

## 6. Atalhos de teclado

Ativos fora de campos de texto (`input`, `textarea`, `select`), exceto `Esc` e `Ctrl+Enter`.

| Atalho | Ação |
|---|---|
| `1` – `5` | Navega entre Visão geral, Fila de exceções, Aprovações, Agenda e Envio |
| `J` / `K` ou `↓` / `↑` | Seleciona a próxima / anterior exceção na fila |
| `/` | Foca a busca da tela atual (Fila ou Agenda) |
| `Ctrl` + `Enter` | Salva/confirma a correção do documento aberto na fila |
| `R` | Abre o painel de rejeição (motivo obrigatório) na fila |
| `T` | Alterna entre tema escuro e tema claro |
| `?` | Abre ou fecha o modal de atalhos |
| `Esc` | Fecha modais abertos ou cancela o painel de rejeição |
