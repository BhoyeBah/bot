"""Télécharge un historique XAUUSD réel et le convertit au format du moteur.

Source : jeu de données public GitHub `FeziweMelvin/XAUUSD-Gold-Price`
(Or XAU/USD, données issues de MetaTrader, 2004→présent, daily & hourly).
Récupéré via l'archive codeload de GitHub.

Produit `data/historical/XAUUSD_H1.csv` et `XAUUSD_D1.csv` avec colonnes
open/high/low/close/volume/spread_points et un index temporel UTC, directement
exploitables par `goldbot backtest --data ...`.

Usage : python scripts/fetch_xauusd.py
"""
from __future__ import annotations

import io
import tarfile
import urllib.request
from pathlib import Path

import pandas as pd

REPO = "FeziweMelvin/XAUUSD-Gold-Price"
BRANCH = "main"
OUT_DIR = Path(__file__).resolve().parent.parent / "data" / "historical"
# Spread réaliste XM Standard sur l'Or (en points de 0.01) injecté pour un
# backtest honnête (le jeu source ne fournit pas le spread).
SPREAD_POINTS = 30.0


def _download_tar() -> tarfile.TarFile:
    url = f"https://codeload.github.com/{REPO}/tar.gz/refs/heads/{BRANCH}"
    req = urllib.request.Request(url, headers={"User-Agent": "Mozilla/5.0"})
    data = urllib.request.urlopen(req, timeout=120).read()
    return tarfile.open(fileobj=io.BytesIO(data), mode="r:gz")


def _convert(member_bytes: bytes) -> pd.DataFrame:
    df = pd.read_csv(io.BytesIO(member_bytes), sep=";")
    df["time"] = pd.to_datetime(df["Date"], format="%Y.%m.%d %H:%M", utc=True)
    df = df.rename(columns=str.lower).set_index("time").sort_index()
    df = df[~df.index.duplicated(keep="first")]
    df = df[["open", "high", "low", "close", "volume"]]
    df["spread_points"] = SPREAD_POINTS
    return df


def main() -> None:
    OUT_DIR.mkdir(parents=True, exist_ok=True)
    tar = _download_tar()
    mapping = {"XAU_1h_data.csv": "XAUUSD_H1.csv", "XAU_1d_data.csv": "XAUUSD_D1.csv"}
    for m in tar.getmembers():
        name = m.name.split("/")[-1]
        if name in mapping:
            df = _convert(tar.extractfile(m).read())
            out = OUT_DIR / mapping[name]
            df.to_csv(out)
            print(f"{mapping[name]}: {len(df)} barres "
                  f"({df.index[0].date()} → {df.index[-1].date()}) -> {out}")
    print("Terminé.")


if __name__ == "__main__":
    main()
