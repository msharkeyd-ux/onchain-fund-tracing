"""Generate a synthetic two-chain ledger for the Harborline pig-butchering case.

Everything here is fictional: addresses, entities, exchanges, and amounts.
Standard library only. Deterministic (SEED) so results reproduce exactly.

Writes:
  transactions.csv   every transfer on both chains, case flows mixed with noise
  attribution.csv    labels for known services (exchanges, OTC, mixer, router, bridge)
  case_intake.csv    the victim payments reported to the investigator
"""
import csv
import hashlib
import os
import random
from datetime import datetime, timedelta

SEED = 11
START = datetime(2026, 9, 1, 8, 0, 0)
NOISE_TRANSFERS = 1800
NOISE_SWAPS = 220
NOISE_EXCHANGE_DEPOSITS = 160
BRIDGE_FEE = 0.001
ETH_USD = 2500.0

rng = random.Random(SEED)
rows = []
_tx_counter = 0


def addr(tag):
    """Deterministic fake address from a tag."""
    return "0x" + hashlib.sha256(tag.encode()).hexdigest()[:40]


def txhash():
    global _tx_counter
    _tx_counter += 1
    return "0x" + hashlib.sha256(f"tx{SEED}-{_tx_counter}".encode()).hexdigest()


def add(t, chain, frm, to, asset, amount_usd, ref=""):
    native = amount_usd if asset == "USDT" else amount_usd / ETH_USD
    rows.append({
        "tx_hash": txhash(),
        "timestamp": t.strftime("%Y-%m-%dT%H:%M:%SZ"),
        "chain": chain,
        "from_address": frm,
        "to_address": to,
        "asset": asset,
        "amount": round(native, 6),
        "usd_value": round(amount_usd, 2),
        "link_ref": ref,
    })


# ---- known services -------------------------------------------------------
NORTHWIND = [addr(f"northwind-deposit-{i}") for i in range(1, 5)]
KESTREL = [addr(f"kestrel-deposit-{i}") for i in range(1, 3)]
HALYARD = addr("halyard-otc-deposit")
FOGBANK = addr("fogbank-mixer-pool")
ROUTER = addr("swap-router-v3")
BRIDGE_IN = addr("arcbridge-lockbox-chainA")
BRIDGE_OUT = addr("arcbridge-release-chainB")

attribution = (
    [(a, "Northwind Exchange", "exchange_deposit", "high") for a in NORTHWIND]
    + [(a, "Kestrel Exchange", "exchange_deposit", "high") for a in KESTREL]
    + [(HALYARD, "Halyard OTC", "otc_broker", "medium"),
       (FOGBANK, "Fogbank Mixer", "mixer", "high"),
       (ROUTER, "SwapRouter v3", "dex_router", "high"),
       (BRIDGE_IN, "Arcbridge (Chain A lockbox)", "bridge", "high"),
       (BRIDGE_OUT, "Arcbridge (Chain B release)", "bridge", "high")]
)

# ---- case actors (unlabeled; the investigator has to work these out) -------
VICTIMS = [addr(f"victim-{i}") for i in range(1, 7)]
SCAM = [addr("scam-deposit-1"), addr("scam-deposit-2")]
CONSOL = addr("consolidation-1")
UNATTRIBUTED = addr("unattributed-source-1")
PEEL = [addr(f"peel-{i}") for i in range(1, 9)]
SWAP_OUT = addr("swap-recipient-1")
CHAIN_B = addr("chainB-recipient-1")

# ---- victim payments (week 1 to week 3) ------------------------------------
intake = []
t = START
for v in VICTIMS:
    for _ in range(rng.randint(2, 4)):
        t_pay = START + timedelta(days=rng.uniform(0, 20), hours=rng.uniform(0, 12))
        amt = round(rng.uniform(15000, 95000), 2)
        dest = rng.choice(SCAM)
        add(t_pay, "A", v, dest, "USDT", amt)
        intake.append((v, dest, t_pay, amt))

# The unattributed source pushes funds into the consolidation wallet early,
# so clean and victim funds mix there (this is what makes the methods disagree).
for day, amt in [(2.5, 160000), (6.2, 140000), (13.7, 120000)]:
    add(START + timedelta(days=day), "A", UNATTRIBUTED, CONSOL, "USDT", amt)

# Scam deposit wallets sweep to consolidation every few days.
rows.sort(key=lambda r: r["timestamp"])
balances = {s: 0.0 for s in SCAM}
sweep_times = [START + timedelta(days=d, hours=20) for d in (3, 7, 11, 15, 19, 22)]
for st in sweep_times:
    for r in [r for r in rows if r["to_address"] in SCAM and r.get("_swept") is None
              and r["timestamp"] <= st.strftime("%Y-%m-%dT%H:%M:%SZ")]:
        balances[r["to_address"]] += r["usd_value"]
        r["_swept"] = True
    for s in SCAM:
        if balances[s] > 0:
            add(st, "A", s, CONSOL, "USDT", balances[s])
            balances[s] = 0.0
for r in rows:
    r.pop("_swept", None)

# ---- consolidation wallet spends (day 9 to day 24) --------------------------
consol_in = sum(r["usd_value"] for r in rows if r["to_address"] == CONSOL)

# 1) Peel chain, started twice
t_peel_1 = START + timedelta(days=9, hours=2)
t_peel_2 = START + timedelta(days=23, hours=4)
add(t_peel_1, "A", CONSOL, PEEL[0], "USDT", 330000)
add(t_peel_2, "A", CONSOL, PEEL[0], "USDT", 260000)

# 2) Swap USDT -> ETH through the router, then bridge to chain B
t_swap = START + timedelta(days=16, hours=9)
swap_amt = 520000
add(t_swap, "A", CONSOL, ROUTER, "USDT", swap_amt, ref="swap-case-1")
add(t_swap + timedelta(seconds=14), "A", ROUTER, SWAP_OUT, "ETH", swap_amt * 0.997, ref="swap-case-1")
t_bridge = t_swap + timedelta(hours=5)
bridged = swap_amt * 0.997
add(t_bridge, "A", SWAP_OUT, BRIDGE_IN, "ETH", bridged, ref="bridge-case-1")
add(t_bridge + timedelta(minutes=11), "B", BRIDGE_OUT, CHAIN_B, "ETH", bridged * (1 - BRIDGE_FEE), ref="bridge-case-1")
received_b = bridged * (1 - BRIDGE_FEE)
add(t_bridge + timedelta(hours=7), "B", CHAIN_B, KESTREL[0], "ETH", received_b * 0.55)
add(t_bridge + timedelta(days=1, hours=3), "B", CHAIN_B, KESTREL[1], "ETH", received_b * 0.33)

# 3) Mixer
add(START + timedelta(days=20, hours=1), "A", CONSOL, FOGBANK, "USDT", 150000)

# Peel chain hops: each hop peels 9-16% to an exchange deposit, rest moves on.
def run_peel(t0, amount):
    t_hop = t0
    remaining = amount
    for i in range(len(PEEL)):
        t_hop += timedelta(hours=rng.uniform(3, 14))
        peel_amt = remaining * rng.uniform(0.09, 0.16)
        add(t_hop, "A", PEEL[i], NORTHWIND[i % len(NORTHWIND)], "USDT", peel_amt)
        remaining -= peel_amt
        t_hop += timedelta(minutes=rng.uniform(2, 40))
        if i < len(PEEL) - 1:
            add(t_hop, "A", PEEL[i], PEEL[i + 1], "USDT", remaining)
        else:
            add(t_hop, "A", PEEL[i], HALYARD, "USDT", remaining)

run_peel(t_peel_1, 330000)
run_peel(t_peel_2, 260000)

# ---- noise -------------------------------------------------------------------
noise_wallets = [addr(f"noise-{i}") for i in range(320)]
for _ in range(NOISE_TRANSFERS):
    a, b = rng.sample(noise_wallets, 2)
    t_n = START + timedelta(days=rng.uniform(-5, 30))
    add(t_n, rng.choice("AB"), a, b, rng.choice(["USDT", "ETH"]), rng.lognormvariate(8, 1.4))
for i in range(NOISE_SWAPS):
    a, b = rng.sample(noise_wallets, 2)
    t_n = START + timedelta(days=rng.uniform(-5, 30))
    amt = rng.lognormvariate(9, 1.2)
    add(t_n, "A", a, ROUTER, "USDT", amt, ref=f"swap-noise-{i}")
    add(t_n + timedelta(seconds=12), "A", ROUTER, b, "ETH", amt * 0.997, ref=f"swap-noise-{i}")
for _ in range(NOISE_EXCHANGE_DEPOSITS):
    a = rng.choice(noise_wallets)
    t_n = START + timedelta(days=rng.uniform(-5, 30))
    dest = rng.choice(NORTHWIND + KESTREL + [HALYARD])
    add(t_n, "B" if dest in KESTREL else "A", a, dest, "USDT", rng.lognormvariate(8.5, 1.1))

rows.sort(key=lambda r: (r["timestamp"], r["tx_hash"]))

with open("transactions.csv", "w", newline="") as f:
    w = csv.DictWriter(f, fieldnames=list(rows[0].keys()))
    w.writeheader()
    w.writerows(rows)
with open("attribution.csv", "w", newline="") as f:
    w = csv.writer(f)
    w.writerow(["address", "entity", "category", "confidence"])
    w.writerows(attribution)
with open("case_intake.csv", "w", newline="") as f:
    w = csv.writer(f)
    w.writerow(["victim_id", "victim_address", "paid_to", "timestamp", "usd_value"])
    ids = {v: f"V{i+1}" for i, v in enumerate(VICTIMS)}
    for v, dest, tp, amt in sorted(intake, key=lambda x: x[2]):
        w.writerow([ids[v], v, dest, tp.strftime("%Y-%m-%dT%H:%M:%SZ"), amt])

print(f"transactions: {len(rows)}  victim payments: {len(intake)}  "
      f"victim total: ${sum(x[3] for x in intake):,.2f}  consolidation inflow: ${consol_in:,.2f}")
