# GoldBot — Bot de trading algorithmique autonome sur l'Or (XAUUSD)

Implémentation du cahier des charges *« Bot de Trading Algorithmique — Or
(XAUUSD) sur compte XM »* (v1.0). Bot **modulaire**, **multi-stratégies**, à
**gestion du risque non contournable**, capable de trader de façon **autonome**
(sans intervention humaine) en mode paper comme en réel via XM / MetaTrader 5.

> ⚠️ **Avertissement (CDC §13).** Le trading comporte un risque de perte en
> capital. Aucune garantie de performance n'est donnée. Le passage en réel
> n'est autorisé qu'après validation des critères §8.2 (≥ 3 ans de backtest,
> ≥ 6 mois de paper trading, Profit Factor > 1.3, Max Drawdown < 20 %).

---

## Architecture (CDC §9)

```
                ┌──────────────┐
   Marché XM ──▶│ Market Data   │  data/ (MT5Feed live | SimulatedFeed paper)
   (MT5)        │ Feed          │
                └──────┬───────┘
                       ▼
                ┌──────────────┐
                │ Strategy      │  strategies/ (plugins : trend, mean-rev, breakout)
                │ Engine        │  → Signal normalisé (BUY/SELL/HOLD + confiance)
                └──────┬───────┘
                       ▼
                ┌──────────────┐   news/ (évitement annonces macro)
                │ Risk Manager  │  risk/ — CRITIQUE & NON CONTOURNABLE (§7)
                │               │  sizing, SL/TP, drawdown, spread, kill switch
                └──────┬───────┘
                       ▼
                ┌──────────────┐
                │ Execution     │  execution/ + brokers/ (PaperBroker | MT5Broker)
                │ Service       │  retries, idempotence
                └──────┬───────┘
                       ▼
          ┌────────────┴────────────┐
          ▼                         ▼
   ┌─────────────┐          ┌──────────────┐
   │ Portfolio &  │          │ Logging &     │  logging_setup.py (audit JSONL)
   │ Performance  │          │ Audit trail   │  notifications/ (Telegram/email)
   └─────┬───────┘          └──────────────┘
         ▼
   ┌─────────────┐
   │ API Backend  │  api/ (FastAPI) + dashboard/ (supervision web + kill switch)
   └─────────────┘
```

Tous les modules sont découplés derrière des interfaces (`MarketDataFeed`,
`Broker`, `Strategy`) : le **backtest réutilise exactement les mêmes composants
que le live**, ce qui élimine les écarts backtest/réel.

---

## Démarrage rapide

```bash
python -m venv .venv && source .venv/bin/activate
pip install -r requirements.txt
cp .env.example .env          # renseigner secrets si mode live

# 1) Backtest (données synthétiques par défaut, ou --data votre.csv)
python -m goldbot.cli backtest --bars 6000 --out backtests/output/trades.csv

# 2) Moteur autonome en mode paper (simulation complète, hors Windows)
GOLDBOT_MODE=paper python -m goldbot.cli run --max-iter 2000

# 3) Dashboard de supervision + API
python -m goldbot.cli serve     # http://localhost:8000  (UI) / /docs (API)

# 4) Générer un CSV XAUUSD synthétique
python -m goldbot.cli gendata --bars 20000 --out data/historical/XAUUSD.csv
```

---

## Modes d'exécution

| Mode    | Flux de données | Broker        | Hôte                    |
|---------|-----------------|---------------|-------------------------|
| `paper` | `SimulatedFeed` | `PaperBroker` | Linux / n'importe où    |
| `live`  | `MT5Feed`       | `MT5Broker`   | **Windows + terminal MT5 (XM)** |

> **Contrainte structurante (CDC §10).** XM ne fournit pas d'API REST publique :
> le pilotage passe par le terminal **MetaTrader 5** et le package Python
> `MetaTrader5`, qui ne tourne **que sous Windows**. Le moteur live doit donc
> s'exécuter sur un VPS Windows à faible latence vers les serveurs XM. Le
> dashboard, l'API, la base de données et le backtest restent hébergeables sur
> Linux. Sur Linux, le mode `live` lève une erreur explicite et seul le mode
> `paper` est disponible — ce qui couvre l'intégralité des phases de
> développement et de paper trading (CDC §11.1, §14 phases 0→6).

Les **spécifications de contrat XAUUSD** (taille de lot, valeur du point,
spread, volume min/max/step) sont lues **dynamiquement** via `symbol_info()` du
terminal en mode live — jamais codées en dur (CDC §7.2 / §11.1). Les valeurs de
`config/config.yaml > contract` ne servent que de repli pour le paper/backtest.

---

## Gestion du risque (CDC §7) — composant non contournable

Aucun ordre n'atteint le broker sans validation du `RiskManager` :

- **Position sizing** = `(Capital × %risque) / (distance SL en points × valeur
  point/lot)`, distance de stop basée sur l'**ATR** (volatilité courante),
  risque modulé par la confiance du signal.
- **Stop-loss & take-profit obligatoires** sur chaque entrée.
- **Drawdown journalier** → arrêt de la journée ; **drawdown global** → kill
  switch automatique + notification.
- **Filtre de spread** : pas d'entrée si le spread dépasse le seuil.
- **News avoidance** : suspension des entrées ±15 min autour des annonces à fort
  impact (NFP, CPI, FOMC).
- **Limite de positions** simultanées ; **kill switch** manuel (dashboard/API)
  et automatique.

Tous les paramètres sont dans `config/config.yaml > risk`.

---

## Stratégies (CDC §6) — architecture plugin

| Stratégie          | Logique                                            | TF par défaut |
|--------------------|----------------------------------------------------|---------------|
| `trend_following`  | Croisement EMA 50/200 + filtre ADX                 | H1            |
| `mean_reversion`   | RSI surachat/survente + Bandes de Bollinger élargies | M15         |
| `breakout`         | Cassure du range de session asiatique (ouverture Londres/NY) | M15  |

Chaque stratégie produit un `Signal` normalisé (BUY/SELL/HOLD + score de
confiance ∈ [0,1]). L'agrégateur sélectionne le meilleur signal pondéré
(poids × confiance) ; un désaccord total ne déclenche aucune entrée.

**Ajouter une stratégie** : créer une classe héritant de `Strategy`,
l'enregistrer dans `strategies/registry.py:REGISTRY`, l'activer en config. Aucun
autre module à modifier (CDC §12 : scalabilité).

---

## Backtesting (CDC §8)

Moteur barre par barre avec spread, slippage et SL/TP intra-barre. Métriques
produites : rendement total/annualisé, **Sharpe**, **Sortino**, **Max
Drawdown**, **win rate**, **profit factor**, nombre de trades, **espérance par
trade**. Le rapport indique automatiquement si les **critères de déploiement
§8.2** sont satisfaits.

> Sur des données purement aléatoires (synthétiques par défaut), une stratégie
> payant le spread/slippage perd par construction — la validation §8.2 la
> rejette. Pour une évaluation réelle, fournissez un historique XAUUSD via
> `--data` (export MT5 ou Dukascopy, CDC §11.2).

---

## Tests (CDC §16)

```bash
pytest -q          # tests unitaires + intégration (indicateurs, risk, broker,
                   # stratégies, backtest, moteur, API)
ruff check goldbot tests
```

CI GitHub Actions (`.github/workflows/ci.yml`) : lint + tests (Python 3.11/3.12)
+ smoke backtest à chaque push/PR.

---

## Configuration

- `config/config.yaml` — paramètres fonctionnels (non secrets) : symbole, risk,
  stratégies, sessions, news, critères de validation.
- `.env` — secrets et mode (jamais commité ; CDC §13) : identifiants MT5, jetons
  Telegram/SMTP, jeton d'API du dashboard.

---

## Sécurité & conformité (CDC §13)

- Secrets hors dépôt (`.env`, gestionnaire de secrets). `.gitignore` exclut
  `.env`, logs, données et bases.
- Contrôles du dashboard (kill switch) protégés par jeton (`x-api-token`).
- Journal d'audit **append-only** JSON Lines (`logs/audit.jsonl`) :
  signaux, décisions de risque, ordres, trades, kill switch.
- Vérifier la conformité réglementaire locale (Sénégal / UEMOA) et les
  conditions XM sur le trading algorithmique **avant** mise en production réelle.

---

## Déploiement (CDC §17)

- **VPS Windows** : terminal MT5 (XM) + `pip install -e .[mt5]` +
  `GOLDBOT_MODE=live goldbot run`. Reconnexion automatique du terminal gérée.
- **VPS Linux** (Hetzner/Coolify) : `docker compose up` pour l'API/dashboard +
  TimescaleDB. Le moteur live reste côté Windows.
- Procédure d'urgence : kill switch via dashboard ou
  `POST /control/kill` (jeton requis).

---

## Structure du dépôt

```
goldbot/
  config.py logging_setup.py models.py enums.py indicators.py engine.py cli.py
  data/         feed.py mt5_feed.py simulated_feed.py cache.py
  brokers/      base.py paper_broker.py mt5_broker.py
  strategies/   base.py trend_following.py mean_reversion.py breakout.py registry.py
  risk/         manager.py kill_switch.py
  execution/    executor.py
  backtest/     engine.py metrics.py
  portfolio/    tracker.py
  notifications/ notifier.py
  news/         calendar.py
  api/          app.py
config/config.yaml   dashboard/index.html   tests/   .github/workflows/ci.yml
Dockerfile  docker-compose.yml  requirements.txt  pyproject.toml
```

## Périmètre / limites connues (honnêteté technique)

- Le mode **live** nécessite un hôte Windows + terminal MT5 ; il n'est pas
  exécutable dans un CI Linux et n'a donc pas de test d'intégration broker réel.
- Les stratégies fournies sont des **lignes de base** calibrées pour l'Or ;
  elles doivent être validées/optimisées sur **données réelles** avant le réel
  (walk-forward, out-of-sample — CDC §8.1, §20 anti-overfitting).
- Le `SimulatedFeed` produit des données plausibles **sans edge réel** : il sert
  à valider la mécanique du bot, pas la rentabilité d'une stratégie.
- Persistance base de données (PostgreSQL/TimescaleDB) provisionnée via
  `docker-compose` ; le branchement ORM des trades est un point d'extension.
