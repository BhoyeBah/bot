# Déploiement sur VPS Linux — Scénario A (paper trading + dashboard)

Guide pas à pas pour héberger GoldBot sur un VPS Linux : API + dashboard de
supervision + moteur en mode **paper** (données simulées continues) + backtests
sur données réelles. Couvre les phases 0→6 du CDC (développement + paper
trading). **Le trading réel sur XM nécessite un hôte Windows** (voir §10 du CDC
et la note en fin de document).

> Ce que fait ce déploiement : le bot tourne 24/7 de façon autonome sur données
> simulées, expose un dashboard web sécurisé (HTTPS + kill switch), et permet de
> lancer des backtests sur vos historiques XAUUSD réels. Ce qu'il ne fait pas :
> envoyer de vrais ordres au broker XM (impossible sans terminal MT5 Windows).

---

## 0. Prérequis

- Un VPS Linux (Ubuntu 22.04+ / Debian 12 recommandé), 1 vCPU / 1-2 Go RAM
  suffisent (Hetzner CX22, Contabo, OVH… ~5-15 €/mois — cohérent CDC §19).
- Un nom de domaine pointant vers l'IP du VPS (pour le HTTPS). Optionnel mais
  recommandé.
- Accès SSH root ou sudo.

---

## Option 1 — Déploiement Docker (recommandé)

La voie la plus simple : API + dashboard + base TimescaleDB en conteneurs.

```bash
# 1. Installer Docker
curl -fsSL https://get.docker.com | sh

# 2. Récupérer le projet
git clone <URL_DU_DEPOT> /opt/goldbot && cd /opt/goldbot

# 3. Configurer les secrets
cp .env.example .env
nano .env        # IMPORTANT : changer GOLDBOT_API_TOKEN par une valeur forte
                 # (ex: openssl rand -hex 24). Mode paper -> identifiants MT5 inutiles.

# 4. Lancer
docker compose up -d

# 5. Vérifier
docker compose ps
curl localhost:8000/health        # -> {"status":"ok"}
docker compose logs -f api        # voir le moteur trader en direct
```

Le dashboard est alors sur `http://IP_DU_VPS:8000`. Le moteur démarre
automatiquement (`GOLDBOT_AUTOSTART=1` dans `docker-compose.yml`).

> ⚠️ N'exposez pas le port 8000 brut sur Internet sans HTTPS. Passez à
> l'étape « Reverse proxy HTTPS » ci-dessous, ou restreignez le port 8000 au
> pare-feu et accédez via un tunnel SSH (`ssh -L 8000:localhost:8000 …`).

---

## Option 2 — Déploiement sans Docker (systemd + venv)

Plus léger si vous ne voulez pas Docker. La base de données est optionnelle en
phase 1 (Redis/Postgres marqués optionnels dans le CDC §10).

```bash
# 1. Dépendances système
sudo apt update && sudo apt install -y python3-venv python3-pip git

# 2. Utilisateur dédié + projet
sudo useradd -r -m -d /opt/goldbot goldbot
sudo -u goldbot git clone <URL_DU_DEPOT> /opt/goldbot
cd /opt/goldbot

# 3. Environnement virtuel + installation
sudo -u goldbot python3 -m venv .venv
sudo -u goldbot .venv/bin/pip install -r requirements.txt
sudo -u goldbot .venv/bin/pip install -e .

# 4. Secrets
sudo -u goldbot cp .env.example .env
sudo -u goldbot nano .env         # changer GOLDBOT_API_TOKEN

# 5. Service systemd (démarrage auto + redémarrage sur crash/reboot)
sudo cp deploy/goldbot.service /etc/systemd/system/goldbot.service
sudo systemctl daemon-reload
sudo systemctl enable --now goldbot
sudo systemctl status goldbot
journalctl -u goldbot -f          # logs en direct
```

---

## Reverse proxy HTTPS (obligatoire en accès Internet — CDC §13)

Avec [Caddy](https://caddyserver.com) (certificat Let's Encrypt automatique) :

```bash
sudo apt install -y debian-keyring debian-archive-keyring apt-transport-https
curl -1sLf 'https://dl.cloudsmith.io/public/caddy/stable/gpg.key' \
  | sudo gpg --dearmor -o /usr/share/keyrings/caddy-stable-archive-keyring.gpg
curl -1sLf 'https://dl.cloudsmith.io/public/caddy/stable/debian.deb.txt' \
  | sudo tee /etc/apt/sources.list.d/caddy-stable.list
sudo apt update && sudo apt install -y caddy

# Copier et adapter le Caddyfile (remplacer le domaine)
sudo cp deploy/Caddyfile /etc/caddy/Caddyfile
sudo nano /etc/caddy/Caddyfile     # mettre votre domaine
sudo systemctl reload caddy
```

Le dashboard est désormais en `https://votre-domaine` avec TLS automatique.

### Pare-feu

```bash
sudo ufw allow OpenSSH
sudo ufw allow 80,443/tcp          # HTTP/HTTPS (Caddy)
sudo ufw deny 8000                 # ne PAS exposer l'app directement
sudo ufw enable
```

---

## Utilisation après déploiement

```bash
# Dashboard de supervision (lecture seule + kill switch)
https://votre-domaine/

# API / documentation interactive
https://votre-domaine/docs

# Arrêt d'urgence (kill switch) — jeton requis
curl -X POST https://votre-domaine/control/kill \
  -H "x-api-token: VOTRE_JETON"

# Lancer un backtest sur VOS données réelles XAUUSD
docker compose exec api goldbot backtest --data data/historical/XAUUSD.csv
#   (ou, sans Docker :  sudo -u goldbot .venv/bin/goldbot backtest --data ...)
```

Déposez vos exports historiques (depuis MT5 ou Dukascopy — CDC §11.2) dans
`data/historical/` au format CSV (colonnes : time index, open, high, low,
close, volume[, spread_points]).

---

## Sauvegardes & exploitation (CDC §13 / §17)

- **Base de données** (si Docker) : `docker compose exec db pg_dump -U goldbot
  goldbot > backup_$(date +%F).sql` (à automatiser via cron).
- **Audit trail** : `logs/audit.jsonl` (journal append-only des décisions).
- **Mises à jour** : `git pull && docker compose up -d --build` (ou
  `systemctl restart goldbot`).
- **Supervision** : `docker compose logs -f` / `journalctl -u goldbot -f`.
  Monitoring Grafana/Prometheus possible (CDC §10) en se branchant sur les
  endpoints `/status`, `/performance`.

---

## Et pour passer au trading RÉEL sur XM ? (CDC §10 / §11.1)

Le mode `live` exige le terminal MetaTrader 5 + le package Python `MetaTrader5`,
qui **ne fonctionnent que sous Windows**. La progression recommandée :

1. **Aujourd'hui (ce déploiement Linux)** : dashboard + paper simulé + backtests
   sur données réelles → calibrer et valider les stratégies (critères §8.2).
2. **Compte démo XM réel** : louer un petit **VPS Windows** (« Forex VPS » à
   faible latence vers XM), y installer le terminal MT5, le projet
   (`pip install -e .[mt5]`), puis `GOLDBOT_MODE=live goldbot run`. Le VPS Linux
   continue d'héberger le dashboard.
3. **Réel** : uniquement après ≥ 3 ans de backtest + ≥ 6 mois de paper concluant
   (Profit Factor > 1.3, Max Drawdown < 20 %) et accord explicite (§8.2).

Demandez-moi le guide « Scénario B » quand vous serez prêt pour cette étape.
