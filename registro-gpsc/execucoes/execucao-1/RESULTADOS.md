# Resultados do experimento

| Perda de webhooks | Arquitetura | Desatualizadas | Convergência | Regressões bloqueadas | Correções pelo polling |
|---|---|---|---|---|---|
| 0% | Só webhook | 0/100 (0.0%) | 0.51 s | 12 | 0 |
| 0% | Dois caminhos | 0/100 (0.0%) | 0.51 s | 11 | 0 |
| 10% | Só webhook | 10/100 (10.0%) | não convergiu | 11 | 0 |
| 10% | Dois caminhos | 0/100 (0.0%) | 1.02 s | 11 | 14 |
| 30% | Só webhook | 27/100 (27.0%) | não convergiu | 5 | 0 |
| 30% | Dois caminhos | 0/100 (0.0%) | 2.03 s | 11 | 36 |
| 50% | Só webhook | 44/100 (44.0%) | não convergiu | 2 | 0 |
| 50% | Dois caminhos | 0/100 (0.0%) | 2.03 s | 1 | 46 |

**E2 Segurança:** {'forjado': 403, 'conta_errada': 400, 'valido': 202}

**E3 Fora de ordem:** {'antes': 'delivered', 'callback_atrasado': 'sent', 'depois': 'delivered', 'regrediu': False}

**E4 Falha no banco (30%, 1 retry):** só webhook: 37 eventos descartados, 8 desatualizadas; dois caminhos: 28 eventos descartados, 0 desatualizadas

**E5 Monitoramento:** {'alertas': 3, 'exemplo': 'ALERTA: 11s sem sincronizar status (10 mensagens pendentes)'}
