# Déploiement TRADING RÉEL sur VPS Windows (XM / MetaTrader 5)

Guide pas à pas pour faire **trader le bot de façon autonome** sur votre compte
XM. C'est le seul environnement qui peut envoyer de vrais ordres, car XM passe
par le terminal **MetaTrader 5** + le package Python `MetaTrader5`, qui **ne
fonctionnent que sous Windows** (CDC §10).

> 🟢 On commence **toujours en compte DÉMO** (gratuit). Le passage en réel ne se
> fait qu'après validation (voir fin de document). Ne risquez jamais d'argent
> réel avant d'avoir observé le bot en démo.

---

## Vue d'ensemble

```
  ┌────────────────────────────┐         ┌──────────────────────────┐
  │  VPS WINDOWS (Forex VPS)    │         │  VPS LINUX (Hetzner)      │
  │  • Terminal MT5 (XM)        │  trades │  • Dashboard (optionnel)  │
  │  • GoldBot GOLDBOT_MODE=live│ ───────▶│  • API / supervision      │
  │  → PLACE LES ORDRES         │  XM     │  (peut aussi rester local)│
  └────────────────────────────┘         └──────────────────────────┘
```

Le VPS Linux est **optionnel** pour trader : le bot Windows se suffit à lui-même
(il a son propre dashboard intégré sur `http://localhost:8000`). Le Linux sert
surtout si vous voulez superviser à distance.

---

## Étape 1 — Louer un VPS Windows

- Cherchez un **« Forex VPS »** ou **« MT5 VPS »** : ce sont des VPS Windows
  hébergés à faible latence des serveurs des brokers (souvent Londres/New York).
- Spécifications mini : **2 vCPU / 4 Go RAM / Windows Server 2019+**.
- Coût indicatif : ~15-40 €/mois (cohérent CDC §19).
- Connectez-vous en **Bureau à distance (RDP)**.

> Astuce : XM communique aussi le « serveur » de votre compte (ex.
> `XMGlobal-MT5`, `XMGlobal-MT5 2`…). Notez-le, il sera nécessaire.

---

## Étape 2 — Installer MetaTrader 5 et se connecter à XM

1. Téléchargez MT5 depuis le site **officiel de XM** (pas une source tierce).
2. Installez-le sur le VPS Windows.
3. **Fichier → Se connecter à un compte de trading** :
   - **Login** : le numéro de compte XM (démo pour commencer).
   - **Mot de passe** : celui de votre compte MT5.
   - **Serveur** : celui indiqué par XM (ex. `XMGlobal-MT5`).
4. Vérifiez que **XAUUSD** apparaît dans la fenêtre « Observation du marché »
   (sinon : clic droit → *Symboles* → ajoutez XAUUSD / Gold).
5. **Activez le trading algorithmique** : *Outils → Options → Expert Advisors →*
   cochez **« Autoriser le trading automatique »**. Et le bouton **« Algo
   Trading »** de la barre d'outils doit être vert.
6. **Laissez le terminal MT5 ouvert et connecté** : le bot Python s'y connecte.

---

## Étape 3 — Installer Python et le bot

Sur le VPS Windows :

1. Installez **Python 3.12** depuis python.org (cochez **« Add Python to
   PATH »** pendant l'installation).
2. Ouvrez **PowerShell** et récupérez le projet :

   ```powershell
   git clone <URL_DU_DEPOT> C:\goldbot
   cd C:\goldbot
   python -m venv .venv
   .\.venv\Scripts\Activate.ps1
   pip install -r requirements.txt
   pip install -e ".[mt5]"      # installe AUSSI le package MetaTrader5 (Windows)
   ```

> `MetaTrader5` ne s'installe que sous Windows — c'est normal qu'il échoue sous
> Linux. Ici, sur le VPS Windows, il s'installe sans souci.

---

## Étape 4 — Configurer les identifiants (.env)

```powershell
copy .env.example .env
notepad .env
```

Renseignez (mode démo pour commencer) :

```ini
GOLDBOT_MODE=live
GOLDBOT_SYMBOL=XAUUSD

GOLDBOT_MT5_LOGIN=VOTRE_NUMERO_DE_COMPTE
GOLDBOT_MT5_PASSWORD=VOTRE_MOT_DE_PASSE_MT5
GOLDBOT_MT5_SERVER=XMGlobal-MT5
# Laissez vide pour auto-détection, ou indiquez le chemin du terminal :
GOLDBOT_MT5_TERMINAL_PATH=

# Jeton fort pour protéger le dashboard / kill switch :
GOLDBOT_API_TOKEN=collez-ici-une-valeur-aleatoire-longue
```

> 🔒 Le `.env` contient des secrets : il n'est **jamais** commité (déjà exclu par
> `.gitignore`). Ne le partagez avec personne (CDC §13).

Réglez vos paramètres de risque dans `config/config.yaml` (section `risk`) :
risque par trade, drawdown max, spread max, etc. **Commencez prudent** (risque
0,5-1 % par trade).

---

## Étape 5 — Lancer le bot (il trade tout seul)

**Test de connexion d'abord** (vérifie que MT5 répond) :

```powershell
python -c "import MetaTrader5 as m; print(m.initialize()); print(m.symbol_info('XAUUSD'))"
```

Si ça affiche `True` et les infos du symbole → la connexion XM fonctionne.

**Démarrer le moteur de trading autonome :**

```powershell
goldbot run
```

Le bot :
- récupère les données XAUUSD en direct depuis MT5 ;
- génère des signaux (trend / mean-reversion / breakout) ;
- **place les ordres** avec stop-loss + take-profit obligatoires ;
- gère le risque et coupe tout si le drawdown dépasse le seuil (kill switch).

**Dashboard de supervision** (dans un autre terminal) :

```powershell
goldbot serve
```

Puis ouvrez `http://localhost:8000` sur le VPS (ou via RDP).

---

## Étape 6 — Le faire tourner en permanence (redémarrage auto)

Pour qu'il survive aux redémarrages du VPS, créez une **tâche planifiée
Windows** :

1. Ouvrez **« Planificateur de tâches »**.
2. **Créer une tâche** (pas « tâche de base ») :
   - **Général** : cochez *« Exécuter même si l'utilisateur n'est pas connecté »*
     et *« Exécuter avec les autorisations maximales »*.
   - **Déclencheurs** : *Au démarrage de l'ordinateur*.
   - **Actions** : Programme = `C:\goldbot\scripts\run_live_windows.bat`.
   - **Conditions** : décochez *« Démarrer seulement si sur secteur »*.
3. Le script `run_live_windows.bat` (fourni dans `scripts/`) lance MT5, attend,
   puis démarre le bot.

> Important : MT5 doit être **ouvert et connecté** pour que le bot trade. Le
> script tente de le lancer ; vérifiez une fois manuellement que la session MT5
> reste connectée (cochez « Conserver la connexion » dans MT5).

---

## ✅ Passage en COMPTE RÉEL — la règle à respecter (CDC §8.2)

Ne basculez **jamais** un compte réel sans ces conditions :

1. **Paper / démo concluant** sur plusieurs semaines (idéalement les 6 mois du
   CDC) — observez le dashboard, le drawdown, le profit factor réel.
2. **Backtest validé** sur ≥ 3 ans de données réelles XAUUSD, avec **Profit
   Factor > 1.3** et **Max Drawdown < 20 %**.
3. **Capital limité** au début (palier minimal), surveillance quotidienne.
4. Changez simplement le compte dans `.env` (login/serveur du compte **réel**) et
   relancez. **Gardez le risque par trade bas** (0,5-1 %).

> ⚠️ Le trading comporte un risque de **perte en capital**. Aucune garantie de
> performance. Le bot applique des règles de façon fiable, mais la rentabilité
> dépend de la qualité des stratégies validées sur données réelles. Commencez
> petit, augmentez par paliers selon les résultats réels (CDC §17).

---

## En cas de problème

| Symptôme | Cause probable | Solution |
|---|---|---|
| `initialize()` renvoie `False` | MT5 fermé ou pas connecté | Ouvrez MT5, connectez-vous à XM |
| `symbol XAUUSD indisponible` | Symbole non ajouté | Clic droit Observation marché → Symboles → XAUUSD |
| Ordres rejetés | Algo trading désactivé | Bouton « Algo Trading » vert + Options → Expert Advisors |
| Aucun trade | Filtres actifs (spread/news) ou pas de signal | Normal : le bot n'entre que si les conditions sont réunies |
| `MetaTrader5` ne s'installe pas | Vous êtes sous Linux | Le mode live exige Windows (cette page) |

Besoin d'aide pour une étape précise ? Donnez-moi le message d'erreur exact.
