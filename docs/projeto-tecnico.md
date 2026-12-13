# Documentação técnica – Webhook + Polling de Fallback

Projeto Avançado de Redes Convergentes · João Victor Coelho Trigueiro<br>
[← Voltar ao README](../README.md)

---

## Sumário

1. [Conceitos](#1-conceitos)
2. [Os cinco componentes do artigo](#2-os-cinco-componentes-do-artigo)
3. [Máquina de estados e idempotência](#3-máquina-de-estados-e-idempotência)
4. [Assinatura HMAC-SHA256](#4-assinatura-hmac-sha256)
5. [Provedor simulado e injeção de falhas](#5-provedor-simulado-e-injeção-de-falhas)
6. [API dos serviços](#6-api-dos-serviços)
7. [Parâmetros de configuração](#7-parâmetros-de-configuração)
8. [Variáveis do experimento](#8-variáveis-do-experimento)
9. [Recursos utilizados](#9-recursos-utilizados)
10. [Perguntas frequentes](#10-perguntas-frequentes)

---

## 1. Conceitos

| Termo | Significado |
|---|---|
| **Webhook** | Requisição HTTP POST que um sistema envia para outro quando um evento acontece. O provedor avisa; o cliente não precisa perguntar. |
| **Polling** | O cliente pergunta ao provedor, de tempos em tempos, como está cada item. Gasta mais requisições e chega atrasado, mas não depende de o aviso chegar. |
| **Idempotência** | Aplicar a mesma operação duas ou mais vezes dá o mesmo resultado que aplicar uma vez. Aqui, receber o mesmo status repetido não muda nada. |
| **Upsert** | Insere o registro se ele não existe, ou atualiza se já existe, sempre pela mesma chave (`MessageSid`). |
| **Status desatualizado** | O status guardado no CRM é diferente do status real no provedor. É a métrica principal do experimento. |

Onde isso aparece em Redes Convergentes: plataformas de voz e mensagem como **Twilio, Asterisk (via HTTP/ARI) e Home Assistant** usam webhooks para avisar outros sistemas sobre chamadas, SMS e eventos de sensores.

## 2. Os cinco componentes do artigo

Todos ficam em [`crm/app.py`](../crm/app.py), exceto o canal de eventos, que é o Redis.

### 2.1 Webhook endpoint – `POST /webhook/status`

1. Confere se o `AccountSid` é o da conta configurada. Se não for: **400**.
2. Recalcula a assinatura HMAC-SHA256 dos parâmetros e compara com o cabeçalho `X-Provider-Signature`. Se não bater: **403**.
3. Publica o evento na fila `status_events` do Redis.
4. Responde **202 Accepted** antes de qualquer gravação no banco.

Responder antes de gravar evita que o provedor espere o banco. Se a escrita demorasse, o provedor daria *timeout* e reenviaria o mesmo aviso.

### 2.2 Canal de eventos – Redis, lista `status_events`

Separa o recebimento da gravação. O endpoint faz `LPUSH`; o handler faz `BRPOP` e processa um evento por vez.

### 2.3 Handler – `event_handler()` e `upsert_status()`

- Ignora eventos de outra conta.
- Aplica a máquina de estados (seção 3) e faz o upsert pela chave `MessageSid`.
- Em falha transitória, devolve o evento à fila e tenta de novo até `MAX_RETRIES`. Esgotadas as tentativas, o evento vai para a fila `dead_letter` e é descartado, como no artigo.

### 2.4 Polling scheduler – `schedule_poll()` e `reconcile_once()`

- A cada `POLL_INTERVAL` segundos, busca no banco as mensagens ainda em `queued`, `sending` ou `sent` criadas há mais de `POLL_WINDOW` segundos.
- Para cada uma, consulta `GET /api/messages/<sid>` no provedor e grava o status com o mesmo upsert, marcando `source = poll`.
- Escreve **direto no banco**, sem passar pela fila, como o artigo descreve.
- É **auto-reagendável**: ao terminar, cancela o próprio gatilho e agenda o próximo, com uma trava que impede dois agendamentos ao mesmo tempo.

### 2.5 Monitoring job – `monitor()`

A cada `MONITOR_INTERVAL` segundos, compara o horário atual com o `last_successful_sync`. Se houver mensagens pendentes e a diferença passar de `POLL_INTERVAL + GRACE`, gera um alerta no log e em `GET /metrics`. Os alertas podem ser suprimidos com `suppress_alerts`.

## 3. Máquina de estados e idempotência

```mermaid
stateDiagram-v2
    [*] --> queued
    queued --> sending
    sending --> sent
    sent --> delivered
    sent --> undelivered
    sent --> failed
    delivered --> [*]
    undelivered --> [*]
    failed --> [*]
```

Cada status tem uma ordem:

| Status | Ordem |
|---|---|
| `queued` | 0 |
| `sending` | 1 |
| `sent` | 2 |
| `delivered`, `undelivered`, `failed` | 3 (finais) |

Regra do `upsert_status()`:

| Situação | Resultado | Métrica |
|---|---|---|
| Mensagem ainda não existe | Insere | `events_updated` |
| Mesmo status de novo | Ignora | `events_ignored_duplicate` |
| Status de ordem **menor ou igual** | Ignora: o status não volta | `events_ignored_regression` |
| Status de ordem **maior** | Atualiza | `events_updated` / `poll_updates` |

Como os dois caminhos usam a mesma regra, o resultado final não depende da ordem de chegada. O artigo chama isso de **convergência sem coordenação**.

## 4. Assinatura HMAC-SHA256

O provedor e o CRM compartilham um segredo (`AUTH_TOKEN`). A assinatura segue o formato da Twilio:

```
dados      = URL do webhook + chave1 + valor1 + chave2 + valor2 + ...   (chaves em ordem alfabética)
assinatura = Base64( HMAC-SHA256(AUTH_TOKEN, dados) )
```

O CRM recalcula a assinatura com o mesmo segredo e compara com `hmac.compare_digest`, que leva o mesmo tempo para qualquer resposta e não deixa um atacante descobrir a assinatura aos poucos. Quem não conhece o segredo não consegue gerar uma assinatura válida, e o webhook forjado recebe **403**.

## 5. Provedor simulado e injeção de falhas

[`provider/app.py`](../provider/app.py) faz o papel da Twilio:

1. `POST /api/messages` cria a mensagem em `queued` e devolve o `sid`.
2. Em segundo plano, a mensagem avança: `sending` (0,2 a 0,5 s) → `sent` (0,3 a 0,8 s) → final (0,5 a 1,5 s). O status final é sorteado: 85% `delivered`, 10% `undelivered`, 5% `failed`.
3. A cada mudança, envia um webhook assinado para `WEBHOOK_URL`.

| Falha | Parâmetro | Efeito |
|---|---|---|
| **Perda** | `drop_rate` (0 a 1) | Cada webhook tem essa probabilidade de não ser enviado |
| **Desordem** | `jitter` (segundos) | Cada webhook espera um tempo aleatório antes de sair, então podem chegar fora de ordem |

Os dois podem ser trocados com o sistema rodando: `POST /admin/config`.

## 6. API dos serviços

**CRM – porta 5000**

| Método e rota | Função |
|---|---|
| `POST /send` | Cria uma mensagem no provedor e o registro local (`{"to": "...", "body": "..."}`) |
| `GET /messages` | Lista as mensagens com `status` e `source` (`send`, `webhook` ou `poll`) |
| `POST /webhook/status` | Endpoint que recebe os webhooks do provedor |
| `GET /metrics` | Contadores, configuração atual, últimos alertas e tamanho das filas |
| `POST /admin/config` | Altera a configuração em tempo real (ex.: `{"polling_enabled": false}`) |
| `POST /admin/reset` | Apaga as mensagens e zera as métricas |

**Provedor – porta 5001**

| Método e rota | Função |
|---|---|
| `POST /api/messages` | Cria uma mensagem |
| `GET /api/messages/<sid>` | API de status, usada pelo polling |
| `GET /admin/truth` | Status real de todas as mensagens (usado pelo experimento) |
| `GET /admin/pending` | Quantas mensagens ainda não terminaram |
| `POST /admin/config` | Altera `drop_rate` e `jitter` |
| `POST /admin/reset` | Apaga as mensagens |

## 7. Parâmetros de configuração

Definidos no [`docker-compose.yml`](../docker-compose.yml):

| Variável | Serviço | Padrão | Função |
|---|---|---|---|
| `DROP_RATE` | provider | `0` | Fração de webhooks perdidos |
| `JITTER` | provider | `0.6` | Atraso aleatório máximo de cada webhook (s) |
| `AUTH_TOKEN` | ambos | `segredo-compartilhado` | Segredo da assinatura HMAC |
| `ACCOUNT_SID` | ambos | `AC-redes-convergentes` | Conta aceita pelo CRM |
| `POLLING_ENABLED` | crm | `1` | `0` = só webhook; `1` = dois caminhos |
| `POLL_INTERVAL` | crm | `3` | Intervalo do polling (s). Artigo: 3 a 5 min |
| `POLL_WINDOW` | crm | `3` | Idade mínima de uma mensagem para entrar no polling (s) |
| `GRACE` | crm | `10` | Tolerância antes do alerta (s). Artigo: 10 a 15 min |
| `DB_FAIL_RATE` | crm | `0` | Falha transitória simulada no banco (usada no teste E4) |
| `MAX_RETRIES` | crm | `3` | Novas tentativas antes de descartar um evento |

## 8. Variáveis do experimento

| Tipo | Variável | Descrição |
|---|---|---|
| Independente | Taxa de perda de webhooks (`DROP_RATE`) | 0%, 10%, 30% e 50% dos webhooks descartados pelo provedor |
| Independente | Polling de fallback (`POLLING_ENABLED`) | Ligado (dois caminhos) ou desligado (só webhook) |
| Independente | Atraso aleatório (`JITTER`) | Até 0,6 s por webhook; faz callbacks chegarem fora de ordem |
| Independente | Falha transitória no banco (`DB_FAIL_RATE`) | 30% das escritas falham; 1 nova tentativa e depois descarte |
| Independente | Assinatura e conta do webhook | Válido, com assinatura falsa ou de outra conta |
| Dependente | Mensagens com status desatualizado (%) | Status no CRM diferente do status real no provedor ao fim do teste |
| Dependente | Tempo de convergência (s) | Segundos até o CRM ficar igual ao provedor |
| Dependente | Regressões bloqueadas e correções pelo polling | Contadores em `GET /metrics` |
| Dependente | Resposta HTTP e alertas do monitor | 202, 400 ou 403; alertas quando a sincronização para |

## 9. Recursos utilizados

| Tipo | Recurso | Uso |
|---|---|---|
| Hardware | PC ou notebook com Docker | Windows com Docker Desktop (WSL 2) ou Linux; mínimo 4 GB de RAM |
| Software | [Docker e Docker Compose](https://docs.docker.com/compose/) | Orquestra os três containers |
| Software | [Python 3.12](https://www.python.org/) + [Flask](https://flask.palletsprojects.com/) | Provedor simulado e CRM |
| Software | [Redis 7](https://redis.io/) | Canal de eventos e fila `dead_letter` |
| Software | [SQLite](https://www.sqlite.org/) | Tabela `messages` (chave `MessageSid`) e `sync_state` |
| Software | [requests](https://requests.readthedocs.io/) + [matplotlib](https://matplotlib.org/) | Experimento e gráficos |
| Referência | [arXiv:2607.15529](https://arxiv.org/abs/2607.15529) | Artigo reproduzido |

## 10. Perguntas frequentes

**Por que não usar só polling?**<br>
Polling consulta o tempo todo, gasta requisições e chega atrasado. O webhook resolve quase todos os casos quando nada falha. O polling entra só para as mensagens que ficaram paradas.

**Os dois caminhos podem gravar ao mesmo tempo?**<br>
Podem. Os dois usam o mesmo upsert e a mesma máquina de estados, então o resultado final é o mesmo em qualquer ordem.

**Por que o polling fez correções mesmo com 0% de perda na execução 2?**<br>
Algumas mensagens ainda estavam esperando o último webhook (atrasado pelo `jitter`) quando o polling passou. O polling chegou antes do webhook; o resultado final foi o mesmo.

**O polling resolve tudo?**<br>
Não. Ele só corrige mensagens que já existem no CRM. Se o próprio envio (`POST /send`) falhar antes de o registro ser criado, não há o que reconciliar. O artigo aponta essa mesma limitação.

**O que acontece com um evento que falha várias vezes?**<br>
Vai para a fila `dead_letter` e é descartado. Sem polling, essa mensagem fica errada; com polling, ela é corrigida na rodada seguinte (teste E4).
