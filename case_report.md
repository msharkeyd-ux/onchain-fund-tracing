# Case Report: Harborline Pig-Butchering Fund Trace

All data in this case is synthetic. Addresses, exchanges, and victims are fictional.

## Summary

- 6 victims made 18 payments totaling **$921,625** between 2026-09-01 and 2026-09-21.
- Funds were consolidated, mixed with $420,000 from an unattributed source, then split three ways: an 8-hop peel chain into Northwind Exchange and Halyard OTC, a swap to ETH bridged to Chain B and deposited at Kestrel Exchange, and a deposit into Fogbank Mixer.
- Under the recommended **haircut** rule, **$688,078 (75%)** of victim funds reached a hosted service that can receive a freeze request. FIFO puts it at $746,331 (81%).
- Poison tracing would claim $1,197,849, which is 130% of what victims actually lost. It is shown as a ceiling only.

## Where the money went

| Endpoint | Type | Poison (ceiling) | Haircut (recommended) | FIFO |
|---|---|---:|---:|---:|
| Fogbank Mixer | mixer | $150,000 | $123,057 | $30,000 |
| Halyard OTC | otc broker | $212,085 | $147,064 | $212,085 |
| Kestrel Exchange | exchange deposit | $455,771 | $283,822 | $316,331 |
| Northwind Exchange | exchange deposit | $377,915 | $257,191 | $217,915 |
| Still on-chain (unhosted wallets) | unspent | n/a | $109,195 | $143,775 |
| Swap and bridge fees | fees | $2,078 | $1,294 | $1,519 |

## Why haircut is the number in the freeze requests

The consolidation wallet received victim funds and unrelated funds from an unattributed source. Any tracing rule has to decide how much of each later transfer is victim money.

- **Poison** treats every dollar that touches a tainted wallet as victim money. It double counts: it claims more than the victims lost, so an exchange's counsel can dismiss the request on its face.
- **FIFO** assumes the oldest funds leave first. It is a recognized rule in some courts, but the answer swings on transaction ordering, which a respondent can dispute.
- **Haircut** assigns each transfer the victim share of the wallet balance at that moment. Like FIFO, it never claims more than the victims lost in total. Unlike FIFO, it does not depend on ordering assumptions, so the allocation between exchanges is hard to dispute.

FIFO swings sharply by endpoint here: it puts $30,000 into the mixer where haircut puts $123,057, and it comes in lower than haircut at Northwind. That volatility is exactly what a respondent would attack.

Freeze requests cite the haircut figure and disclose the FIFO figure as an alternative. That keeps the ask credible to the exchange and leaves room to argue for more later.

## How the trail was followed

1. Started from the victim payments in the intake file and identified the two scam deposit wallets.
2. Found the consolidation wallet: the only address receiving sweeps from both scam deposit wallets.
3. Followed a 8-hop peel chain. Each hop peeled 9 to 16 percent to a Northwind deposit address and forwarded the rest. The last hop went to Halyard OTC.
4. Followed the swap by its router reference, not by treating the router as a wallet. The router handles hundreds of unrelated swaps; treating it as a wallet would taint every one of them.
5. Followed the bridge from the Chain A lockbox to the Chain B release by its bridge reference, then traced the Chain B wallet into two Kestrel deposit addresses.
6. Stopped at Fogbank Mixer. Funds entering a mixer cannot be traced reliably on-chain, so that amount is reported as lost to the trail, not guessed.

## Limits

- Attribution labels come from a fictional label set. Halyard OTC is medium confidence and should be confirmed before a request goes out.
- Amounts sitting at exchange deposit addresses may already have been swept to hot wallets. The freeze request asks the exchange to identify and hold the beneficiary account, not a deposit address balance.
- The unattributed source may itself be victim money from other cases. If so, a pooled claim changes the haircut math and should be coordinated with other investigators.

## Recommended actions

1. Send freeze requests to Northwind, Kestrel, and Halyard today (the freeze_request_*.md files).
2. Request KYC, login IP history, and linked accounts for each beneficiary account.
3. Flag the still-unhosted balances for monitoring; any movement into a hosted service is a new freeze opportunity.
4. Share the unattributed source address with partner investigators to test whether it belongs to another case.
