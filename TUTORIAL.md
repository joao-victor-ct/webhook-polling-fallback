# Roteiro de execução – Webhook + Polling de Fallback

Projeto Avançado de Redes Convergentes · João Victor Coelho Trigueiro<br>
[← Voltar ao README](README.md)

**Escolha o seu sistema:**

- 🐧 **[Passo a passo no Linux](#-passo-a-passo-no-linux)** (Ubuntu, Debian, Mint e afins)
- 🪟 **[Passo a passo no Windows (PowerShell)](#-passo-a-passo-no-windows-powershell)**

Depois: [resultado esperado](#-resultado-esperado) · [problemas comuns](#-problemas-comuns)

---

## O que este roteiro faz

Sobe os três containers do projeto, mostra a demonstração passo a passo e roda o experimento completo, que compara o "só webhook" com os "dois caminhos" (webhook + polling) sob perda de webhooks, desordem, ataque e falha no banco.

| Container | Porta | Função |
|---|---|---|
| `wh-redis` | interna | Fila de eventos de status |
| `wh-provider` | 5001 | Provedor de mensagens simulado (papel da Twilio) |
| `wh-crm` | 5000 | Receptor com os dois caminhos (webhook + polling) |

Tempo estimado: 10 a 15 minutos. A primeira subida baixa as imagens do Docker (cerca de 200 MB) e leva uns 2 minutos.

---

## 🐧 Passo a passo no Linux

Os comandos são para Ubuntu/Debian e derivados. Em outras distribuições, só a instalação (passo L1) muda.

### L1. Instalar os requisitos (uma vez só)

Verifique o que já existe:

```bash
docker --version
docker compose version      # precisa ser o Compose v2 ("docker compose", com espaço)
python3 --version           # 3.10 ou mais novo (só para o experimento)
git --version
```

Se faltar algo:

```bash
sudo apt update
sudo apt install -y docker.io docker-compose-v2 python3 python3-venv git curl
sudo systemctl enable --now docker
```

> Em outras distribuições, ou se o pacote `docker-compose-v2` não existir, instale o Docker Engine pelo guia oficial: https://docs.docker.com/engine/install/

**Permissão do Docker.** Se `docker ps` responder *permission denied*, há duas opções:

- usar `sudo` na frente de todos os comandos `docker` deste roteiro; **ou**
- adicionar seu usuário ao grupo `docker`:

  ```bash
  sudo usermod -aG docker $USER
  newgrp docker     # aplica no terminal atual
  ```

### L2. Baixar o projeto

```bash
cd ~
git clone https://github.com/joao-victor-ct/webhook-polling-fallback.git
cd webhook-polling-fallback
ls
```

Você deve ver: `docker-compose.yml`, `provider/`, `crm/`, `experiment/`, `demo.sh` e `demo.ps1`.

### L3. Liberar as portas 5000 e 5001

```bash
sudo ss -ltnp | grep -E ':(5000|5001) ' || echo "portas livres"
docker ps --format "table {{.Names}}\t{{.Ports}}"
```

Se houver **outros containers rodando**, pare-os temporariamente e guarde a lista para religar depois:

```bash
docker ps -q > ~/containers-pausados.txt
docker stop $(cat ~/containers-pausados.txt)
```

Se a porta estiver ocupada por um programa fora do Docker, feche esse programa ou troque a porta no `docker-compose.yml` (ex.: `"5050:5000"`) e use `CRM_URL=http://localhost:5050` no experimento.

### L4. Subir os containers

```bash
docker compose up -d --build
docker compose ps
```

Os três serviços (`wh-redis`, `wh-provider`, `wh-crm`) devem aparecer como **running**.

### L5. Teste rápido

```bash
curl -s -X POST localhost:5000/send -H 'Content-Type: application/json' -d '{"to":"+5583999990000","body":"oi"}'; echo
sleep 3
curl -s localhost:5000/messages | python3 -m json.tool
```

O status deve estar como `delivered`, `undelivered` ou `failed`, com `"source": "webhook"`. Isso mostra que o caminho principal funcionou.

### L6. Demonstração passo a passo

```bash
bash demo.sh
```

O script para a cada passo e espera **ENTER**. Ele envia uma mensagem, tenta um webhook forjado (403), desliga o polling, faz o provedor perder 100% dos webhooks, mostra a mensagem presa em `queued` e, ao religar o polling, mostra a correção com `"source": "poll"`.

### L7. Experimento completo (cerca de 3 minutos)

Use um ambiente virtual do Python (o Ubuntu/Debian recentes bloqueiam `pip install` fora dele):

```bash
python3 -m venv .venv
source .venv/bin/activate
pip install -r experiment/requirements.txt
python experiment/run_experiment.py
cat experiment/results/RESULTADOS.md
```

Os resultados ficam em `experiment/results/`: `RESULTADOS.md`, `e1_staleness.csv`, `results.json`, `e1_stale.png` e `e1_convergence.png`. Para abrir os gráficos: `xdg-open experiment/results/e1_stale.png`.

### L8. Encerrar

```bash
deactivate
docker compose down -v
docker start $(cat ~/containers-pausados.txt) 2>/dev/null; docker ps
```

O último comando só é necessário se você pausou outros containers no passo L3.

---

## 🪟 Passo a passo no Windows (PowerShell)

Use um **PowerShell comum** (não precisa ser administrador).

### W1. Instalar os requisitos (uma vez só)

| Item | Observação |
|---|---|
| [Docker Desktop](https://www.docker.com/products/docker-desktop/) | Precisa do **WSL 2** ativo. Abra-o e espere "Engine running". |
| [Python 3.10+](https://www.python.org/downloads/) | Só para o experimento. Na instalação, marque **"Add Python to PATH"**. |

Teste:

```powershell
docker --version
docker compose version
py --version          # se "py" não existir, use "python"
```

### W2. Baixar o projeto e liberar scripts

No GitHub, clique em **Code → Download ZIP** e extraia **fora do OneDrive**:

```powershell
Set-ExecutionPolicy -Scope Process -ExecutionPolicy Bypass
New-Item -ItemType Directory -Path C:\projetos -Force
Expand-Archive -Path "$HOME\Downloads\webhook-polling-fallback-main.zip" -DestinationPath C:\projetos -Force
cd C:\projetos\webhook-polling-fallback-main
dir
```

O `Set-ExecutionPolicy` vale **só para esta janela** e permite rodar o `demo.ps1` e ativar o ambiente do Python. Se perguntar, responda `S`.

(Com Git instalado, também funciona: `git clone https://github.com/joao-victor-ct/webhook-polling-fallback.git`.)

### W3. Liberar as portas 5000 e 5001

```powershell
docker ps --format "table {{.Names}}\t{{.Ports}}"
Get-NetTCPConnection -LocalPort 5000,5001 -State Listen -ErrorAction SilentlyContinue
```

Se houver **outros containers rodando**, pare-os temporariamente e guarde a lista para religar depois:

```powershell
docker ps -q | Out-File C:\projetos\containers-pausados.txt
docker stop (Get-Content C:\projetos\containers-pausados.txt)
```

### W4. Subir os containers

```powershell
docker compose up -d --build
docker compose ps
```

### W5. Teste rápido

```powershell
Invoke-RestMethod -Method Post -Uri http://localhost:5000/send -ContentType "application/json" -Body '{"to":"+5583999990000","body":"oi"}'
Start-Sleep 3
Invoke-RestMethod http://localhost:5000/messages | Format-Table message_sid, status, source
```

### W6. Demonstração passo a passo

```powershell
.\demo.ps1
```

### W7. Experimento completo (cerca de 3 minutos)

```powershell
py -m venv .venv
.\.venv\Scripts\Activate.ps1
pip install -r experiment\requirements.txt
python experiment\run_experiment.py
Get-Content experiment\results\RESULTADOS.md -Encoding UTF8
start experiment\results\e1_stale.png
start experiment\results\e1_convergence.png
```

O `-Encoding UTF8` evita que os acentos apareçam quebrados.

### W8. Encerrar

```powershell
deactivate
docker compose down -v
docker start (Get-Content C:\projetos\containers-pausados.txt); docker ps
```

O último comando só é necessário se você pausou outros containers no passo W3.

---

## ✅ Resultado esperado

Os números mudam um pouco a cada execução, porque as perdas são sorteadas. O comportamento é sempre este:

| Teste | Só webhook | Dois caminhos (webhook + polling) |
|---|---|---|
| **E1** 0% de perda | 0% de mensagens erradas | 0% |
| **E1** 10% de perda | cerca de 10% erradas, **não converge** | **0%**, converge em 1 a 2 s |
| **E1** 30% de perda | cerca de 30% erradas, **não converge** | **0%**, converge em 2 a 3 s |
| **E1** 50% de perda | cerca de 45% erradas, **não converge** | **0%**, converge em 2 a 5 s |
| **E4** 30% de falha no banco | algumas mensagens erradas | **0** erradas |

| Teste | Resultado |
|---|---|
| **E2** Segurança | `{'forjado': 403, 'conta_errada': 400, 'valido': 202}` |
| **E3** Fora de ordem | `'antes': 'delivered' ... 'depois': 'delivered', 'regrediu': False` |
| **E5** Monitoramento | Pelo menos 1 alerta: `ALERTA: ...s sem sincronizar status (10 mensagens pendentes)` |

Os resultados das duas execuções feitas no projeto estão em [`registro-gpsc/execucoes/`](registro-gpsc/execucoes/).

---

## 🔧 Problemas comuns

| Sintoma | Sistema | Solução |
|---|---|---|
| `permission denied` ao usar `docker` | Linux | Use `sudo docker ...` ou entre no grupo `docker` (passo L1) |
| `externally-managed-environment` no `pip install` | Linux | Use o ambiente virtual do passo L7 |
| `docker: 'compose' is not a docker command` | Linux | Instale o Compose v2 (`sudo apt install docker-compose-v2` ou o guia oficial) |
| `port is already allocated` | Ambos | Outro programa usa a porta 5000 ou 5001: veja o passo L3/W3 |
| Porta 5000 ocupada no macOS | Mac | O AirPlay Receiver usa a 5000: desligue em Ajustes → Geral → AirDrop e Handoff, ou troque a porta |
| `CRM não responde em http://localhost:5000` | Ambos | Os containers ainda estão subindo: espere 10 s e rode de novo |
| "Cannot connect to the Docker daemon" | Ambos | Linux: `sudo systemctl start docker`. Windows: abra o Docker Desktop e espere "Engine running" |
| `.\demo.ps1` não pode ser carregado | Windows | Rode `Set-ExecutionPolicy -Scope Process -ExecutionPolicy Bypass` na mesma janela |
| `py` não é reconhecido | Windows | Use `python` no lugar de `py` |
| Acentos quebrados no `RESULTADOS.md` | Windows | Use `Get-Content ... -Encoding UTF8` |
| Gráficos não gerados | Ambos | Falta o `matplotlib`: ative o ambiente virtual e rode `pip install -r experiment/requirements.txt` |
