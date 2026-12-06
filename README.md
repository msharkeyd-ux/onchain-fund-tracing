# On-Chain Fund Tracing: A Pig-Butchering Case Study

**Live walkthrough:** https://msharkeyd-ux.github.io/onchain-fund-tracing/

![Interactive walkthrough: where the victim funds went under each tracing rule](screenshot.png)

Six victims of a fictional pig-butchering ring lost $921,625. The ring consolidated their payments, mixed them with $420,000 from an unattributed source, and laundered the result three ways: an 8-hop peel chain into an exchange and an OTC desk, a swap to ETH bridged to a second chain, and a mixer.

This repo traces every dollar, shows how much reached services that can receive a freeze request, and drafts the freeze letters. The interesting part is the judgment call: the answer to "how much can we freeze?" depends on the tracing rule, and picking the wrong one gets a request dismissed.

All data is synthetic. Every address, exchange, victim, and amount is fictional.

## Results

| Where the victim funds went | Poison (ceiling) | Haircut (recommended) | FIFO |
|---|---:|---:|---:|
| Northwind Exchange | $377,915 | $257,191 | $217,915 |
| Kestrel Exchange | $455,771 | $283,822 | $316,331 |
| Halyard OTC | $212,085 | $147,064 | $212,085 |
| **Reached a hosted service** | **$1,045,771** | **$688,078 (75%)** | **$746,331 (81%)** |
| Fogbank Mixer (trail ends) | $150,000 | $123,057 | $30,000 |
| Still in unhosted wallets | n/a | $109,195 | $143,775 |
| Swap and bridge fees | $2,078 | $1,294 | $1,519 |

Poison tracing claims $1,197,849 in total, 130% of what the victims actually lost. Haircut and FIFO both account for exactly $921,625, checked by a conservation assertion on every run.

## The judgment call

The consolidation wallet held victim money and outside money. Each rule decides differently how much of every later transfer belongs to the victims:

- **Poison** counts every dollar that touches a tainted wallet. It over-claims, so an exchange's counsel can dismiss the request on its face. Reported as a ceiling only.
- **FIFO** spends the oldest funds first. It conserves the total, but its split between endpoints depends on ordering. Here it puts $30,000 into the mixer where haircut puts $123,057, and it moves Halyard's figure by $65,000. A respondent would challenge that swing.
- **Haircut** gives each transfer the victim share of the wallet's balance at that moment. It conserves the total and does not depend on ordering.

The freeze letters cite the haircut figure and disclose FIFO as an alternative. That keeps the ask credible and leaves room to argue for more.

## Tracing decisions that matter

- **Routers are not wallets.** The swap router handles hundreds of unrelated swaps. The trace follows the case swap by its reference (router in-leg to out-leg). Treating the router as a wallet would falsely taint every other user.
- **Bridges are followed across chains** by matching the Chain A lockbox deposit to the Chain B release.
- **Peel chains are identified by behavior:** a wallet that sends a small slice to an exchange and forwards the rest.
- **The trail stops at the mixer.** That amount is reported as lost to the trail, not guessed.
- **Unseen funds are treated as clean.** If a wallet spends more than the trace saw it receive, the gap is assumed to be outside money, which keeps every figure conservative.

## What's in the repo

| File | What it is |
|---|---|
| `index.html` | The interactive walkthrough served on GitHub Pages (data in `data.js`) |
| `make_sample_chain.py` | Builds the synthetic two-chain ledger: 2,471 transfers, case flows hidden in noise |
| `trace_funds.py` | Runs all three tracing rules in one pass, labels wallets by behavior, writes every output |
| `case_report.md` | Investigator's report: summary, method choice, how the trail was followed, limits, next actions |
| `freeze_request_northwind.md`, `freeze_request_kestrel.md`, `freeze_request_halyard.md` | Freeze request letters for each hosted service |
| `exchange_deposits.csv` | Every deposit into a hosted service with full transaction hashes and per-rule amounts |
| `endpoint_summary.csv` | Where the victim funds ended up under each rule |
| `transactions.csv`, `attribution.csv`, `case_intake.csv` | The synthetic ledger, service labels, and victim intake |

## Run it

Python 3.9 or later, standard library only.

```
python3 make_sample_chain.py
python3 trace_funds.py
```

Both scripts are deterministic, so the numbers above reproduce exactly. Open `index.html` in a browser to view the walkthrough locally.

## Limits

- Attribution labels come from a fictional label set. Halyard OTC is medium confidence and would need confirmation before a real request.
- Exchange deposit addresses are usually swept to hot wallets. The letters ask the exchange to hold the beneficiary account, not a deposit address balance.
- The unattributed source could be money from other victims. If so, a pooled claim changes the haircut math and should be coordinated across cases.
- Real investigations use commercial attribution data and graph tooling. This project demonstrates the reasoning, not a production tracer.

## About

Built by Michael Sharkey, CFE, a fraud investigator who traces money movement in international fraud cases. [LinkedIn](https://www.linkedin.com/in/michaelsharkey-) | [Other projects](https://github.com/msharkeyd-ux)
