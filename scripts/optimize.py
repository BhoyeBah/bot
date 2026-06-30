"""Optimisation walk-forward du suivi de tendance sur XAUUSD réel (CDC §8.1).

Moteur de backtest VECTORISÉ rapide : les indicateurs sont calculés une fois par
jeu de paramètres, puis une seule passe O(n) gère une position avec stop-loss /
take-profit basés sur l'ATR, spread et slippage inclus. Le dimensionnement est
identique au RiskManager (risque % du capital, distance ATR).

⚠️ C'est un outil de RECHERCHE : modèle simplifié (une stratégie, spread fixe,
SL prioritaire sur TP intra-barre) destiné à explorer rapidement l'espace des
paramètres. La validation finale doit repasser par le vrai moteur
(`goldbot backtest`) puis par du paper trading (CDC §8.2).

Méthode honnête : on optimise sur une période TRAIN, on VALIDE sur une période
TEST jamais vue. Un bon score sur train mais mauvais sur test = sur-apprentissage.

Usage : python scripts/optimize.py [--data data/historical/XAUUSD_H1.csv]
"""
from __future__ import annotations

import argparse
import itertools
import json
from pathlib import Path

import numpy as np
import pandas as pd

ROOT = Path(__file__).resolve().parent.parent

POINT = 0.01
POINT_VALUE = 1.0                 # USD par point (0.01) par lot, XAUUSD XM
COST_POINTS = 30 / 2 + 2          # demi-spread (30 pts) + slippage (2 pts) / côté
RISK_PCT = 1.0
MIN_LOT, MAX_LOT, STEP = 0.01, 5.0, 0.01


def ema(a, n):
    return pd.Series(a).ewm(span=n, adjust=False).mean().to_numpy()


def wilder(a, n):
    return pd.Series(a).ewm(alpha=1 / n, adjust=False, min_periods=n).mean().to_numpy()


def indicators(df, ef, es, adx_n):
    c = df["close"].to_numpy(); h = df["high"].to_numpy(); l = df["low"].to_numpy()
    e_f, e_s = ema(c, ef), ema(c, es)
    prev = np.roll(c, 1); prev[0] = c[0]
    tr = np.maximum(h - l, np.maximum(np.abs(h - prev), np.abs(l - prev)))
    atr = wilder(tr, 14)
    up = np.diff(h, prepend=h[0]); dn = -np.diff(l, prepend=l[0])
    plus = np.where((up > dn) & (up > 0), up, 0.0)
    minus = np.where((dn > up) & (dn > 0), dn, 0.0)
    atr_n = wilder(tr, adx_n)
    pdi = 100 * wilder(plus, adx_n) / np.where(atr_n == 0, np.nan, atr_n)
    mdi = 100 * wilder(minus, adx_n) / np.where(atr_n == 0, np.nan, atr_n)
    dx = 100 * np.abs(pdi - mdi) / np.where((pdi + mdi) == 0, np.nan, pdi + mdi)
    adx = wilder(np.nan_to_num(dx), adx_n)
    return e_f, e_s, atr, adx


def round_lot(v):
    v = round(v / STEP) * STEP
    return max(MIN_LOT, min(MAX_LOT, round(v, 2)))


def run(df, ef, es, adx_thr, atr_mult, tp_rr, start_bal=10000.0):
    e_f, e_s, atr, adx = indicators(df, ef, es, adx_thr)
    c = df["close"].to_numpy(); h = df["high"].to_numpy(); l = df["low"].to_numpy()
    diff = e_f - e_s
    n = len(c)
    bal = start_bal
    pos = 0
    entry = sl = tp = vol = 0.0
    pnls, equity = [], []
    warm = max(es, 200) + adx_thr + 5
    cost = COST_POINTS * POINT

    for i in range(warm, n):
        if pos != 0:
            hit = None
            if pos == 1:
                if l[i] <= sl: hit = sl
                elif h[i] >= tp: hit = tp
            else:
                if h[i] >= sl: hit = sl
                elif l[i] <= tp: hit = tp
            if hit is not None:
                pnl = (hit - entry) / POINT * pos * POINT_VALUE * vol \
                    - cost / POINT * POINT_VALUE * vol
                bal += pnl; pnls.append(pnl); pos = 0
        equity.append(bal)
        if pos == 0 and i > 0 and not np.isnan(adx[i]) and adx[i] >= adx_thr:
            cu = diff[i] > 0 and diff[i - 1] <= 0
            cd = diff[i] < 0 and diff[i - 1] >= 0
            if cu or cd:
                a = atr[i]
                if not np.isnan(a) and a > 0:
                    side = 1 if cu else -1
                    stop_dist = atr_mult * a
                    fill = c[i] + side * cost
                    sl = fill - side * stop_dist
                    tp = fill + side * tp_rr * stop_dist
                    vol = round_lot(bal * (RISK_PCT / 100) / ((stop_dist / POINT) * POINT_VALUE))
                    entry = fill; pos = side

    pnls = np.array(pnls); eq = np.array(equity)
    if len(pnls) == 0:
        return dict(trades=0, pf=0.0, ret=0.0, maxdd=0.0, win=0.0, final=round(bal, 2))
    gains = pnls[pnls > 0].sum(); losses = abs(pnls[pnls < 0].sum())
    pf = gains / losses if losses > 0 else (np.inf if gains > 0 else 0.0)
    peak = np.maximum.accumulate(eq); dd = ((peak - eq) / peak).max() * 100
    return dict(trades=int(len(pnls)), pf=round(float(pf), 3),
                ret=round((bal - start_bal) / start_bal * 100, 2),
                maxdd=round(float(dd), 2),
                win=round(float((pnls > 0).mean() * 100), 2), final=round(bal, 2))


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--data", default=str(ROOT / "data" / "historical" / "XAUUSD_H1.csv"))
    ap.add_argument("--split", default="2018-01-01", help="Frontière train/test (UTC)")
    ap.add_argument("--min-trades", type=int, default=25)
    args = ap.parse_args()

    df = pd.read_csv(args.data, index_col=0, parse_dates=True)
    split = pd.Timestamp(args.split, tz="UTC")
    train, test = df[df.index < split], df[df.index >= split]
    print(f"TRAIN {train.index[0].date()}→{train.index[-1].date()} ({len(train)}) | "
          f"TEST {test.index[0].date()}→{test.index[-1].date()} ({len(test)})\n")

    grid = [(ef, es, a, m, r) for ef, es, a, m, r in itertools.product(
        [20, 50], [100, 200], [15, 20, 25], [1.5, 2.0, 3.0], [1.5, 2.0, 3.0]) if ef < es]
    print(f"{len(grid)} combinaisons sur TRAIN...\n")

    ranked = sorted(
        [(p, run(train, *p)) for p in grid],
        key=lambda x: x[1]["pf"], reverse=True,
    )
    ranked = [x for x in ranked if x[1]["trades"] >= args.min_trades]

    print("=== TOP 8 TRAIN  →  validation TEST (out-of-sample) ===")
    print(f"{'config':<32}{'TRAIN pf/ret/dd/n':<28}{'TEST pf/ret/dd/n':<28}{'OOS?'}")
    rows = []
    for p, tr in ranked[:8]:
        te = run(test, *p)
        tag = "EMA{}/{} ADX{} ATRx{} RR{}".format(*p)
        ok = te["pf"] >= 1.3 and te["maxdd"] <= 20 and te["trades"] >= 20
        flag = "VALIDE" if ok else ("~" if te["pf"] >= 1.1 else "non")
        tr_s = "{}/{}%/{}%/{}".format(tr["pf"], tr["ret"], tr["maxdd"], tr["trades"])
        te_s = "{}/{}%/{}%/{}".format(te["pf"], te["ret"], te["maxdd"], te["trades"])
        print(f"{tag:<32}{tr_s:<28}{te_s:<28}{flag}")
        rows.append({"params": p, "train": tr, "test": te, "oos_valid": ok})

    bh = (test["close"].iloc[-1] / test["close"].iloc[0] - 1) * 100
    print(f"\nRéférence Buy & Hold de l'Or sur la période TEST : {bh:+.1f}%")

    out = ROOT / "data" / "optimization_result.json"
    json.dump(rows, open(out, "w"), indent=2, default=str)
    print(f"\nDétails -> {out}")


if __name__ == "__main__":
    main()
