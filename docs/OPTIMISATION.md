# Optimisation & validation des stratégies (XAUUSD réel)

Ce document résume l'optimisation walk-forward menée sur des **données réelles**
XAUUSD et la configuration retenue. Il répond à l'exigence du CDC §8.1/§8.2
(walk-forward testing, validation out-of-sample, lutte contre le sur-apprentissage).

## Données

- Source : jeu de données public `FeziweMelvin/XAUUSD-Gold-Price` (Or XAU/USD,
  données MetaTrader). Récupérable via `python scripts/fetch_xauusd.py`.
- Horaire (H1) : ~122 000 barres, **2004-06 → 2025-06** (~21 ans).
- Un **spread fixe de 30 points** (0,30 $) + **2 points de slippage** par côté
  sont injectés pour un coût de transaction réaliste (compte XM Standard).

## Méthode (honnête, anti-overfitting)

1. Découpage temporel strict :
   - **TRAIN** : 2004 → 2017 (optimisation des paramètres).
   - **TEST** : 2018 → 2025 (**jamais vue** pendant l'optimisation).
2. Balayage de 108 combinaisons (EMA rapide/lente, seuil ADX, multiplicateur
   ATR du stop, ratio risk/reward) sur le TRAIN.
3. Sélection des meilleures par Profit Factor avec ≥ 25 trades (robustesse).
4. **Validation sur le TEST** : une config n'est retenue que si elle tient sur
   les données non vues (PF ≥ 1.3, MaxDD ≤ 20 %, ≥ 20 trades — critères §8.2).

Outil : `scripts/optimize.py` (moteur vectorisé rapide). C'est un outil de
**recherche** ; la validation finale repasse par le vrai moteur
(`goldbot backtest`) puis par du **paper trading** (aucun backtest ne remplace
cette étape).

## Résultat retenu

Configuration `trend_following` validée out-of-sample (inscrite dans
`config/config.yaml`) :

| Paramètre | Valeur |
|---|---|
| EMA rapide / lente | **20 / 100** |
| Filtre ADX | **≥ 20** |
| Stop-loss | **3 × ATR(14)** |
| Take-profit | **3 × distance du stop** (RR 3:1) |

### Recherche rapide (scripts/optimize.py, modèle simplifié)

| Période | Profit Factor | Rendement | Max DD | Trades |
|---|---|---|---|---|
| TRAIN 2004-2017 | 1.26 | +79.7 % | 19.8 % | 294 |
| TEST 2018-2025 (non vu) | 1.54 | +70.4 % | 9.6 % | 158 |

### Validation par LE VRAI MOTEUR (autorité — `goldbot backtest`)

L'optimiseur est un modèle simplifié. La validation qui fait foi passe par le
moteur de production complet (RiskManager, kill switch, mark-to-market), sur la
même période test non vue :

| Période | Profit Factor | Rendement | Max DD | Sharpe | Trades |
|---|---|---|---|---|---|
| **TEST 2018-2025 (moteur réel)** | **1.335** | **+22.8 %** | **4.82 %** | **0.93** | **372** |

➡️ **Validation §8.2 confirmée par le moteur de production : OK.** Le moteur réel
donne un résultat plus modeste que l'optimiseur (PF 1.335 vs 1.54) mais **avec un
drawdown bien plus faible (4.8 %)** — c'est le chiffre à retenir.

### Correction importante issue de la validation (honnêteté)

La première validation par le moteur réel a échoué (PF 0.41) alors que
l'optimiseur annonçait PF 1.54. Cause : la stratégie `trend_following` entrait
**à chaque barre en tendance** (et empilait des positions), au lieu d'entrer **au
croisement** des EMA comme le décrit le CDC §6. Après correction (entrée au
croisement uniquement), le moteur réel reproduit un résultat validé (PF 1.335).
Leçon : toujours valider via le vrai moteur, jamais seulement via un optimiseur.

## Limites & honnêteté (à lire absolument)

- **Buy & Hold de l'Or** sur 2018-2025 a fait **+157 %**, soit plus que le bot.
  L'intérêt du bot ici n'est pas de battre un marché haussier, mais d'offrir un
  **profil de risque maîtrisé** (DD ~10 %) et une capacité **long/short**.
- Modèle d'optimisation **simplifié** : une seule stratégie, spread fixe, un
  seul découpage train/test, pas de filtre news réel. Ce n'est **pas** une
  preuve de rentabilité en conditions réelles.
- Seul `trend_following` est validé. `mean_reversion` et `breakout` sont
  **désactivés** dans la config tant qu'ils n'ont pas leur propre validation
  walk-forward.
- Étapes suivantes recommandées avant tout argent réel : walk-forward **multi-
  fenêtres** (plusieurs splits), backtest via le vrai moteur, puis **paper
  trading** prolongé (CDC §8.2 : ≥ 6 mois).

## Rejouer l'optimisation

```bash
python scripts/fetch_xauusd.py        # télécharge les données réelles
python scripts/optimize.py            # relance le walk-forward
goldbot backtest --data data/historical/XAUUSD_H1.csv   # backtest moteur complet
```
