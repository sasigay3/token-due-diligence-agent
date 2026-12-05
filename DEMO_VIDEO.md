# Demo Video Plan — Token Due-Diligence Agent

**Length:** ≤ 3:00 · **Format:** terminal screen recording of a real agent run
plus the generated memo (`examples/bonk-memo.md`, or a fresh run) rendered in a
Markdown viewer. Figures below are from the real BONK memo generated
2026-12-05; if you re-run live for the recording, read the numbers off the
fresh memo.

## Storyboard

| Time | On screen | What happens |
|---|---|---|
| 0:00–0:20 | Terminal, empty prompt; the BONK mint address pasted in | Title overlay: "Token Due-Diligence Agent". Show the one command that does everything. |
| 0:20–0:55 | Terminal: `python agent.py DezXAZ8z7PnrnRJjz3wXBoRgixCa6xjnB7YaB1pPB263` running (pace/sped-up) | The agent's fetch steps scroll by: GeckoTerminal token data, token info, top pools, CoinGecko markets, 30d chart, category comparables — ending with "Memo written to output/BONK-memo.md". |
| 0:55–1:30 | The memo, Snapshot + Liquidity & Pools sections | Scroll the snapshot table (price, $154.6M market cap, rank 164, −37.5% over 30d) and the pools table; pause on a source line showing endpoint + fetch timestamp under the table. |
| 1:30–2:05 | The memo, Holders & Security Flags section | Highlight: 1,015,135 holders, top-10 at 40.75%, gt_score 59.6, mint authority: no, freeze authority: no, developer holding 0.0% — and the "unavailable (paid-tier)" note for what free data can't prove. |
| 2:05–2:35 | The memo, Category Comparables + Red Flags + Verdict | Show BONK vs DOGE/SHIB/PEPE table, the two flags (MEDIUM: DEX liquidity 0.44% of market cap; LOW: −97% from ATH), and the verdict: risk score 84/100. |
| 2:35–3:00 | Terminal again + README on screen | Show the second input mode — `python agent.py jupiter-exchange-solana` resolving a coin id to its Solana mint — then end on the README / repo link. |

## Narration script (English, ready to record)

**0:00–0:20**
"Before you buy any Solana token, you should be able to answer a few basic questions about it. The Token Due-Diligence Agent answers them for you — and shows its sources for every single number."

**0:20–0:55**
"You give it one thing: a Solana mint address. Here is BONK. The agent goes to work — it pulls the token's market data, its liquidity pools, its holder and security info from CoinGecko and GeckoTerminal, resolves the CoinGecko coin, fetches thirty days of price history and its category peers. About thirty seconds later, it writes a complete due-diligence memo."

**0:55–1:30**
"Here is the snapshot: BONK at a 154 million dollar market cap, rank 164, down thirty-seven percent over thirty days. Below it, the liquidity picture across its Solana pools. And notice this line under every table — the exact API endpoint and the time it was fetched. If a number is in this memo, you can trace it back to the response it came from."

**1:30–2:05**
"Now the part that actually keeps you safe. Holders: just over one million, but the top ten hold forty point seven percent. Security: the mint authority is inactive, so supply can't be inflated; the freeze authority is inactive, so holders can't be frozen; the developer holds zero percent. And where the free data runs out — like the full holder address list — the memo says so, instead of guessing."

**2:05–2:35**
"The agent compares BONK with its meme-category peers, then applies a fixed rule set. Two flags: tracked DEX liquidity is under half a percent of market cap, and the price is ninety-seven percent below its all-time high. Verdict: a rule-based risk score of eighty-four out of one hundred — lower risk on everything that can be verified on-chain, with market risk still very real."

**2:35–3:00**
"It also works in reverse — give it a CoinGecko coin id and it finds the Solana mint for you. No key required, one dependency, and every memo fully cited. The Token Due-Diligence Agent, built on the CoinGecko API for the Long Tail hackathon. Thank you."

## Recording notes

- Record the terminal at a large font size (≥ 18pt) at 1080p; a full free-tier run takes ~20–40s, so record it raw and speed up the fetch segment to fit 0:20–0:55.
- Render the memo in any Markdown preview (GitHub, VS Code, browser) rather than raw text for the middle segments.
- Script is ~440 words (≈2:55 at a calm pace) — keep total runtime under 3:00.
