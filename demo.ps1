# Demonstração ao vivo (versão PowerShell do demo.sh)
# Rode depois de: docker compose up -d --build
# Aperte ENTER para avançar cada passo.

$CRM  = "http://localhost:5000"
$PROV = "http://localhost:5001"

function Pausa($texto) { Write-Host ""; Read-Host ">>> $texto [ENTER]" | Out-Null }
function PostJson($url, $obj) {
    Invoke-RestMethod -Method Post -Uri $url -ContentType "application/json" -Body ($obj | ConvertTo-Json -Compress)
}
function Mostrar($obj) { $obj | ConvertTo-Json -Depth 5 }

Pausa "1) Enviar uma mensagem pelo CRM"
Mostrar (PostJson "$CRM/send" @{ to = "+5583999990000"; body = "Ola, turma!" })
Start-Sleep -Seconds 3

Pausa "2) Ver o status no CRM (deve estar delivered/undelivered/failed, atualizado via webhook)"
Invoke-RestMethod "$CRM/messages" | Select-Object -First 1 | Format-List message_sid, status, source, body

Pausa "3) Ataque: webhook FORJADO sem assinatura valida (esperado: 403)"
try {
    Invoke-WebRequest -UseBasicParsing -Method Post -Uri "$CRM/webhook/status" `
        -Headers @{ "X-Provider-Signature" = "assinatura-falsa" } `
        -Body @{ AccountSid = "AC-redes-convergentes"; MessageSid = "SMfalso"; MessageStatus = "delivered" } | Out-Null
    Write-Host "HTTP 2xx (inesperado!)"
} catch {
    Write-Host ("HTTP " + [int]$_.Exception.Response.StatusCode) -ForegroundColor Yellow
}

Pausa "4) Desligar o polling e fazer o provedor PERDER 100% dos webhooks"
Mostrar (PostJson "$CRM/admin/config"  @{ polling_enabled = $false })
Mostrar (PostJson "$PROV/admin/config" @{ drop_rate = 1 })
Mostrar (PostJson "$CRM/send" @{ to = "+5583999990001"; body = "vai se perder" })
Start-Sleep -Seconds 4

Pausa "5) Status no CRM ficou PRESO em queued (o provedor ja entregou!)"
Invoke-RestMethod "$CRM/messages" | Select-Object -First 1 | Format-List message_sid, status, source, body

Pausa "6) Ligar o polling de fallback e esperar ~6 segundos"
Mostrar (PostJson "$CRM/admin/config" @{ polling_enabled = $true })
Start-Sleep -Seconds 6
Invoke-RestMethod "$CRM/messages" | Select-Object -First 1 | Format-List message_sid, status, source, body
Write-Host 'Repare em source = poll: quem corrigiu foi o caminho de fallback.' -ForegroundColor Green

Pausa "7) Metricas do CRM"
(Invoke-RestMethod "$CRM/metrics").metrics | Format-List

PostJson "$PROV/admin/config" @{ drop_rate = 0 } | Out-Null
Write-Host ""; Write-Host "Fim da demo."
