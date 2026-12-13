"""
"CRM" receptor - implementa a arquitetura de DOIS CAMINHOS do artigo
(Gupta, 2026, arXiv:2607.15529):

  CAMINHO PRIMÁRIO (tempo real)
    [1] Webhook endpoint  POST /webhook/status
          - valida AccountSid, token configurado e assinatura HMAC  (400 / 403)
          - publica um "status event" no canal de eventos (Redis) e responde 202
    [2] Canal de eventos   lista Redis "status_events"
    [3] Handler            consome o evento, filtra conta, aplica a máquina de estados
                           "só para frente" e faz UPSERT idempotente pela chave MessageSid.
                           Falha transitória -> retry limitado -> descarta (dead-letter)

  CAMINHO DE FALLBACK
    [4] Polling scheduler  se auto-reagenda a cada POLL_INTERVAL; busca registros
                           ainda em queued/sending/sent há mais que POLL_WINDOW e
                           consulta a API de status do provedor. Escreve DIRETO
                           (sem passar pelo canal de eventos), com o mesmo upsert.
    [5] Monitoring job     compara agora com o "last successful sync"; se passar de
                           POLL_INTERVAL + GRACE, gera um ALERTA (pode ser suprimido).
"""
import base64
import hashlib
import hmac
import json
import os
import random
import sqlite3
import threading
import time

import redis
import requests
from flask import Flask, jsonify, request

ACCOUNT_SID = os.getenv("ACCOUNT_SID", "AC-redes-convergentes")
AUTH_TOKEN = os.getenv("AUTH_TOKEN", "segredo-compartilhado")
PUBLIC_WEBHOOK_URL = os.getenv("PUBLIC_WEBHOOK_URL", "http://crm:5000/webhook/status")
PROVIDER_URL = os.getenv("PROVIDER_URL", "http://provider:5001")
REDIS_HOST = os.getenv("REDIS_HOST", "redis")
DB_PATH = os.getenv("DB_PATH", "/data/crm.db")

# No artigo: polling de 3 a 5 min e janela de tolerância de 10 a 15 min.
# Aqui tudo é escalado para SEGUNDOS para o experimento caber em poucos minutos.
config = {
    "polling_enabled": os.getenv("POLLING_ENABLED", "1") == "1",
    "poll_interval": float(os.getenv("POLL_INTERVAL", "3")),
    "poll_window": float(os.getenv("POLL_WINDOW", "3")),
    "grace": float(os.getenv("GRACE", "10")),
    "monitor_interval": float(os.getenv("MONITOR_INTERVAL", "5")),
    "suppress_alerts": os.getenv("SUPPRESS_ALERTS", "0") == "1",
    "db_fail_rate": float(os.getenv("DB_FAIL_RATE", "0")),  # falha transitória simulada
    "max_retries": int(os.getenv("MAX_RETRIES", "3")),
}

# Máquina de estados "só para frente": um status só substitui outro de rank MENOR.
RANK = {"queued": 0, "sending": 1, "sent": 2, "delivered": 3, "undelivered": 3, "failed": 3}
TRANSITIONAL = ("queued", "sending", "sent")

app = Flask(__name__)
r = redis.Redis(host=REDIS_HOST, decode_responses=True)
db_lock = threading.Lock()
metrics_lock = threading.Lock()
metrics = {}
alerts = []


def bump(key, n=1):
    with metrics_lock:
        metrics[key] = metrics.get(key, 0) + n


def db():
    conn = sqlite3.connect(DB_PATH, check_same_thread=False)
    conn.row_factory = sqlite3.Row
    return conn


def init_db():
    os.makedirs(os.path.dirname(DB_PATH) or ".", exist_ok=True)
    with db_lock, db() as c:
        c.executescript(
            """
            CREATE TABLE IF NOT EXISTS messages(
                message_sid TEXT PRIMARY KEY,   -- "external ID" do provedor
                to_number   TEXT,
                body        TEXT,
                status      TEXT NOT NULL,
                source      TEXT,               -- quem escreveu por último: webhook | poll | send
                created_at  REAL,
                updated_at  REAL
            );
            CREATE TABLE IF NOT EXISTS sync_state(
                id INTEGER PRIMARY KEY CHECK (id = 1),
                last_successful_sync REAL
            );
            INSERT OR IGNORE INTO sync_state(id, last_successful_sync) VALUES (1, strftime('%s','now'));
            """
        )


def upsert_status(sid: str, new_status: str, source: str) -> str:
    """UPSERT idempotente pela chave MessageSid + máquina de estados só para frente.
    Retorna: 'updated' | 'ignored_duplicate' | 'ignored_regression' | 'unknown'."""
    if new_status not in RANK:
        return "unknown"
    with db_lock, db() as c:
        row = c.execute("SELECT status FROM messages WHERE message_sid=?", (sid,)).fetchone()
        now = time.time()
        if row is None:
            c.execute(
                "INSERT INTO messages(message_sid,status,source,created_at,updated_at) VALUES (?,?,?,?,?)",
                (sid, new_status, source, now, now),
            )
        elif new_status == row["status"]:
            return "ignored_duplicate"   # mesmo status de novo (idempotência)
        elif RANK[new_status] <= RANK[row["status"]]:
            return "ignored_regression"  # callback atrasado/fora de ordem: NÃO regride
        else:
            c.execute(
                "UPDATE messages SET status=?, source=?, updated_at=? WHERE message_sid=?",
                (new_status, source, now, sid),
            )
        c.execute("UPDATE sync_state SET last_successful_sync=? WHERE id=1", (now,))
    return "updated"


# ------------------------------------------------------------------ [1] Webhook endpoint
def valid_signature(url: str, params: dict, signature: str) -> bool:
    data = url + "".join(f"{k}{params[k]}" for k in sorted(params))
    expected = base64.b64encode(hmac.new(AUTH_TOKEN.encode(), data.encode(), hashlib.sha256).digest()).decode()
    return hmac.compare_digest(expected, signature or "")


@app.post("/webhook/status")
def webhook_status():
    params = request.form.to_dict()
    bump("webhooks_received")
    if params.get("AccountSid") != ACCOUNT_SID or not AUTH_TOKEN:
        bump("webhooks_rejected_400")
        return "conta inválida", 400
    if not valid_signature(PUBLIC_WEBHOOK_URL, params, request.headers.get("X-Provider-Signature")):
        bump("webhooks_rejected_403")
        return "assinatura inválida", 403
    event = {
        "account": params["AccountSid"],
        "sid": params["MessageSid"],
        "status": params["MessageStatus"],
        "error": params.get("ErrorCode", ""),
        "attempt": 0,
    }
    r.lpush("status_events", json.dumps(event))  # [2] publica no canal de eventos
    return "", 202  # responde ANTES de qualquer escrita no banco


# ------------------------------------------------------------------ [3] Handler do evento
def event_handler():
    while True:
        _, raw = r.brpop("status_events")
        ev = json.loads(raw)
        if ev["account"] != ACCOUNT_SID:
            continue
        try:
            if random.random() < config["db_fail_rate"]:
                raise RuntimeError("falha transitória simulada no banco")
            res = upsert_status(ev["sid"], ev["status"], "webhook")
            bump("events_" + res)
        except Exception:
            ev["attempt"] += 1
            if ev["attempt"] <= config["max_retries"]:
                bump("events_retried")
                r.lpush("status_events", json.dumps(ev))
            else:
                bump("events_discarded")
                r.lpush("dead_letter", json.dumps(ev))  # registrado e descartado


# ------------------------------------------------------------------ [4] Polling scheduler
_poll_timer = None
_poll_guard = threading.Lock()


def reconcile_once():
    cutoff = time.time() - config["poll_window"]
    with db_lock, db() as c:
        rows = c.execute(
            f"SELECT message_sid FROM messages WHERE status IN ({','.join('?'*len(TRANSITIONAL))}) AND created_at < ?",
            (*TRANSITIONAL, cutoff),
        ).fetchall()
    bump("poll_runs")
    for row in rows:
        try:
            resp = requests.get(f"{PROVIDER_URL}/api/messages/{row['message_sid']}", timeout=5).json()
            bump("poll_api_calls")
            if upsert_status(row["message_sid"], resp["status"], "poll") == "updated":
                bump("poll_updates")
        except requests.RequestException:
            bump("poll_errors")


def schedule_poll():
    """Auto-reagendamento: executa, cancela o próprio gatilho e agenda o próximo.
    O guard impede dois agendamentos simultâneos (duplicatas)."""
    global _poll_timer
    with _poll_guard:
        if _poll_timer is not None:
            _poll_timer.cancel()
        _poll_timer = threading.Timer(config["poll_interval"], _poll_tick)
        _poll_timer.daemon = True
        _poll_timer.start()


def _poll_tick():
    if config["polling_enabled"]:
        reconcile_once()
    schedule_poll()


# ------------------------------------------------------------------ [5] Monitoring job
def monitor():
    while True:
        time.sleep(config["monitor_interval"])
        with db_lock, db() as c:
            last = c.execute("SELECT last_successful_sync FROM sync_state WHERE id=1").fetchone()[0]
            pending = c.execute(
                f"SELECT COUNT(*) FROM messages WHERE status IN ({','.join('?'*len(TRANSITIONAL))})", TRANSITIONAL
            ).fetchone()[0]
        gap = time.time() - last
        if pending and gap > config["poll_interval"] + config["grace"] and not config["suppress_alerts"]:
            msg = f"ALERTA: {gap:.0f}s sem sincronizar status ({pending} mensagens pendentes)"
            alerts.append({"ts": time.time(), "msg": msg})
            bump("alerts")
            print(msg, flush=True)


# ------------------------------------------------------------------ API do CRM
@app.post("/send")
def send():
    """Cria a mensagem no provedor e o registro local (status queued)."""
    data = request.get_json(force=True)
    resp = requests.post(f"{PROVIDER_URL}/api/messages", json=data, timeout=5).json()
    with db_lock, db() as c:
        now = time.time()
        c.execute(
            "INSERT OR IGNORE INTO messages(message_sid,to_number,body,status,source,created_at,updated_at) VALUES (?,?,?,?,?,?,?)",
            (resp["sid"], data.get("to"), data.get("body"), "queued", "send", now, now),
        )
    return jsonify(resp), 201


@app.get("/messages")
def list_messages():
    with db_lock, db() as c:
        rows = [dict(x) for x in c.execute("SELECT * FROM messages ORDER BY created_at DESC")]
    return jsonify(rows)


@app.get("/metrics")
def get_metrics():
    with metrics_lock:
        m = dict(metrics)
    return jsonify({"metrics": m, "config": config, "alerts": alerts[-10:],
                    "queue": r.llen("status_events"), "dead_letter": r.llen("dead_letter")})


@app.post("/admin/config")
def set_config():
    for k, v in request.get_json(force=True).items():
        if k in config:
            config[k] = type(config[k])(v)
    return jsonify(config)


@app.post("/admin/reset")
def reset():
    with db_lock, db() as c:
        c.execute("DELETE FROM messages")
        c.execute("UPDATE sync_state SET last_successful_sync=?", (time.time(),))
    r.delete("status_events", "dead_letter")
    with metrics_lock:
        metrics.clear()
    alerts.clear()
    return jsonify({"ok": True})


init_db()
threading.Thread(target=event_handler, daemon=True).start()
threading.Thread(target=monitor, daemon=True).start()
schedule_poll()

if __name__ == "__main__":
    app.run(host="0.0.0.0", port=int(os.getenv("PORT", "5000")), threaded=True)
