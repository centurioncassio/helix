# ADR-0010 — Interface: Streamlit como cliente fino da API

- **Status:** Aceito; será substituído pelo [ADR-0016](0016-interface-react.md) na #115
- **Data:** 2026-12-05
- **Decisor:** Responsável técnico
- **Issue:** — (decidido no planejamento, passo 4)

## Contexto
Analista precisa de fila de exceções com formulário de correção; gestor precisa aprovar e ver a agenda de pagamentos. Risco R7: a interface pode não suportar bem fluxo com estado e papéis. Segregação e alçada (I7–I9) vivem no domínio e na API.

## Opções consideradas
| Opção | Prós | Contras |
|---|---|---|
| A. Streamlit como cliente fino da API | Mais rápido; mesma ferramenta do Lumen | Modelo de reexecução do script; menos "web app" |
| B. FastAPI + Jinja + HTMX | Cara de sistema web real; um app só | Telas, formulários e sessão à mão: dias a mais no prazo |
| C. NiceGUI | Feito para painéis com formulários | Ferramenta nova, sem reaproveitamento |

## Decisão
- Streamlit (versão verificada na fundação), páginas: fila de exceções, detalhe do documento com trilha, agenda de pagamentos, aprovações, métricas da operação.
- **Nenhuma regra de negócio na interface:** toda ação é uma chamada à API; a UI só mostra e envia.
- Login simulado: seleção de usuário (2 analistas, 1 gestor), enviado à API em cada chamada.

## Por quê
- Com as regras na API, a fragilidade conhecida do Streamlit não afeta a correção.
- Prazo de ~1 semana e consistência com o Lumen.

## Consequências
- Teste de API prova que chamar a API direto, sem a UI, continua barrado por I7–I9.
- Trocar a interface no futuro não exige tocar no domínio.
