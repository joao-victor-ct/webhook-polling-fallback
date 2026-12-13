# 3. Análise

[← Voltar ao README](../README.md)

**Origem dos dados.** Script `experiment/run_experiment.py`, que compara o status no CRM (`GET /messages` e `/metrics`, SQLite) com o status real no provedor simulado (`GET /admin/truth`).

## Interpretação

A reprodução confirma a proposta do artigo e acrescenta a validação empírica que ele não tem.

1. **Perda de webhooks.** Só com webhook, a proporção de mensagens com status errado acompanha a perda (10%, 27% e 44% na execução 1; 6%, 30% e 49% na execução 2, para 10%, 30% e 50% de perda) e nunca se corrige. Com os dois caminhos, ficou em 0% em todos os cenários, e o CRM ficou igual ao provedor em 1 a 4 s, ou seja, em 1 a 2 ciclos de polling. O número de correções feitas pelo polling acompanha as mensagens que o webhook perdeu. Sem perda, os dois modos terminaram com 0% de erro, ou seja, o fallback não atrapalha quando o webhook funciona. **H0 foi rejeitada e H1 foi confirmada.**
2. **Ordem e idempotência.** Com atraso aleatório de até 0,6 s, de 1 a 16 callbacks por cenário chegaram fora de ordem e foram ignorados pela máquina de estados só para frente. No teste dirigido, um "sent" atrasado não desfez um "delivered". Os dois caminhos escrevem no mesmo upsert e convergem sem coordenação, como o artigo afirma.
3. **Segurança.** O endpoint recusou webhook com assinatura falsa (403) e de outra conta (400), e aceitou o válido (202).
4. **Falha no banco.** Com 30% das escritas falhando e 1 nova tentativa, só webhook terminou com 8 e 12 mensagens erradas; com o polling, 0. Isso mostra a limitação que o próprio artigo admite (retry seguido de descarte) e que o fallback a cobre.
5. **Monitoramento.** Com o polling desligado e 100% de perda, o monitor gerou alertas depois do intervalo + tolerância, como descrito no artigo.

## Dados utilizados

Execução 1 (2 repetições; dados da 2ª) e execução 2 (Windows + Docker): 8 cenários do E1 com 100 mensagens cada, mais os testes E2 a E5. Arquivos `e1_staleness.csv`, `results.json` e `RESULTADOS.md` em [`execucoes/`](execucoes/), e os gráficos em [`docs/img/`](../docs/img/).
