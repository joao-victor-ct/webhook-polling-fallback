#!/usr/bin/env bash
# Roteiro de comandos para a DEMONSTRAÇÃO AO VIVO / VÍDEO.
# Rode depois de: docker compose up -d --build
# Aperte ENTER para avançar cada passo.
set -e
CRM=http://localhost:5000
PROV=http://localhost:5001
pausa(){ echo; read -rp ">>> $1 [ENTER]"; }

pausa "1) Enviar uma mensagem pelo CRM"
curl -s -X POST $CRM/send -H 'Content-Type: application/json' -d '{"to":"+5583999990000","body":"Olá, turma!"}'; echo
sleep 3
pausa "2) Ver o status no CRM (deve estar delivered/undelivered/failed, atualizado via webhook)"
curl -s $CRM/messages | python3 -m json.tool | head -20

pausa "3) Ataque: webhook FORJADO sem assinatura válida (esperado: 403)"
curl -s -o /dev/null -w "HTTP %{http_code}\n" -X POST $CRM/webhook/status \
  -d AccountSid=AC-redes-convergentes -d MessageSid=SMfalso -d MessageStatus=delivered \
  -H 'X-Provider-Signature: assinatura-falsa'

pausa "4) Desligar o polling e fazer o provedor PERDER 100% dos webhooks"
curl -s -X POST $CRM/admin/config  -H 'Content-Type: application/json' -d '{"polling_enabled": false}'; echo
curl -s -X POST $PROV/admin/config -H 'Content-Type: application/json' -d '{"drop_rate": 1}'; echo
curl -s -X POST $CRM/send -H 'Content-Type: application/json' -d '{"to":"+5583999990001","body":"vai se perder"}'; echo
sleep 4
pausa "5) Status no CRM ficou PRESO em queued (provedor já entregou!)"
curl -s $CRM/messages | python3 -m json.tool | head -10

pausa "6) Ligar o polling de fallback e esperar ~5 segundos"
curl -s -X POST $CRM/admin/config -H 'Content-Type: application/json' -d '{"polling_enabled": true}'; echo
sleep 6
curl -s $CRM/messages | python3 -m json.tool | head -10
echo "Repare no campo \"source\": \"poll\" -> quem corrigiu foi o caminho de fallback."

pausa "7) Métricas do CRM"
curl -s $CRM/metrics | python3 -m json.tool

curl -s -X POST $PROV/admin/config -H 'Content-Type: application/json' -d '{"drop_rate": 0}' >/dev/null
echo; echo "Fim da demo."
