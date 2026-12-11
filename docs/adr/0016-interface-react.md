# ADR-0016 — Interface: React servido pela própria API, no lugar do Streamlit

- **Status:** Aceito (em vigor desde a #115)
- **Data:** 2026-12-08
- **Decisor:** Responsável técnico
- **Issues:** #112, #113, #114, #115
- **Substitui:** [ADR-0010](0010-interface.md)

## Contexto
Com a demo no ar, o responsável avaliou a tela como feia e cansativa: 95 cartões empilhados, nome do campo digitado à mão, detalhe em inglês. Ele pediu visual moderno (referência: Lumen) e o máximo de fluidez e facilidade de uso. No Streamlit, cada clique reexecuta a página no servidor, e o Render free tem 0,1 CPU.

## Opções consideradas
Versões lidas no npm e no PyPI em 2026-12-08.

| Opção | Prós | Contras |
|---|---|---|
| A. React 19.3 + TypeScript 7.0 + Vite 8.4 | Troca de tela e filtro no navegador; visual sem limites; arquivos estáticos pesam pouco no servidor | Mais trabalho; segunda linguagem no repo; a API passa a ser pública |
| B. Streamlit 1.68 com tema próprio, como o Lumen | Menos trabalho; API segue interna | Espera do servidor a cada clique; layout limitado |
| C. HTMX 2.0 com páginas do servidor | Sem build de front; visual livre | Telas e sessão à mão; ações ainda esperam o servidor |

## Decisão
- React + TypeScript + Vite, construído como arquivos estáticos e servido pelo FastAPI na mesma origem da API.
- **Nenhuma regra de negócio na interface** (mantido do ADR-0010); tipos gerados do OpenAPI.
- Login segue simulado.
- Protótipo visual aprovado pelo responsável (#112) antes de qualquer código de produto.

## Por quê
- É a opção que melhor atende à fluidez pedida, com o servidor fraco da demo.
- As regras já vivem na API: a troca não toca no domínio.

## Consequências
- A API deixa de ficar só em `localhost` na demo, o que muda o ADR-0014 e a ameaça T13: o limite de envios vai para o servidor, e as ameaças são revistas antes de publicar (#113).
- O CI ganha os gates do front, e a cadeia de suprimentos passa a incluir o npm (lockfile em modo frozen).
- O v1.0.0 e o vídeo esperam a interface nova. A demo em Streamlit seguiu no ar até a #115, que a trocou e removeu o Streamlit.
