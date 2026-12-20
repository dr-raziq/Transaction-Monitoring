from pathlib import Path
import sqlite3
import sys
import numpy as np
import pandas as pd

ROOT = Path(__file__).resolve().parent
DATA = ROOT / "data"
KEY = ["step", "channel", "fraud", "source_flag", "alert"]
TYPES = ["CASH_IN", "CASH_OUT", "DEBIT", "PAYMENT", "TRANSFER"]

def extract(path):
    cols = ["step", "type", "amount", "isFraud", "isFlaggedFraud"]
    parts, cases = [], []
    for d in pd.read_csv(path, usecols=cols, chunksize=200000):
        if d.isna().any().any():
            raise ValueError("Missing source field")
        d = d.rename(columns={"type":"channel", "isFraud":"fraud", "isFlaggedFraud":"source_flag"})
        d["channel"] = d.channel.str.strip().str.upper()
        cents = pd.to_numeric(d.amount) * 100
        if not np.isfinite(cents).all() or (cents < 0).any() or not np.allclose(cents, cents.round(), rtol=0, atol=1e-5):
            raise ValueError("Invalid amount")
        d["cents"] = cents.round().astype("int64")
        eligible = d.channel.isin(["TRANSFER", "CASH_OUT"])
        d["alert"] = (eligible & d.cents.gt(100_000 * 100)).astype(int)
        review = d.loc[d.source_flag.eq(1) | (eligible & d.cents.ge(500000000)), ["step","channel","cents","source_flag","fraud"]].copy()
        review.insert(0,"case_id",review.index+1)
        cases.append(review)
        parts.append(d.groupby(KEY).agg(volume=("step","size"), cents=("cents","sum")))
    return pd.concat(parts).groupby(level=KEY).sum().reset_index(), pd.concat(cases)

def validate(d):
    if d.empty or d.isna().any().any() or d.duplicated(KEY).any():
        raise ValueError("Empty, incomplete or duplicate reporting group")
    if not d.channel.isin(TYPES).all() or not d[KEY[2:]].isin([0,1]).all().all():
        raise ValueError("Invalid transaction type or flag")
    for col, low in [("step",1), ("volume",1), ("cents",0)]:
        if not (d[col].ge(low) & d[col].mod(1).eq(0)).all():
            raise ValueError(f"Invalid {col}")
    if d.step.nunique() != d.step.max():
        raise ValueError("Missing simulation hours")
    if (d.alert.eq(1) & ~d.channel.isin(["TRANSFER", "CASH_OUT"])).any():
        raise ValueError("Unexpected alert type")

def main():
    raw = len(sys.argv) > 1
    if raw:
        d, cases = extract(sys.argv[1])
    else:
        d = pd.read_csv(DATA/"hourly.csv")
    validate(d)
    with sqlite3.connect(":memory:") as db:
        d.to_sql("hourly", db, index=False)
        db.executescript((ROOT / "report.sql").read_text())
        s = pd.read_sql("SELECT * FROM summary ORDER BY day, channel", db)
        print(pd.read_sql("SELECT * FROM busy_days ORDER BY workload_rank LIMIT 5", db))
    controls = [d.volume.sum(), d.volume @ d.fraud, d.volume @ d.alert,
                d.volume @ (d.alert*d.fraud), d.volume @ d.source_flag,
                d.volume @ (d.source_flag*d.fraud), d.cents @ d.fraud,
                d.cents @ (d.fraud*d.alert)]
    if s.duplicated(["day","channel"]).any() or list(s.iloc[:,2:].sum()) != controls:
        raise ValueError("Report failed reconciliation")
    print(s.groupby("channel").sum(numeric_only=True).to_string())
    print(s.iloc[:,2:].sum())
    daily = s.groupby("day").sum(numeric_only=True)
    full_days = daily.loc[daily.index <= d.step.max()//24]
    print("Full-day alert volume P25, median, P75:", np.percentile(full_days.alerts,[25,50,75]))
    print("Simulation hours:",d.step.max())
    if raw:
        d.to_csv(DATA / "hourly.csv", index=False)
        cases.to_csv(DATA/"candidates.csv",index=False)
    s.to_csv(DATA / "summary.csv", index=False)

if __name__ == "__main__":
    main()