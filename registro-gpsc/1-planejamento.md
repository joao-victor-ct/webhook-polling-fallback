# 1. Definição e planejamento

Registro do projeto na plataforma GPSC (fora do ar desde 13/12/2026). Conteúdo cadastrado em 12/12/2026.<br>
[← Voltar ao README](../README.md)

## Definição do projeto

**Título:** Reprodução e avaliação da arquitetura de dois caminhos (webhook + polling de fallback) para verificação de status de mensagens<br>
**Responsável:** João Victor Coelho Trigueiro<br>
**Tema:** Webhooks e confiabilidade na integração de sistemas de comunicação<br>
**Licença dos dados:** CC-BY 4.0

**Contexto.** Plataformas de voz e mensagens (como Twilio, Asterisk e Home Assistant) avisam outros sistemas sobre eventos por webhooks: requisições HTTP POST enviadas quando algo acontece, como uma mensagem entregue. O sistema que recebe depende desses avisos para manter o status de cada mensagem atualizado. Este projeto avançado reproduz o artigo de Devam Gupta, *Two-Path Status Verification for Outbound Enterprise Messaging Pipelines: Webhook and Scheduled Polling Fallback Architecture* ([arXiv:2607.15529](https://arxiv.org/abs/2607.15529), julho de 2026).

**Problema.** Webhooks se perdem por falhas de rede, endpoint fora do ar ou retries esgotados, e podem chegar fora de ordem. Quando isso acontece, o registro fica parado no último status conhecido (por exemplo, "sent") para sempre. O artigo propõe somar ao webhook um polling agendado de fallback, mas não apresenta nenhum experimento que comprove a solução.

**Propósito.** Implementar a arquitetura do artigo em containers (provedor simulado, receptor com fila Redis, máquina de estados, upsert idempotente, polling de fallback e monitor) e medir, com injeção de falhas, quanto o caminho de fallback reduz as mensagens com status desatualizado. A avaliação experimental é a contribuição desta reprodução, já que o artigo original não tem testes.

**Hipóteses**

| | Enunciado |
|---|---|
| **H0** | Adicionar o polling de fallback não muda a proporção de mensagens com status desatualizado quando webhooks são perdidos. |
| **H1** | Com o polling de fallback, a proporção de mensagens com status desatualizado cai para perto de zero, mesmo com 50% dos webhooks perdidos. |

**Palavras-chave:** webhook, polling, confiabilidade, HMAC, Docker, Redis, injeção de falhas, redes convergentes

## Metodologia

| Item | Valor |
|---|---|
| Procedimento | Pesquisa experimental |
| Abordagem | Quantitativa |
| Natureza | Aplicada |
| Objetivo experimental | Reproduzir a arquitetura de dois caminhos (webhook + polling de fallback) e avaliar, com injeção de falhas, a redução de mensagens com status desatualizado |

| Fase | Data | Descrição |
|---|---|---|
| Planejamento | 12/12/2026 | Escolha do artigo, estudo da arquitetura e definição do ambiente em containers e dos cenários de falha |
| Execução | 12/12/2026 | Implementação do provedor simulado e do receptor (CRM) com Redis e SQLite; execução dos experimentos com 100 mensagens por cenário |
| Análise | 12/12/2026 | Comparação entre só webhook e dois caminhos com 0%, 10%, 30% e 50% de perda e verificação das hipóteses |
| Finalização | 15/12/2026 | Tutorial, vídeo de demonstração e apresentação em sala |

## Planejamento

**Descrição da fase.** Ambiente com 3 containers orquestrados por Docker Compose: provedor de mensagens simulado (papel da Twilio), receptor CRM (Flask + SQLite) e Redis como canal de eventos. Cenários de falha planejados: perda de 0%, 10%, 30% e 50% dos webhooks, desordem por atraso aleatório de até 0,6 s, falha transitória de 30% no banco e polling desligado com perda total (teste do monitor). Cada cenário usa 100 mensagens, com e sem o polling de fallback.

### Cenário 1 – Webhook com polling de fallback sob perda de webhooks, desordem e falha no banco (Docker Compose)

A cada mudança de status (queued, sending, sent, delivered/undelivered/failed), o provedor envia um webhook HTTP POST assinado com HMAC-SHA256. O CRM valida conta e assinatura (400/403), publica o evento no Redis e responde 202; um handler aplica a máquina de estados só para frente e faz upsert idempotente pela chave MessageSid. O caminho de fallback é um polling auto-reagendável a cada 3 s que consulta `GET /api/messages/<sid>` para os registros parados, e um monitor alerta se a sincronização parar. Os tempos do artigo (3 a 5 min de polling e 10 a 15 min de tolerância) foram reduzidos para 3 s e 10 s.

**Medição.** Enviar 100 mensagens por cenário com 0%, 10%, 30% e 50% de webhooks perdidos, com e sem o polling, e comparar o status final no CRM com o status real no provedor. Também são testados: webhook forjado e de outra conta, callback fora de ordem, 30% de falha transitória no banco e alerta do monitor com polling desligado.

| Item do cenário | Onde está |
|---|---|
| Tutorial | [TUTORIAL.md](../TUTORIAL.md) |
| Vídeo | [YouTube](https://youtube.com/shorts/ph4GT0EFGsM) |
| Algoritmo de entrada (Python/Flask, YAML do Docker Compose, Bash) | [`provider/`](../provider/), [`crm/`](../crm/), [`docker-compose.yml`](../docker-compose.yml), [`demo.sh`](../demo.sh) |
| Algoritmo de saída (Python: requests + matplotlib) | [`experiment/run_experiment.py`](../experiment/run_experiment.py) |

As variáveis independentes e dependentes e os recursos (hardware e software) estão na [documentação técnica](../docs/projeto-tecnico.md#8-variáveis-do-experimento).
