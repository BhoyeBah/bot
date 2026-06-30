@echo off
REM ====================================================================
REM GoldBot - Lancement du trading reel sur VPS Windows (XM / MT5).
REM A utiliser avec une tache planifiee "Au demarrage de l'ordinateur".
REM Adaptez les chemins ci-dessous a votre installation.
REM ====================================================================

set GOLDBOT_DIR=C:\goldbot
set MT5_PATH="C:\Program Files\MetaTrader 5\terminal64.exe"

REM 1) Lancer le terminal MT5 (il doit etre connecte a XM).
echo [GoldBot] Demarrage du terminal MetaTrader 5...
start "" %MT5_PATH%

REM 2) Laisser MT5 se connecter avant de demarrer le bot.
echo [GoldBot] Attente de la connexion MT5 (45s)...
timeout /t 45 /nobreak >nul

REM 3) Activer l'environnement et lancer le moteur de trading.
cd /d %GOLDBOT_DIR%
call .venv\Scripts\activate.bat

echo [GoldBot] Demarrage du moteur de trading (mode live)...
REM Le moteur trade en continu ; --max-iter absent = boucle illimitee.
goldbot run

REM Si le moteur s'arrete, on log et on laisse la fenetre ouverte.
echo [GoldBot] Le moteur s'est arrete. Code: %errorlevel%
pause
