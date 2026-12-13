# Resultados do experimento – execução 2 (Windows + Docker Desktop)

| Perda de webhooks | Arquitetura | Desatualizadas | Convergência | Regressões bloqueadas | Correções pelo polling |
|---|---|---|---|---|---|
| 0% | Só webhook | 0/100 (0.0%) | 2.67 s | 8 | 0 |
| 0% | Dois caminhos | 0/100 (0.0%) | 1.58 s | 16 | 14 |
| 10% | Só webhook | 6/100 (6.0%) | não convergiu | 16 | 0 |
| 10% | Dois caminhos | 0/100 (0.0%) | 1.58 s | 10 | 25 |
| 30% | Só webhook | 30/100 (30.0%) | não convergiu | 10 | 0 |
| 30% | Dois caminhos | 0/100 (0.0%) | 2.6 s | 7 | 27 |
| 50% | Só webhook | 49/100 (49.0%) | não convergiu | 3 | 0 |
| 50% | Dois caminhos | 0/100 (0.0%) | 4.14 s | 2 | 44 |

**E2 Segurança:** {'forjado': 403, 'conta_errada': 400, 'valido': 202}

**E3 Fora de ordem:** {'antes': 'delivered', 'callback_atrasado': 'sent', 'depois': 'delivered', 'regrediu': False}

**E4 Falha no banco (30%, 1 retry):** só webhook: 35 eventos descartados, 12 desatualizadas; dois caminhos: 44 eventos descartados, 0 desatualizadas

**E5 Monitoramento:** {'alertas': 2, 'exemplo': 'ALERTA: 11s sem sincronizar status (10 mensagens pendentes)'}
