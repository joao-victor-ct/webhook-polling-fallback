<div align="center">

# 🔁 Webhook + Polling de Fallback
## Projeto Avançado · Reprodução e avaliação de artigo científico

**Webhooks assinados com HMAC · Fila de eventos no Redis · Máquina de estados idempotente · Polling que corrige o que o webhook perde**

![Docker](https://img.shields.io/badge/Docker_Compose-2496ED?logo=docker&logoColor=white)
![Python](https://img.shields.io/badge/Python-3.12-3776AB?logo=python&logoColor=white)
![Flask](https://img.shields.io/badge/Flask-3.1-000000?logo=flask&logoColor=white)
![Redis](https://img.shields.io/badge/Redis-7-DC382D?logo=redis&logoColor=white)
![SQLite](https://img.shields.io/badge/SQLite-003B57?logo=sqlite&logoColor=white)

*Disciplina de Redes Convergentes · IFPB*<br>
*João Victor Coelho Trigueiro*

</div>

---

## 📌 Sumário

- [O problema](#-o-problema)
- [Vídeo de demonstração](#-vídeo-de-demonstração)
- [O artigo reproduzido](#-o-artigo-reproduzido)
- [Arquitetura](#-arquitetura)
- [Como uma mensagem é atualizada](#-como-uma-mensagem-é-atualizada)
- [Como executar](#-como-executar)
- [O experimento](#-o-experimento)
- [Resultados](#-resultados)
- [O que a reprodução acrescenta ao artigo](#-o-que-a-reprodução-acrescenta-ao-artigo)
- [Limitações e próximos passos](#-limitações-e-próximos-passos)
- [Estrutura do repositório](#-estrutura-do-repositório)

---

## 🎯 O problema

Plataformas de voz e mensagens, como **Twilio, Asterisk e Home Assistant**, avisam outros sistemas sobre eventos por **webhook**: uma requisição HTTP POST enviada quando algo acontece, por exemplo "a mensagem foi entregue".

O sistema que recebe depende desses avisos para saber o status de cada mensagem. Só que **webhooks se perdem**: a rede falha, o servidor está fora do ar, as tentativas se esgotam. Eles também podem **chegar fora de ordem**. Quando isso acontece, o registro fica parado no último status que chegou, por exemplo `sent`, **para sempre**.

## 🎬 Vídeo de demonstração

<div align="center">

[![Vídeo de demonstração no YouTube](https://img.youtube.com/vi/ph4GT0EFGsM/hqdefault.jpg)](https://youtube.com/shorts/ph4GT0EFGsM)

**[Assistir no YouTube](https://youtube.com/shorts/ph4GT0EFGsM)**

</div>

## 📄 O artigo reproduzido

> Gupta, D. **Two-Path Status Verification for Outbound Enterprise Messaging Pipelines: Webhook and Scheduled Polling Fallback Architecture.** arXiv:2607.15529, julho de 2026. https://arxiv.org/abs/2607.15529

O artigo propõe que **dois caminhos** escrevam no mesmo registro:

| Caminho | Como funciona | Papel |
|---|---|---|
| **Primário: webhook** | O provedor avisa cada mudança de status em tempo real | Rápido, cobre quase todos os casos |
| **Fallback: polling** | De tempos em tempos, o sistema pergunta ao provedor o status das mensagens que ficaram paradas | Corrige o que o webhook perdeu |

Uma **máquina de estados "só para frente"** garante que um aviso atrasado nunca faça o status voltar, e um **monitor** alerta se a sincronização parar.

**O artigo descreve a arquitetura, mas não tem nenhum experimento.** Este projeto implementa a arquitetura inteira em containers e acrescenta uma **avaliação com injeção de falhas**, que mede o quanto o fallback realmente resolve.

## 🧱 Arquitetura

```mermaid
flowchart LR
    P["Provedor simulado<br/>(papel da Twilio)<br/>:5001"]
    subgraph CRM["CRM receptor :5000"]
        W["1 Webhook endpoint<br/>valida conta e HMAC<br/>responde 202"]
        H["3 Handler<br/>máquina de estados<br/>retry e descarte"]
        PL["4 Polling<br/>a cada 3 s"]
        M["5 Monitor<br/>alerta se parar"]
    end
    R[("2 Redis<br/>fila status_events")]
    DB[("SQLite<br/>upsert por MessageSid")]

    P -- "webhook POST assinado" --> W
    W -- "evento" --> R
    R --> H
    H -- "upsert" --> DB
    PL -- "GET /api/messages/sid" --> P
    PL -- "escreve direto" --> DB
    DB -. "last_sync" .-> M
```

| Componente do artigo | Onde está no código | O que faz |
|---|---|---|
| **1. Webhook endpoint** | [`crm/app.py`](crm/app.py) → `webhook_status()` | Confere o `AccountSid` (400) e a assinatura HMAC-SHA256 (403), publica o evento e responde **202** antes de gravar |
| **2. Canal de eventos** | Redis, lista `status_events` | Separa o recebimento da escrita, para o provedor não esperar o banco |
| **3. Handler** | `event_handler()` e `upsert_status()` | Aplica a máquina de estados e faz **upsert idempotente** pela chave `MessageSid`; em falha tenta de novo e, se esgotar, manda para `dead_letter` |
| **4. Polling scheduler** | `schedule_poll()` e `reconcile_once()` | Se reagenda sozinho e consulta o provedor para os registros ainda em `queued`, `sending` ou `sent` |
| **5. Monitoring job** | `monitor()` | Alerta se passar do intervalo + tolerância sem sincronizar |
| **Provedor (Twilio)** | [`provider/app.py`](provider/app.py) | Simula o ciclo de vida, assina os webhooks e permite **perder** (`drop_rate`) e **embaralhar** (`jitter`) os avisos |

Os tempos do artigo (polling de 3 a 5 min, tolerância de 10 a 15 min) foram reduzidos para **3 s e 10 s**, para o experimento caber em poucos minutos. A lógica é a mesma.

> 📄 Explicação detalhada de cada componente, da máquina de estados e da assinatura HMAC: **[documentação técnica](docs/projeto-tecnico.md)**.

## 🔄 Como uma mensagem é atualizada

```mermaid
sequenceDiagram
    participant C as CRM
    participant P as Provedor
    participant R as Redis
    participant DB as SQLite
    C->>P: POST /api/messages
    P-->>C: sid, status queued
    P->>C: webhook sending (assinado com HMAC)
    C->>R: publica o evento
    C-->>P: 202 Accepted
    R->>DB: upsert sending
    P--xC: webhook delivered (perdido na rede)
    Note over C,DB: o CRM ficaria parado em sending para sempre
    C->>P: polling GET /api/messages/sid
    P-->>C: status delivered
    C->>DB: upsert delivered (source = poll)
    P->>C: webhook sent (chegou atrasado)
    R->>DB: ignorado, sent é anterior a delivered
```

A máquina de estados ordena os status assim: `queued` < `sending` < `sent` < `delivered` / `undelivered` / `failed`. Um status só substitui outro de ordem **menor**. Por isso os dois caminhos podem escrever em qualquer ordem e o resultado final é sempre o mesmo.

## 🚀 Como executar

**Requisitos:** Docker com Compose v2. Para o experimento completo, também Python 3.10+.<br>
O passo a passo completo, com instalação e solução de problemas, está no **[TUTORIAL.md](TUTORIAL.md)**, separado para **[Linux](TUTORIAL.md#-passo-a-passo-no-linux)** e **[Windows](TUTORIAL.md#-passo-a-passo-no-windows-powershell)**.

### 🐧 Linux (bash)

```bash
git clone https://github.com/joao-victor-ct/webhook-polling-fallback.git
cd webhook-polling-fallback
docker compose up -d --build           # use "sudo docker ..." se der "permission denied"
docker compose ps                      # wh-redis, wh-provider e wh-crm devem estar "running"
bash demo.sh                           # demonstração passo a passo (ENTER avança)
python3 -m venv .venv && source .venv/bin/activate
pip install -r experiment/requirements.txt
python experiment/run_experiment.py    # experimento completo, ~3 minutos
cat experiment/results/RESULTADOS.md
docker compose down -v                 # desliga tudo
```

### 🪟 Windows (PowerShell)

```powershell
Set-ExecutionPolicy -Scope Process -ExecutionPolicy Bypass   # libera scripts só nesta janela
cd C:\projetos\webhook-polling-fallback-main                  # pasta extraída do "Download ZIP"
docker compose up -d --build           # com o Docker Desktop aberto ("Engine running")
docker compose ps
.\demo.ps1                             # demonstração passo a passo (ENTER avança)
py -m venv .venv; .\.venv\Scripts\Activate.ps1
pip install -r experiment\requirements.txt
python experiment\run_experiment.py
Get-Content experiment\results\RESULTADOS.md -Encoding UTF8
docker compose down -v
```

As portas usadas são **5000** (CRM) e **5001** (provedor). Se estiverem ocupadas, veja o passo L3/W3 do tutorial.

## 🧪 O experimento

O script [`experiment/run_experiment.py`](experiment/run_experiment.py) controla o provedor e o CRM pela própria API e roda cinco testes:

| Teste | O que faz | O que verifica |
|---|---|---|
| **E1** Perda de webhooks | 100 mensagens com 0%, 10%, 30% e 50% dos webhooks perdidos, **com e sem** o polling | Quantas mensagens terminam com status errado e em quanto tempo o CRM fica igual ao provedor |
| **E2** Segurança | Webhook com assinatura falsa, de outra conta e válido | Respostas 403, 400 e 202 |
| **E3** Ordem | "sent" atrasado enviado depois de "delivered" | O status não pode voltar |
| **E4** Falha no banco | 30% das gravações falham, 1 nova tentativa e depois descarte | Se o polling recupera o que foi descartado |
| **E5** Monitoramento | Polling desligado e 100% de perda | Se o monitor gera alerta |

## 📊 Resultados

O experimento foi executado duas vezes: no Linux, com os serviços como processos, e no **Windows com Docker Desktop**.

<div align="center">
<img src="docs/img/resultado.png" alt="Gráfico de barras: só com webhook, 10%, 27% e 44% de erro na execução 1 e 6%, 30% e 49% na execução 2 para 10%, 30% e 50% de perda; com os dois caminhos, 0% em todos os cenários" width="720">
</div>

| Webhooks perdidos | Só webhook<br>execução 1 | Só webhook<br>execução 2 (Docker) | Dois caminhos<br>execução 1 | Dois caminhos<br>execução 2 (Docker) |
|---|---|---|---|---|
| 0% | 0% | 0% | 0% (0,5 s) | 0% (1,6 s) |
| 10% | **10%** | **6%** | 0% (1,0 s) | 0% (1,6 s) |
| 30% | **27%** | **30%** | 0% (2,0 s) | 0% (2,6 s) |
| 50% | **44%** | **49%** | 0% (2,0 s) | 0% (4,1 s) |

Entre parênteses, o tempo até o CRM ficar igual ao provedor. **Só com webhook, nunca convergiu.**

<div align="center">
<img src="docs/img/convergencia.png" alt="Gráfico de linhas: com 30% de perda, a linha só com webhook fica parada em 27 mensagens erradas, e a linha com polling cai para zero em cerca de 2 segundos" width="620">
<br><sub>Execução 1, cenário com 30% de perda: a linha só com webhook fica parada; com o polling, cai a zero em cerca de 2 s.</sub>
</div>

| Teste | Execução 1 | Execução 2 (Docker) |
|---|---|---|
| **E2** Assinatura falsa / outra conta / válido | 403 / 400 / 202 | 403 / 400 / 202 |
| **E3** "sent" atrasado depois de "delivered" | Continuou `delivered` | Continuou `delivered` |
| **E4** Mensagens erradas com 30% de falha no banco | Só webhook: 8 · Dois caminhos: **0** | Só webhook: 12 · Dois caminhos: **0** |
| **E5** Alertas do monitor | 3 | 2 |

**Conclusão:** a hipótese nula (H0, "o polling não muda a proporção de mensagens erradas") foi **rejeitada**, e a alternativa (H1, "com o polling, a proporção cai para perto de zero mesmo com 50% de perda") foi **confirmada** nas duas execuções.

Registro completo: [execução](registro-gpsc/2-execucao.md), [análise](registro-gpsc/3-analise.md) e a [saída do terminal](registro-gpsc/execucoes/) de cada execução.

## ➕ O que a reprodução acrescenta ao artigo

- **Validação experimental**, que o artigo não tem: medição com perda de 0% a 50%, desordem, falha no banco, ataque e monitoramento.
- **Ambiente reproduzível** em três containers, que qualquer pessoa sobe com um comando.
- **Provedor simulado com injeção de falhas** controlável pela API (`/admin/config`), útil para testar outros receptores de webhook.
- **Demonstração ao vivo** em [`demo.sh`](demo.sh) (Linux) e [`demo.ps1`](demo.ps1) (Windows).

## 🚧 Limitações e próximos passos

**Limitações**
- O provedor é **simulado**, não a API real da Twilio.
- Os tempos foram reduzidos de minutos para segundos.
- 100 mensagens por cenário e duas execuções, sem análise estatística de variância.
- O polling só corrige mensagens que já existem no CRM, limitação que o próprio artigo aponta.

**Próximos passos**
- Repetir o experimento várias vezes e calcular média e desvio.
- Testar com os tempos reais (polling de 3 a 5 min) e medir a carga extra de requisições.
- Integrar a um provedor real, ou ao Asterisk e ao Home Assistant do projeto básico.
- Incluir um *timestamp* na assinatura HMAC contra ataques de repetição (*replay*).

## 📁 Estrutura do repositório

| Caminho | O que tem |
|---|---|
| [`README.md`](README.md) | Esta página: visão geral, como executar e resultados |
| [`TUTORIAL.md`](TUTORIAL.md) | Passo a passo completo para **Linux** e **Windows**, com solução de problemas |
| [`docs/projeto-tecnico.md`](docs/projeto-tecnico.md) | **Documentação técnica:** cada componente em detalhe, máquina de estados, HMAC, parâmetros e perguntas frequentes |
| [`docs/img/`](docs/img/) | Gráficos dos resultados |
| [`registro-gpsc/`](registro-gpsc/) | Registro do projeto na plataforma GPSC: [planejamento](registro-gpsc/1-planejamento.md), [execução](registro-gpsc/2-execucao.md), [análise](registro-gpsc/3-analise.md), [finalização](registro-gpsc/4-finalizacao.md) e a [saída do terminal](registro-gpsc/execucoes/) de cada execução |

**Código**

| Arquivo | Função |
|---|---|
| [`docker-compose.yml`](docker-compose.yml) | Sobe os 3 containers (`wh-redis`, `wh-provider` e `wh-crm`) e define os parâmetros |
| [`provider/app.py`](provider/app.py) | Provedor simulado: cria mensagens, muda o status, envia webhooks assinados e permite injetar perda e desordem |
| [`crm/app.py`](crm/app.py) | Receptor com os dois caminhos: endpoint de webhook, fila, handler, polling e monitor |
| [`experiment/run_experiment.py`](experiment/run_experiment.py) | Roda os testes E1 a E5 e gera tabela, CSV, JSON e gráficos em `experiment/results/` |
| [`demo.sh`](demo.sh) / [`demo.ps1`](demo.ps1) | Demonstração passo a passo, para Linux e para Windows |
| `*/Dockerfile`, `*/requirements.txt` | Imagens e bibliotecas de cada serviço |

---

<div align="center">

**Redes Convergentes · IFPB** · Profª Luciana Pereira Oliveira<br>
João Victor Coelho Trigueiro

</div>
