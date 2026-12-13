# 2. Execução

Duas execuções do cenário foram registradas no GPSC, ambas com risco baixo.<br>
[← Voltar ao README](../README.md)

## Execução 1 – 12/12/2026, 01:40 às 01:45 (2 repetições)

**Ambiente.** Linux com Python 3.13, Flask 3.1, Redis 7 e SQLite. Os serviços `provider` e `crm` foram executados como processos locais, com as mesmas variáveis de ambiente do `docker-compose.yml` (`POLL_INTERVAL=3`, `POLL_WINDOW=3`, `GRACE=10`, `JITTER=0.6`).

**Entrada.** `python experiment/run_experiment.py` com 100 mensagens por cenário e 12 s de observação, nos testes E1 a E5.

**Saída.**

| Webhooks perdidos | Só webhook | Dois caminhos | Correções pelo polling |
|---|---|---|---|
| 0% | 0/100, convergiu em 0,51 s | 0/100, 0,51 s | 0 |
| 10% | 10/100, **não convergiu** | 0/100, 1,02 s | 14 |
| 30% | 27/100, **não convergiu** | 0/100, 2,03 s | 36 |
| 50% | 44/100, **não convergiu** | 0/100, 2,03 s | 46 |

- **E2:** assinatura falsa 403, outra conta 400, válido 202.
- **E3:** status `delivered` antes e depois do `sent` atrasado; não regrediu.
- **E4:** só webhook com 129 retries, 37 eventos descartados e 8 mensagens erradas; dois caminhos com 122 retries, 28 descartados e 0 erradas.
- **E5:** 3 alertas, ex.: "ALERTA: 11s sem sincronizar status (10 mensagens pendentes)".
- Regressões fora de ordem bloqueadas: de 1 a 12 por cenário.

**Problemas.** Na 1ª repetição, o contador de regressões também somava duplicatas (o webhook `queued` de uma mensagem já registrada como `queued`). O código foi corrigido para separar `ignored_duplicate` de `ignored_regression`; os dados acima são da 2ª repetição.

Arquivos: [`execucoes/execucao-1/`](execucoes/execucao-1/).

## Execução 2 – 12/12/2026, 02:12 às 02:19 (1 repetição)

**Ambiente.** Notebook Windows + Docker Desktop (WSL 2), pasta `C:\projetos\webhook-two-path`. Containers `wh-redis` (redis:7-alpine), `wh-provider` e `wh-crm` (python:3.12-slim + Flask), criados com `docker compose up -d --build` (imagens construídas em ~42 s). Experimento rodado no host em ambiente virtual Python 3.15.

**Entrada.** Teste rápido com 3 mensagens por `POST /send` (após 3 s, 2 em `delivered` e 1 ainda em `sent`, todas com `source = webhook`), seguido de `python experiment\run_experiment.py`, com os mesmos testes da execução 1.

**Saída.**

| Webhooks perdidos | Só webhook | Dois caminhos | Correções pelo polling |
|---|---|---|---|
| 0% | 0/100, convergiu em 2,67 s | 0/100, 1,58 s | 14 |
| 10% | 6/100, **não convergiu** | 0/100, 1,58 s | 25 |
| 30% | 30/100, **não convergiu** | 0/100, 2,6 s | 27 |
| 50% | 49/100, **não convergiu** | 0/100, 4,14 s | 44 |

- **E2:** 403, 400 e 202.
- **E3:** não regrediu.
- **E4:** só webhook com 110 retries, 35 descartados e 12 mensagens erradas; dois caminhos com 121 retries, 44 descartados e 0 erradas.
- **E5:** 2 alertas.
- Regressões fora de ordem bloqueadas: de 2 a 16 por cenário.

**Problemas.** Nenhum erro impediu a execução. Os containers de outros projetos foram parados temporariamente para liberar recursos e portas, e religados depois. A convergência foi um pouco mais lenta que na execução 1 (até 4,14 s), ainda dentro de 1 a 2 ciclos de polling. No cenário de 0% de perda com polling, o polling fez 14 correções de mensagens cujo último webhook ainda estava atrasado, sem efeito no resultado.

Arquivos: [`execucoes/execucao-2/`](execucoes/execucao-2/), incluindo a [saída completa do terminal](execucoes/execucao-2/terminal.txt).
