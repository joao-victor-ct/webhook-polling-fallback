"""
Experimento de reprodução + avaliação (o artigo original NÃO traz experimentos;
este script é a contribuição/diferencial da reprodução).

Cenários:
  E1  Webhook-only x Dois caminhos, com perda de webhooks de 0%, 10%, 30% e 50%
  E2  Segurança: webhook forjado (assinatura errada) e conta errada
  E3  Fora de ordem: callback "sent" atrasado chegando depois de "delivered"
  E4  Falha transitória no banco (retry limitado -> descarte) com e sem polling
  E5  Monitoramento: sem polling e 100% de perda -> alerta de sincronização

Saídas em ./results: results.json, e1_staleness.csv, e1_stale.png, e1_convergence.png, RESULTADOS.md
"""
import base64
import csv
import hashlib
import hmac
import json
import os
import sys
import time
from concurrent.futures import ThreadPoolExecutor

import requests

CRM = os.getenv("CRM_URL", "http://localhost:5000")
PROVIDER = os.getenv("PROVIDER_URL", "http://localhost:5001")
N = int(os.getenv("N_MESSAGES", "100"))
OBS = float(os.getenv("OBS_SECONDS", "12"))
OUT = os.getenv("OUT_DIR", os.path.join(os.path.dirname(os.path.abspath(__file__)), "results"))
PUBLIC_WEBHOOK_URL = os.getenv("PUBLIC_WEBHOOK_URL", "http://crm:5000/webhook/status")
AUTH_TOKEN = os.getenv("AUTH_TOKEN", "segredo-compartilhado")
ACCOUNT_SID = os.getenv("ACCOUNT_SID", "AC-redes-convergentes")
os.makedirs(OUT, exist_ok=True)


def log(*a):
    print(*a, flush=True)


def post(url, **kw):
    return requests.post(url, timeout=10, **kw)


def reset(crm_cfg=None, prov_cfg=None):
    post(f"{PROVIDER}/admin/reset")
    post(f"{CRM}/admin/reset")
    post(f"{CRM}/admin/config", json={"polling_enabled": True, "db_fail_rate": 0, "suppress_alerts": False,
                                      **(crm_cfg or {})})
    post(f"{PROVIDER}/admin/config", json={"drop_rate": 0, "jitter": 0.6, **(prov_cfg or {})})
    time.sleep(0.5)


def send_batch(n):
    with ThreadPoolExecutor(10) as ex:
        list(ex.map(lambda i: post(f"{CRM}/send", json={"to": f"+55839{i:08d}", "body": f"msg {i}"}), range(n)))


def wait_provider_done(timeout=30):
    t = time.time()
    while time.time() - t < timeout:
        if requests.get(f"{PROVIDER}/admin/pending").json()["pending"] == 0:
            return
        time.sleep(0.2)


def stale_count():
    truth = requests.get(f"{PROVIDER}/admin/truth").json()
    crm = {m["message_sid"]: m["status"] for m in requests.get(f"{CRM}/messages").json()}
    return sum(1 for sid, st in truth.items() if crm.get(sid) != st), len(truth)


def metrics():
    return requests.get(f"{CRM}/metrics").json()


def scenario(drop, polling, n=N, extra_crm=None):
    reset({"polling_enabled": polling, **(extra_crm or {})}, {"drop_rate": drop})
    send_batch(n)
    wait_provider_done()
    t0 = time.time()
    curve, conv = [], None
    while time.time() - t0 < OBS:
        s, tot = stale_count()
        el = round(time.time() - t0, 2)
        curve.append((el, s))
        if s == 0 and conv is None:
            conv = el
            if polling:  # já convergiu; uma amostra extra basta
                break
        time.sleep(0.5)
    s, tot = stale_count()
    m = metrics()
    ps = requests.get(f"{PROVIDER}/admin/stats").json()
    return {"drop_rate": drop, "polling": polling, "n": tot, "stale_final": s,
            "stale_pct": round(100 * s / tot, 1), "convergence_s": conv, "curve": curve,
            "webhooks_dropped": ps["webhooks_dropped"], "webhooks_sent": ps["webhooks_sent"],
            "crm_metrics": m["metrics"]}


def sign(params):
    data = PUBLIC_WEBHOOK_URL + "".join(f"{k}{params[k]}" for k in sorted(params))
    return base64.b64encode(hmac.new(AUTH_TOKEN.encode(), data.encode(), hashlib.sha256).digest()).decode()


def main():
    results = {}

    # ---------------- E1
    log("== E1: webhook-only x dois caminhos ==")
    e1 = []
    for drop in (0.0, 0.1, 0.3, 0.5):
        for polling in (False, True):
            res = scenario(drop, polling)
            e1.append(res)
            log(f"  perda={int(drop*100):>2}%  {'dois caminhos' if polling else 'webhook-only '}"
                f"  desatualizadas={res['stale_final']:>3}/{res['n']} ({res['stale_pct']}%)"
                f"  convergência={str(res['convergence_s'])+'s' if res['convergence_s'] is not None else 'não convergiu'}"
                f"  regressões bloqueadas="
                f"{res['crm_metrics'].get('events_ignored_regression', 0)}")
    results["E1"] = e1

    # ---------------- E2
    log("== E2: segurança ==")
    reset()
    params = {"AccountSid": ACCOUNT_SID, "MessageSid": "SMforjado", "MessageStatus": "delivered"}
    forged = post(f"{CRM}/webhook/status", data=params, headers={"X-Provider-Signature": "assinatura-falsa"})
    wrong = post(f"{CRM}/webhook/status", data={**params, "AccountSid": "AC-outra-conta"},
                 headers={"X-Provider-Signature": sign({**params, "AccountSid": "AC-outra-conta"})})
    good = post(f"{CRM}/webhook/status", data=params, headers={"X-Provider-Signature": sign(params)})
    results["E2"] = {"forjado": forged.status_code, "conta_errada": wrong.status_code, "valido": good.status_code}
    log("  ", results["E2"])

    # ---------------- E3
    log("== E3: callback fora de ordem ==")
    reset({"polling_enabled": False}, {"drop_rate": 0})
    sid = post(f"{CRM}/send", json={"to": "+5583999999999", "body": "teste ordem"}).json()["sid"]
    wait_provider_done()
    time.sleep(1.5)
    before = {m["message_sid"]: m["status"] for m in requests.get(f"{CRM}/messages").json()}[sid]
    late = {"AccountSid": ACCOUNT_SID, "MessageSid": sid, "MessageStatus": "sent"}
    post(f"{CRM}/webhook/status", data=late, headers={"X-Provider-Signature": sign(late)})
    time.sleep(0.5)
    after = {m["message_sid"]: m["status"] for m in requests.get(f"{CRM}/messages").json()}[sid]
    results["E3"] = {"antes": before, "callback_atrasado": "sent", "depois": after, "regrediu": before != after}
    log("  ", results["E3"])

    # ---------------- E4
    log("== E4: falha transitória no banco (30%) ==")
    e4 = []
    for polling in (False, True):
        res = scenario(0.0, polling, extra_crm={"db_fail_rate": 0.3, "max_retries": 1})
        res.pop("curve")
        e4.append(res)
        cm = res["crm_metrics"]
        log(f"  {'dois caminhos' if polling else 'webhook-only '}  retries={cm.get('events_retried',0)}"
            f"  descartados={cm.get('events_discarded',0)}  desatualizadas={res['stale_final']}")
    results["E4"] = e4

    # ---------------- E5
    log("== E5: monitoramento ==")
    reset({"polling_enabled": False, "grace": 4, "monitor_interval": 2, "poll_interval": 3},
          {"drop_rate": 1.0})
    send_batch(10)
    time.sleep(12)
    m = metrics()
    results["E5"] = {"alertas": m["metrics"].get("alerts", 0), "exemplo": (m["alerts"] or [{}])[-1].get("msg")}
    log("  ", results["E5"])
    post(f"{CRM}/admin/config", json={"grace": 10, "monitor_interval": 5})

    reset()
    save(results)


def save(results):
    with open(os.path.join(OUT, "results.json"), "w") as f:
        json.dump(results, f, indent=2, ensure_ascii=False)
    with open(os.path.join(OUT, "e1_staleness.csv"), "w", newline="") as f:
        w = csv.writer(f)
        w.writerow(["perda_webhook_%", "arquitetura", "mensagens", "desatualizadas", "desatualizadas_%",
                    "convergencia_s", "regressoes_bloqueadas", "atualizacoes_por_polling"])
        for r in results["E1"]:
            w.writerow([int(r["drop_rate"] * 100), "dois caminhos" if r["polling"] else "webhook-only", r["n"],
                        r["stale_final"], r["stale_pct"], r["convergence_s"] if r["convergence_s"] is not None else "",
                        r["crm_metrics"].get("events_ignored_regression", 0), r["crm_metrics"].get("poll_updates", 0)])
    plots(results)
    write_md(results)
    log(f"Resultados salvos em {OUT}")


def plots(results):
    try:
        import matplotlib
        matplotlib.use("Agg")
        import matplotlib.pyplot as plt
    except ImportError:
        log("matplotlib não instalado; gráficos não gerados")
        return
    e1 = results["E1"]
    drops = sorted({r["drop_rate"] for r in e1})
    wo = [next(r["stale_pct"] for r in e1 if r["drop_rate"] == d and not r["polling"]) for d in drops]
    tp = [next(r["stale_pct"] for r in e1 if r["drop_rate"] == d and r["polling"]) for d in drops]
    x = range(len(drops))
    fig, ax = plt.subplots(figsize=(7, 4))
    ax.bar([i - 0.2 for i in x], wo, 0.4, label="Só webhook", color="#c0504d")
    ax.bar([i + 0.2 for i in x], tp, 0.4, label="Dois caminhos (webhook + polling)", color="#2e75b6")
    ax.set_xticks(list(x), [f"{int(d*100)}%" for d in drops])
    ax.set_xlabel("Webhooks perdidos (injeção de falha)")
    ax.set_ylabel("Mensagens com status desatualizado (%)")
    ax.set_title("Status final no CRM vs. status real no provedor")
    for i, v in zip(x, wo):
        ax.text(i - 0.2, v + 0.5, f"{v:g}", ha="center", fontsize=8)
    for i, v in zip(x, tp):
        ax.text(i + 0.2, v + 0.5, f"{v:g}", ha="center", fontsize=8)
    ax.legend(frameon=False)
    ax.spines[["top", "right"]].set_visible(False)
    fig.tight_layout()
    fig.savefig(os.path.join(OUT, "e1_stale.png"), dpi=150)

    fig, ax = plt.subplots(figsize=(7, 4))
    for r in e1:
        if r["drop_rate"] in (0.3,):
            xs, ys = zip(*r["curve"])
            ax.plot(xs, ys, marker="o", ms=3,
                    label=("Dois caminhos" if r["polling"] else "Só webhook") + " (30% de perda)",
                    color="#2e75b6" if r["polling"] else "#c0504d")
    ax.set_xlabel("Segundos após o provedor finalizar todas as mensagens")
    ax.set_ylabel("Mensagens desatualizadas no CRM")
    ax.set_title("Convergência ao longo do tempo")
    ax.legend(frameon=False)
    ax.spines[["top", "right"]].set_visible(False)
    fig.tight_layout()
    fig.savefig(os.path.join(OUT, "e1_convergence.png"), dpi=150)


def write_md(results):
    lines = ["# Resultados do experimento\n",
             "| Perda de webhooks | Arquitetura | Desatualizadas | Convergência | Regressões bloqueadas | Correções pelo polling |",
             "|---|---|---|---|---|---|"]
    for r in results["E1"]:
        lines.append(f"| {int(r['drop_rate']*100)}% | {'Dois caminhos' if r['polling'] else 'Só webhook'} | "
                     f"{r['stale_final']}/{r['n']} ({r['stale_pct']}%) | "
                     f"{str(r['convergence_s'])+' s' if r['convergence_s'] is not None else 'não convergiu'} | "
                     f"{r['crm_metrics'].get('events_ignored_regression',0)} | {r['crm_metrics'].get('poll_updates',0)} |")
    lines += ["", f"**E2 Segurança:** {results['E2']}", "",
              f"**E3 Fora de ordem:** {results['E3']}", "",
              "**E4 Falha no banco (30%, 1 retry):** " + "; ".join(
                  f"{'dois caminhos' if r['polling'] else 'só webhook'}: {r['crm_metrics'].get('events_discarded',0)} eventos descartados, "
                  f"{r['stale_final']} desatualizadas" for r in results["E4"]), "",
              f"**E5 Monitoramento:** {results['E5']}"]
    with open(os.path.join(OUT, "RESULTADOS.md"), "w") as f:
        f.write("\n".join(lines) + "\n")


if __name__ == "__main__":
    try:
        requests.get(f"{CRM}/metrics", timeout=3)
    except requests.RequestException:
        sys.exit(f"CRM não responde em {CRM}. Suba o ambiente com: docker compose up -d --build")
    main()
