# 4. Finalização

Texto da fase Finalizar do GPSC (12/12/2026, declaração de integridade aceita), atualizado com os números da execução 2.<br>
[← Voltar ao README](../README.md)

## Interpretação final

A arquitetura de dois caminhos do artigo foi reproduzida e avaliada com injeção de falhas. Só com webhook, a perda de webhooks vira status errado permanente (até 44% das mensagens com 50% de perda na execução 1, e 49% na execução 2). Com o polling de fallback, todas as mensagens terminaram com o status correto em poucos segundos, sem prejuízo quando não há perda. A máquina de estados só para frente bloqueou todas as regressões fora de ordem, a assinatura HMAC barrou webhooks forjados e o monitor alertou quando a sincronização parou.

## Conclusões

Sim, o problema foi resolvido no ambiente testado. O polling de fallback eliminou os status desatualizados causados por webhooks perdidos em todos os níveis de perda testados (0% a 50%), o que rejeita H0 e confirma H1. O propósito foi atingido: a arquitetura do artigo foi implementada e recebeu a validação experimental que o trabalho original não apresenta.

## Limitações do estudo

Provedor simulado em vez da API real da Twilio; tempos reduzidos de minutos para segundos; 100 mensagens por cenário e duas execuções, sem análise estatística de variância; o polling só corrige mensagens que já existem no CRM, limitação também apontada pelo artigo.

## Trabalhos futuros

Repetir o experimento várias vezes e calcular média e desvio; testar com tempos reais (polling de 3 a 5 min); medir a carga extra de requisições do polling; integrar a um provedor real ou ao Asterisk/Home Assistant do projeto básico; adicionar *timestamp* ao HMAC contra ataques de repetição.

## Dados utilizados

Execuções 1 e 2 (800 mensagens cada nos 8 cenários do E1, mais os testes E2 a E5). Código completo neste repositório; tutorial em [TUTORIAL.md](../TUTORIAL.md); vídeo no [YouTube](https://youtube.com/shorts/ph4GT0EFGsM).
