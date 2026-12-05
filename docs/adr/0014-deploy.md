# ADR-0014 — Deploy da demo pública: Render free, um container

- **Status:** Aceito
- **Data:** 2026-12-05
- **Decisor:** Responsável técnico
- **Issue:** — (decidido no planejamento, passo 4)

## Contexto
O Helix tem três processos (API, worker, Streamlit); o Streamlit Community Cloud usado no Lumen não os comporta. Nenhum free tier pesquisado (2026-12-05) oferece disco persistente.

## Opções consideradas
| Opção | Prós | Contras |
|---|---|---|
| A. Render free, um container com os três processos | Build remoto pelo Dockerfile; HTTPS e URL prontos | Dorme após 15 min sem tráfego; ~1 min para acordar; disco efêmero |
| B. Hugging Face Spaces (Docker) | Mais memória | Relatos (fórum, não oficiais) de restrição no free CPU desde jul/2026 |
| C. Sem deploy público | Zero custo de operação | Avaliador não consegue usar a demo |

## Decisão
- Render free web service com um container: Streamlit exposto na porta pública; API e worker em `localhost`, sob um supervisor de processos.
- Banco SQLite recriado no boot com o lote de demonstração já processado; LLM em modo offline (respostas gravadas) por padrão.
- Imagem construída e testada (smoke) no CI antes do deploy (ADR-0013).

## Por quê
- Única opção gratuita que roda o sistema inteiro com URL pública estável, sem depender de política não anunciada.
- Disco efêmero vira vantagem: todo visitante começa do mesmo estado limpo.

## Consequências
- README avisa o tempo de despertar (~1 min) e o reset a cada reinício.
- Uso de LLM ao vivo na demo pública (como o Lumen ADR-0013) fica para decisão no M3, se houver cota.
