"""Copy the paper test into Supabase for querying. The ledger in R2 stays the record; this can be rebuilt from it.

Set SUPABASE_URL and SUPABASE_SECRET_KEY, after running supabase/schema.sql in the project once.
"""
import json
import os
from pathlib import Path

import requests

from . import paper
from .ledger import Ledger

BATCH = 500
PORTFOLIOS = {paper.V2: "rules v2", paper.V1: "rules v1",
              **{name: f"ai run {i}" for i, name in enumerate(paper.AI_NAMES, 1)}}


def tables(site, ledger):
    """{table: rows} for everything worth querying. Keys match supabase/schema.sql."""
    out = {name: [] for name in ("ledger_events", "trades", "ai_reasons", "daily_values", "standings", "holdings")}
    for seq, kind, key, data, checksum in ledger.db.execute("SELECT * FROM events ORDER BY seq"):
        out["ledger_events"].append({"seq": seq, "kind": kind, "id": key, "data": data, "hash": checksum})
    for (kind, day), value in ledger.entries.items():
        if kind == "session":
            for name, fills in value["fills"].items():
                if name in PORTFOLIOS:
                    out["trades"] += [{"date": day, "portfolio": PORTFOLIOS[name], "n": n, "stock": stock,
                                       "side": side, "shares": shares, "price": price, "fee": fee, "reason": reason}
                                      for n, (_, stock, side, shares, price, fee, reason) in enumerate(fills)]
        elif kind == "decision":
            for name, result in value["portfolios"].items():
                if name in paper.AI_NAMES:
                    out["ai_reasons"] += [{"date": day, "run": PORTFOLIOS[name], "n": n, "side": side,
                                           "stock": stock, "reason": reason}
                                          for n, (side, stock, _, _, reason) in enumerate(result["orders"])]
    if not site or site["waiting"]:
        return out
    for row in [*site["contenders"], *site["runs"]]:
        out["daily_values"] += [{"date": day, "contender": row["name"], "value": value} for day, value in row["path"]]
        out["standings"].append({"as_of": site["as_of"], "contender": row["name"], "value": row["value"],
                                 "after_tax": row["net"], "worst_fall": row["fall"]})
    out["holdings"] = [{"as_of": site["as_of"], "stock": h["stock"], "weight": h["weight"]} for h in site["holdings"]]
    return out


def headers(key):
    # New secret keys are not JWTs and go in apikey only; the older service_role JWT needs both.
    extra = {"Authorization": f"Bearer {key}"} if key.startswith("eyJ") else {}
    return {"apikey": key, "Prefer": "resolution=merge-duplicates,return=minimal", **extra}


def push(url, key, data, session=None):
    session = session or requests.Session()
    for table, rows in data.items():
        for start in range(0, len(rows), BATCH):
            reply = session.post(f"{url.rstrip('/')}/rest/v1/fourfold_{table}", json=rows[start:start + BATCH],
                                 headers=headers(key), timeout=60)
            if reply.status_code >= 300:
                raise RuntimeError(f"Supabase refused {table}: {reply.status_code} {reply.text[:300]}")


def sync(root):
    url, key = os.environ.get("SUPABASE_URL"), os.environ.get("SUPABASE_SECRET_KEY")
    if not url or not key:
        return "Supabase is not configured: nothing copied"
    folder = Path(root) / "paper"
    with paper.exclusive(folder), Ledger(folder / "ledger.sqlite") as ledger:
        site_file = folder / "site.json"
        data = tables(json.loads(site_file.read_text()) if site_file.exists() else None, ledger)
    push(url, key, data)
    return "Copied to Supabase: " + ", ".join(f"{len(rows)} {table}" for table, rows in data.items())


def fingerprint(root):
    """'records hash' of the ledger's chain head, or nothing before the first record."""
    with Ledger(Path(root) / "paper" / "ledger.sqlite") as ledger:
        return f"{ledger.seq} {ledger.head}" if ledger.seq else ""
