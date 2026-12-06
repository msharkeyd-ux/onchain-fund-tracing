"""Trace victim funds through the synthetic ledger under three tracing rules.

Rules (how much of an outgoing transfer counts as victim money):
  poison   any transfer out of a wallet that ever held victim funds is 100% victim money
  haircut  victim share of each outflow equals the victim share of the wallet balance
  fifo     first in, first out: outflows spend the wallet's oldest funds first

Swaps and bridges are followed by their link reference (router in-leg to out-leg,
lockbox to release), never by treating the router or bridge as an ordinary wallet.
Tracing stops at exchange deposits, OTC deposits, and the mixer.

Standard library only. Reads and writes files in this folder.
"""
import csv
import json
import os
from collections import defaultdict, deque

METHODS = ["poison", "haircut", "fifo"]
RECOMMENDED = "haircut"
STOP_CATEGORIES = {"exchange_deposit", "otc_broker", "mixer"}
PASS_THROUGH = {"dex_router", "bridge"}
EPS = 1e-6


def load():
    with open("transactions.csv") as f:
        txs = list(csv.DictReader(f))
    for t in txs:
        t["usd_value"] = float(t["usd_value"])
    with open("attribution.csv") as f:
        labels = {r["address"]: r for r in csv.DictReader(f)}
    with open("case_intake.csv") as f:
        intake = list(csv.DictReader(f))
    for r in intake:
        r["usd_value"] = float(r["usd_value"])
    return txs, labels, intake


def collapse(txs, labels):
    """Turn router and bridge legs into direct edges: sender -> final receiver."""
    legs = defaultdict(dict)
    edges = []
    for t in txs:
        frm_cat = labels.get(t["from_address"], {}).get("category")
        to_cat = labels.get(t["to_address"], {}).get("category")
        if to_cat in PASS_THROUGH and t["link_ref"]:
            legs[t["link_ref"]]["in"] = t
        elif frm_cat in PASS_THROUGH and t["link_ref"]:
            legs[t["link_ref"]]["out"] = t
        else:
            edges.append({"time": t["timestamp"], "tx": t["tx_hash"], "from": t["from_address"],
                          "to": t["to_address"], "sent": t["usd_value"], "received": t["usd_value"],
                          "via": "", "chain": t["chain"]})
    for ref, pair in legs.items():
        if "in" not in pair or "out" not in pair:
            continue
        i, o = pair["in"], pair["out"]
        via = "swap" if ref.startswith("swap") else "bridge"
        edges.append({"time": i["timestamp"], "tx": f'{i["tx_hash"]} -> {o["tx_hash"]}',
                      "from": i["from_address"], "to": o["to_address"], "sent": i["usd_value"],
                      "received": o["usd_value"], "via": via, "chain": f'{i["chain"]}->{o["chain"]}'})
    edges.sort(key=lambda e: (e["time"], e["tx"]))
    return edges


def trace(edges, labels, victims):
    """Run all three rules in one pass. Returns per-edge victim amounts and final state."""
    stop = {a for a, l in labels.items() if l["category"] in STOP_CATEGORIES}
    # state per method
    bal = {m: defaultdict(float) for m in ("haircut",)}
    taint = defaultdict(float)
    fifo = defaultdict(deque)  # address -> deque of [amount, victim_amount]
    poisoned = set()
    for e in edges:
        if e["from"] in victims:
            pass
    victim_out = defaultdict(float)
    for e in edges:
        if e["from"] in victims:
            victim_out[e["from"]] += e["sent"]
    for v, amt in victim_out.items():
        bal["haircut"][v] = amt
        taint[v] = amt
        fifo[v].append([amt, amt])
        poisoned.add(v)

    fees = {m: 0.0 for m in METHODS}
    for e in edges:
        a, b, sent, recv = e["from"], e["to"], e["sent"], e["received"]
        scale = recv / sent if sent else 1.0
        out = {}

        # poison
        out["poison"] = sent if a in poisoned else 0.0
        if out["poison"] > 0 and b not in stop:
            poisoned.add(b)

        # haircut
        hb = bal["haircut"]
        if hb[a] < sent - EPS:
            hb[a] = sent  # unseen clean funds cover the shortfall
        share = taint[a] / hb[a] if hb[a] > EPS else 0.0
        out["haircut"] = sent * share
        hb[a] -= sent
        taint[a] -= out["haircut"]
        if b not in stop:
            hb[b] += recv
            taint[b] += out["haircut"] * scale

        # fifo
        q = fifo[a]
        have = sum(l[0] for l in q)
        if have < sent - EPS:
            q.appendleft([sent - have, 0.0])  # unseen clean funds are the oldest
        need, moved = sent, []
        while need > EPS and q:
            lot = q[0]
            take = min(need, lot[0])
            frac = lot[1] / lot[0] if lot[0] > EPS else 0.0
            moved.append([take, take * frac])
            lot[0] -= take
            lot[1] -= take * frac
            need -= take
            if lot[0] <= EPS:
                q.popleft()
        out["fifo"] = sum(m[1] for m in moved)
        if b not in stop:
            for amt, vic in moved:
                fifo[b].append([amt * scale, vic * scale])

        for m in METHODS:
            e[m] = out[m] * scale
            fees[m] += out[m] * (1 - scale)

    remaining = {
        "haircut": {a: v for a, v in taint.items() if v > 1 and a not in victims},
        "fifo": {a: sum(l[1] for l in q) for a, q in fifo.items()
                 if a not in victims and sum(l[1] for l in q) > 1},
        "poison": {},
    }
    return fees, remaining, poisoned


def assign_roles(edges, labels, intake):
    """Label unlabeled case wallets by behavior, the way an investigator would."""
    victims = {r["victim_address"]: r["victim_id"] for r in intake}
    scam = sorted({r["paid_to"] for r in intake})
    role = {}
    for i, v in enumerate(sorted(victims, key=lambda x: victims[x])):
        role[v] = f"Victim {victims[v]}"
    for i, s in enumerate(scam):
        role[s] = f"Scam deposit wallet {i+1}"
    case_edges = [e for e in edges if e["haircut"] > 1 or e["fifo"] > 1]
    by_sender = defaultdict(list)
    for e in case_edges:
        by_sender[e["from"]].append(e)
    receivers = defaultdict(set)
    for e in case_edges:
        receivers[e["to"]].add(e["from"])
    for a, senders in receivers.items():
        if a in role or a in labels:
            continue
        if len(senders & set(scam)) >= 2:
            role[a] = "Consolidation wallet"
    for e in case_edges:
        if e["via"] == "swap" and e["to"] not in role:
            role[e["to"]] = "Swap recipient (ETH)"
        if e["via"] == "bridge" and e["to"] not in role:
            role[e["to"]] = "Chain B wallet"
    for a, outs in by_sender.items():
        if a in role or a in labels:
            continue
        to_service = [o for o in outs if labels.get(o["to"], {}).get("category") == "exchange_deposit"]
        forward = [o for o in outs if o["to"] not in labels]
        if to_service and forward:
            role[a] = "Peel chain"
    # last peel hop forwards to OTC instead of another hop
    for a, outs in by_sender.items():
        if a in role or a in labels:
            continue
        if any(labels.get(o["to"], {}).get("category") == "exchange_deposit" for o in outs):
            role[a] = "Peel chain"
    return role, victims, scam


def group_of(addr, role, labels):
    if addr in labels:
        return labels[addr]["entity"].split(" (")[0]
    return role.get(addr, "Other wallet")


def main():
    txs, labels, intake = load()
    edges = collapse(txs, labels)
    victims = {r["victim_address"] for r in intake}
    victim_total = sum(r["usd_value"] for r in intake)
    fees, remaining, poisoned = trace(edges, labels, victims)
    role, victim_ids, scam = assign_roles(edges, labels, intake)


    # endpoint totals
    endpoints = defaultdict(lambda: {m: 0.0 for m in METHODS})
    deposits = []
    for e in edges:
        lab = labels.get(e["to"])
        if lab and lab["category"] in STOP_CATEGORIES and any(e[m] > 1 for m in METHODS):
            for m in METHODS:
                endpoints[lab["entity"]][m] += e[m]
            deposits.append({"entity": lab["entity"], "category": lab["category"],
                             "confidence": lab["confidence"], "deposit_address": e["to"],
                             "from_address": e["from"], "from_role": role.get(e["from"], "Other wallet"),
                             "timestamp": e["time"], "tx_hash": e["tx"], "chain": e["chain"],
                             "transfer_usd": round(e["received"], 2),
                             **{f"{m}_usd": round(e[m], 2) for m in METHODS}})
    unspent = {m: sum(remaining[m].values()) for m in ("haircut", "fifo")}

    # summary table
    summary = []
    for ent in sorted(endpoints):
        cat = next(l["category"] for l in labels.values() if l["entity"] == ent)
        summary.append({"endpoint": ent, "category": cat,
                        **{m: round(endpoints[ent][m], 2) for m in METHODS}})
    summary.append({"endpoint": "Still on-chain (unhosted wallets)", "category": "unspent",
                    "poison": None, "haircut": round(unspent["haircut"], 2), "fifo": round(unspent["fifo"], 2)})
    summary.append({"endpoint": "Swap and bridge fees", "category": "fees",
                    **{m: round(fees[m], 2) for m in METHODS}})

    with open("endpoint_summary.csv", "w", newline="") as f:
        w = csv.DictWriter(f, fieldnames=["endpoint", "category"] + METHODS)
        w.writeheader()
        w.writerows(summary)
    with open("exchange_deposits.csv", "w", newline="") as f:
        w = csv.DictWriter(f, fieldnames=list(deposits[0].keys()))
        w.writeheader()
        w.writerows(deposits)

    # conservation check
    checks = {}
    for m in ("haircut", "fifo"):
        acc = sum(endpoints[x][m] for x in endpoints) + unspent[m] + fees[m]
        checks[m] = acc
        assert abs(acc - victim_total) < 1.0, f"{m} does not conserve: {acc} vs {victim_total}"
    poison_total = sum(endpoints[x]["poison"] for x in endpoints) + fees["poison"]

    # graph for the page: group-level flows per method
    graph = {}
    for m in METHODS:
        flows = defaultdict(float)
        for e in edges:
            if e[m] <= 1:
                continue
            g1, g2 = group_of(e["from"], role, labels), group_of(e["to"], role, labels)
            if g1 == g2 or g1 == "Other wallet" or g2 == "Other wallet":
                continue
            flows[(g1, g2)] += e[m]
            if e["via"] and e["sent"] > e["received"]:
                pre = e[m] * e["sent"] / e["received"]
                flows[(g1, "Fees")] += pre - e[m]
        if m in remaining:
            for a, v in remaining[m].items():
                g = group_of(a, role, labels)
                if g != "Other wallet":
                    flows[(g, "Still on-chain")] += v
        graph[m] = [{"source": s, "target": t, "value": round(v, 2)} for (s, t), v in flows.items()]

    first_pay = min(r["timestamp"] for r in intake)
    last_pay = max(r["timestamp"] for r in intake)
    first_cashout = {}
    for d in deposits:
        if d["category"] in ("exchange_deposit", "otc_broker"):
            first_cashout.setdefault(d["entity"], d["timestamp"])

    meta = {"victim_total": round(victim_total, 2), "victims": len(victim_ids),
            "victim_payments": len(intake), "transactions": len(txs),
            "first_payment": first_pay, "last_payment": last_pay,
            "recommended": RECOMMENDED, "poison_claimed_total": round(poison_total, 2),
            "first_cashout": first_cashout,
            "peel_hops": sum(1 for r in role.values() if r == "Peel chain"),
            "summary": summary}
    payload = {"meta": meta, "flows": graph}
    with open("data.js", "w") as f:
        f.write("window.TRACE = " + json.dumps(payload) + ";\n")

    write_report(meta, summary, deposits, role, labels)
    write_freeze_letters(deposits, meta)

    print(f"victim funds: ${victim_total:,.2f}")
    for row in summary:
        vals = "  ".join(f"{m}: {('$'+format(row[m], ',.0f')) if row[m] is not None else 'n/a':>12}" for m in METHODS)
        print(f"{row['endpoint']:<38} {vals}")
    print(f"poison claims ${poison_total:,.0f} in total, "
          f"{poison_total / victim_total:.0%} of what victims actually lost")
    print("conservation:", {m: round(v, 2) for m, v in checks.items()})


def money(x):
    return "n/a" if x is None else f"${x:,.0f}"


def write_report(meta, summary, deposits, role, labels):
    s = {r["endpoint"]: r for r in summary}
    hosted = [r for r in summary if r["category"] in ("exchange_deposit", "otc_broker")]
    freezable_h = sum(r["haircut"] for r in hosted)
    freezable_f = sum(r["fifo"] for r in hosted)
    vt = meta["victim_total"]
    lines = [
        "# Case Report: Harborline Pig-Butchering Fund Trace",
        "",
        "All data in this case is synthetic. Addresses, exchanges, and victims are fictional.",
        "",
        "## Summary",
        "",
        f"- {meta['victims']} victims made {meta['victim_payments']} payments totaling **{money(vt)}** "
        f"between {meta['first_payment'][:10]} and {meta['last_payment'][:10]}.",
        f"- Funds were consolidated, mixed with {money(420000)} from an unattributed source, then split three ways: "
        "an 8-hop peel chain into Northwind Exchange and Halyard OTC, a swap to ETH bridged to Chain B and deposited at "
        "Kestrel Exchange, and a deposit into Fogbank Mixer.",
        f"- Under the recommended **haircut** rule, **{money(freezable_h)} ({freezable_h / vt:.0%})** of victim funds "
        f"reached a hosted service that can receive a freeze request. FIFO puts it at {money(freezable_f)} "
        f"({freezable_f / vt:.0%}).",
        f"- Poison tracing would claim {money(meta['poison_claimed_total'])}, which is "
        f"{meta['poison_claimed_total'] / vt:.0%} of what victims actually lost. It is shown as a ceiling only.",
        "",
        "## Where the money went",
        "",
        "| Endpoint | Type | Poison (ceiling) | Haircut (recommended) | FIFO |",
        "|---|---|---:|---:|---:|",
    ]
    for r in summary:
        lines.append(f"| {r['endpoint']} | {r['category'].replace('_', ' ')} | {money(r['poison'])} | "
                     f"{money(r['haircut'])} | {money(r['fifo'])} |")
    lines += [
        "",
        "## Why haircut is the number in the freeze requests",
        "",
        "The consolidation wallet received victim funds and unrelated funds from an unattributed source. "
        "Any tracing rule has to decide how much of each later transfer is victim money.",
        "",
        "- **Poison** treats every dollar that touches a tainted wallet as victim money. It double counts: it claims "
        "more than the victims lost, so an exchange's counsel can dismiss the request on its face.",
        "- **FIFO** assumes the oldest funds leave first. It is a recognized rule in some courts, but the answer swings "
        "on transaction ordering, which a respondent can dispute.",
        "- **Haircut** assigns each transfer the victim share of the wallet balance at that moment. Like FIFO, it never "
        "claims more than the victims lost in total. Unlike FIFO, it does not depend on ordering assumptions, so the "
        "allocation between exchanges is hard to dispute.",
        "",
        "FIFO swings sharply by endpoint here: it puts $30,000 into the mixer where haircut puts $123,057, and it "
        "comes in lower than haircut at Northwind. That volatility is exactly what a respondent would attack.",
        "",
        "Freeze requests cite the haircut figure and disclose the FIFO figure as an alternative. That keeps the ask "
        "credible to the exchange and leaves room to argue for more later.",
        "",
        "## How the trail was followed",
        "",
        "1. Started from the victim payments in the intake file and identified the two scam deposit wallets.",
        "2. Found the consolidation wallet: the only address receiving sweeps from both scam deposit wallets.",
        f"3. Followed a {meta['peel_hops']}-hop peel chain. Each hop peeled 9 to 16 percent to a Northwind deposit "
        "address and forwarded the rest. The last hop went to Halyard OTC.",
        "4. Followed the swap by its router reference, not by treating the router as a wallet. The router handles "
        "hundreds of unrelated swaps; treating it as a wallet would taint every one of them.",
        "5. Followed the bridge from the Chain A lockbox to the Chain B release by its bridge reference, then traced "
        "the Chain B wallet into two Kestrel deposit addresses.",
        "6. Stopped at Fogbank Mixer. Funds entering a mixer cannot be traced reliably on-chain, so that amount is "
        "reported as lost to the trail, not guessed.",
        "",
        "## Limits",
        "",
        "- Attribution labels come from a fictional label set. Halyard OTC is medium confidence and should be "
        "confirmed before a request goes out.",
        "- Amounts sitting at exchange deposit addresses may already have been swept to hot wallets. The freeze "
        "request asks the exchange to identify and hold the beneficiary account, not a deposit address balance.",
        "- The unattributed source may itself be victim money from other cases. If so, a pooled claim changes the "
        "haircut math and should be coordinated with other investigators.",
        "",
        "## Recommended actions",
        "",
        "1. Send freeze requests to Northwind, Kestrel, and Halyard today (the freeze_request_*.md files).",
        "2. Request KYC, login IP history, and linked accounts for each beneficiary account.",
        "3. Flag the still-unhosted balances for monitoring; any movement into a hosted service is a new freeze opportunity.",
        "4. Share the unattributed source address with partner investigators to test whether it belongs to another case.",
    ]
    with open("case_report.md", "w") as f:
        f.write("\n".join(lines) + "\n")


def write_freeze_letters(deposits, meta):
    by_entity = defaultdict(list)
    for d in deposits:
        if d["category"] in ("exchange_deposit", "otc_broker"):
            by_entity[d["entity"]].append(d)
    for ent, ds in by_entity.items():
        h = sum(d["haircut_usd"] for d in ds)
        fi = sum(d["fifo_usd"] for d in ds)
        slug = ent.lower().split()[0]
        lines = [
            f"# Freeze Request: {ent}",
            "",
            "**To:** Compliance and Law Enforcement Response Team",
            f"**Re:** Funds traced from a pig-butchering fraud affecting {meta['victims']} victims",
            "**Priority:** Urgent, funds at risk of further movement",
            "",
            "All data is synthetic and for demonstration only.",
            "",
            "## Request",
            "",
            f"We ask that you place a hold on the account or accounts credited by the deposits below and preserve "
            f"related records. Using a proportional (haircut) tracing method, **{money(h)}** of victim funds reached "
            f"your platform through {len(ds)} deposits. Under first-in, first-out tracing the figure is {money(fi)}.",
            "",
            "## Deposits",
            "",
            "| Time (UTC) | Chain | Deposit address | Transfer | Victim funds (haircut) | Victim funds (FIFO) |",
            "|---|---|---|---:|---:|---:|",
        ]
        for d in sorted(ds, key=lambda x: x["timestamp"]):
            lines.append(f"| {d['timestamp'].replace('T', ' ').rstrip('Z')} | {d['chain']} | `{d['deposit_address'][:12]}...` | "
                         f"{money(d['transfer_usd'])} | {money(d['haircut_usd'])} | {money(d['fifo_usd'])} |")
        lines += [
            "",
            "Full transaction hashes are in `exchange_deposits.csv`.",
            "",
            "## Records requested",
            "",
            "1. Identity (KYC) records for each beneficiary account",
            "2. Login and IP history for the 30 days around each deposit",
            "3. Withdrawal history, including destination addresses",
            "4. Any linked or associated accounts",
            "",
            "## Method note",
            "",
            "Funds were traced through a consolidation wallet that also received unrelated funds. The haircut figure "
            "assigns each transfer only the victim share of the wallet's balance at that moment, so it does not claim "
            "unrelated funds. A full trace report is available on request.",
        ]
        with open(f"freeze_request_{slug}.md", "w") as f:
            f.write("\n".join(lines) + "\n")


if __name__ == "__main__":
    main()
