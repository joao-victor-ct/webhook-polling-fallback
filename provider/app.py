"""
Provedor de mensagens SIMULADO (papel da Twilio no artigo).

- POST /api/messages            cria uma mensagem e devolve o "sid"
- GET  /api/messages/<sid>      API de status (usada pelo caminho de polling)
- Para cada mudança de status, dispara um WEBHOOK (HTTP POST) assinado com HMAC-SHA256
  para a URL configurada em WEBHOOK_URL.

Injeção de falhas (para o experimento):
- drop_rate : probabilidade de um webhook simplesmente NÃO ser entregue (perda na rede,
              endpoint fora do ar, retries esgotados...)
- jitter    : atraso aleatório extra em cada webhook -> faz os webhooks chegarem FORA DE ORDEM
"""
import base64
import hashlib
import hmac
import os
import random
import threading
import time
import uuid

import requests
from flask import Flask, jsonify, request

ACCOUNT_SID = os.getenv("ACCOUNT_SID", "AC-redes-convergentes")
AUTH_TOKEN = os.getenv("AUTH_TOKEN", "segredo-compartilhado")
WEBHOOK_URL = os.getenv("WEBHOOK_URL", "http://crm:5000/webhook/status")

app = Flask(__name__)
lock = threading.Lock()
messages = {}  # sid -> dict(status=..., to=..., body=...)
config = {
    "drop_rate": float(os.getenv("DROP_RATE", "0")),
    "jitter": float(os.getenv("JITTER", "0.6")),
}
stats = {"webhooks_sent": 0, "webhooks_dropped": 0, "webhooks_failed": 0}


def sign(url: str, params: dict) -> str:
    """Assinatura no estilo Twilio: HMAC-SHA256(URL + chaves/valores ordenados), em base64."""
    data = url + "".join(f"{k}{params[k]}" for k in sorted(params))
    digest = hmac.new(AUTH_TOKEN.encode(), data.encode(), hashlib.sha256).digest()
    return base64.b64encode(digest).decode()


def fire_webhook(sid: str, status: str):
    """Envia o callback de status. Pode ser descartado (drop) ou atrasado (jitter)."""
    if random.random() < config["drop_rate"]:
        with lock:
            stats["webhooks_dropped"] += 1
        return
    time.sleep(random.uniform(0, config["jitter"]))
    m = messages[sid]
    params = {
        "AccountSid": ACCOUNT_SID,
        "MessageSid": sid,
        "MessageStatus": status,
        "To": m["to"],
        "From": "+5583000000000",
        "Body": m["body"],
        "ErrorCode": "30003" if status in ("undelivered", "failed") else "",
    }
    headers = {"X-Provider-Signature": sign(WEBHOOK_URL, params)}
    try:
        requests.post(WEBHOOK_URL, data=params, headers=headers, timeout=5)
        with lock:
            stats["webhooks_sent"] += 1
    except requests.RequestException:
        with lock:
            stats["webhooks_failed"] += 1


def lifecycle(sid: str):
    """queued -> sending -> sent -> (delivered | undelivered | failed)"""
    final = random.choices(["delivered", "undelivered", "failed"], [0.85, 0.10, 0.05])[0]
    for status, (a, b) in [("sending", (0.2, 0.5)), ("sent", (0.3, 0.8)), (final, (0.5, 1.5))]:
        time.sleep(random.uniform(a, b))
        with lock:
            messages[sid]["status"] = status
        threading.Thread(target=fire_webhook, args=(sid, status), daemon=True).start()


@app.post("/api/messages")
def create_message():
    data = request.get_json(force=True)
    sid = "SM" + uuid.uuid4().hex[:24]
    with lock:
        messages[sid] = {"status": "queued", "to": data.get("to", ""), "body": data.get("body", "")}
    threading.Thread(target=fire_webhook, args=(sid, "queued"), daemon=True).start()
    threading.Thread(target=lifecycle, args=(sid,), daemon=True).start()
    return jsonify({"sid": sid, "status": "queued"}), 201


@app.get("/api/messages/<sid>")
def get_message(sid):
    m = messages.get(sid)
    if not m:
        return jsonify({"error": "not found"}), 404
    return jsonify({"sid": sid, "status": m["status"]})


# ---------- rotas de apoio ao experimento ----------
@app.get("/admin/truth")
def truth():
    with lock:
        return jsonify({sid: m["status"] for sid, m in messages.items()})


@app.get("/admin/pending")
def pending():
    with lock:
        n = sum(1 for m in messages.values() if m["status"] in ("queued", "sending", "sent"))
    return jsonify({"pending": n})


@app.post("/admin/config")
def set_config():
    config.update({k: float(v) for k, v in request.get_json(force=True).items() if k in config})
    return jsonify(config)


@app.post("/admin/reset")
def reset():
    with lock:
        messages.clear()
        for k in stats:
            stats[k] = 0
    return jsonify({"ok": True})


@app.get("/admin/stats")
def get_stats():
    return jsonify({**stats, **config})


if __name__ == "__main__":
    app.run(host="0.0.0.0", port=int(os.getenv("PORT", "5001")), threaded=True)
