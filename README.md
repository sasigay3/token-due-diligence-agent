# Token Due-Diligence Agent

An AI-agent-style CLI that produces a **source-cited due-diligence memo** for any
Solana token. Give it a mint address (or a CoinGecko coin id) and it gathers live
market, liquidity, holder and security data, applies a deterministic red-flag
rule set, and writes a Markdown memo in which **every figure carries its source
endpoint and fetch timestamp**. Data the free APIs don't provide is marked
"unavailable (paid-tier)" — never estimated, never fabricated.

Built for the CoinGecko **"Long Tail"** hackathon on Superteam Earn
(**AI Agents** track).

## What it produces

Sections: Snapshot · Liquidity & Pools · Holders & Security Flags ·
Category Comparables · Red Flags · Verdict (rule-based risk score) · Sources.

See [`examples/bonk-memo.md`](examples/bonk-memo.md) — a real memo generated
live on 2026-12-05 for BONK (free tier), and
[`examples/bonk-memo-v2.md`](examples/bonk-memo-v2.md) — the same token
regenerated the same day with the CoinGecko **Analyst (Pro) plan** connected:
it adds the full top-holder list (the Pro list's combined top-10 share,
40.75%, exactly matches the free tier's distribution aggregate — a built-in
cross-check) and a 30-day holder-count history (1,027,347 → 1,015,166,
−1.19%).

## Sample output (excerpt)

Terminal run (BONK, 2026-12-05, free tier, no API key):

```console
$ python agent.py DezXAZ8z7PnrnRJjz3wXBoRgixCa6xjnB7YaB1pPB263
Fetching GeckoTerminal token data ... ok
Fetching token info (holders & security flags) ... ok
Fetching top pools ... ok
Resolving CoinGecko coin id: bonk
Fetching markets, 30d chart, category comparables ... ok
Memo written to output/BONK-memo.md
```

Excerpt from the generated memo ([full memo](examples/bonk-memo.md)):

```markdown
# Due-Diligence Memo — Bonk (BONK)

- **Solana mint:** `DezXAZ8z7PnrnRJjz3wXBoRgixCa6xjnB7YaB1pPB263`
- **CoinGecko id:** `bonk`
- **Generated:** 2026-12-05T06:03:07Z UTC by longtail-dd-agent v1

## Snapshot

| Metric | Value |
|---|---|
| Price (USD) | $0.00000176 |
| Market cap (USD) | $154,591,040.00 |
| Market cap rank (CoinGecko) | 164 |
| 24h change | -12.12% |
| 30d change (computed from daily closes) | -37.47% |
| All-time high | $0.00005825 (-96.98% from ATH, 2024-11-19) |

## Holders & Security Flags

- **GeckoTerminal gt_score:** 59.6/100
- **Holder count:** 1,015,135
- **Holder distribution:** top 10 hold 40.7519%, 11–20 hold 9.8518%, rest hold 38.0082%
- **Mint authority still active:** no
- **Freeze authority still active:** no
- **Developer holding:** 0.0%

## Red Flags

- **[MEDIUM]** Tracked DEX liquidity is under 0.5% of market cap.
- **[LOW]** Price is 97.0% below its all-time high (2024-11-19).

## Verdict

- **Rule-based risk score:** 84/100
- **Assessment:** LOWER RISK on verifiable on-chain/market data — no structural flags; market risk remains.
```

Every figure in the full memo is followed by its source endpoint and fetch
timestamp; data the free APIs don't provide is marked
**unavailable (paid-tier)** instead of being estimated.

## Setup

```bash
pip install requests        # Python 3.10+, the only dependency
cp .env.example .env        # optional: add a free CoinGecko demo API key
```

No API key is required. Without one, the agent uses the CoinGecko public
(free) tier with built-in pacing and 429 backoff.

## Run

```bash
# By Solana mint address
python agent.py DezXAZ8z7PnrnRJjz3wXBoRgixCa6xjnB7YaB1pPB263

# By CoinGecko coin id (Solana mint is resolved automatically)
python agent.py jupiter-exchange-solana

# Explicit output path / stdout
python agent.py bonk --output examples/bonk-memo.md
python agent.py bonk --stdout
```

Default output: `output/<SYMBOL>-memo.md`. A full run takes ~20–40 seconds
because free-tier requests are deliberately paced.

## How CoinGecko API is used

CoinGecko data is the backbone of the memo — every section is driven by it:

| Endpoint | Used for |
|---|---|
| `GET /api/v3/coins/markets?ids=<id>` | Price, market cap, FDV, rank, 24h volume/change, ATH, supply |
| `GET /api/v3/coins/<id>` | Category membership, Solana platform address (mint resolution), genesis date |
| `GET /api/v3/coins/<id>/market_chart?days=30` | 30d change and daily volatility, computed deterministically from daily closes |
| `GET /api/v3/coins/categories/list` + `/coins/markets?category=<id>` | Same-category comparables (largest peers by market cap) |
| GeckoTerminal `GET /api/v2/networks/solana/tokens/<mint>` | On-chain price, FDV, 24h DEX volume; resolves mint → CoinGecko coin id |
| GeckoTerminal `GET /api/v2/networks/solana/tokens/<mint>/info` | gt_score & breakdown, holder count and distribution, mint/freeze authority, honeypot flag, developer holding |
| GeckoTerminal `GET /api/v2/networks/solana/tokens/<mint>/pools` | Top pools: reserve (liquidity), 24h volume, buy/sell counts, pool age, DEX |

GeckoTerminal is CoinGecko's on-chain data product; its public API is free and
needs no key. If `COINGECKO_API_KEY` is set (free demo key), it is sent as the
`x-cg-demo-api-key` header to the CoinGecko API for higher rate limits.

**CoinGecko Pro (Analyst plan) — v2.** When the Muse `custom.coingecko`
connector is present, the agent additionally calls Pro endpoints through the
connector's `cg.py` helper (the registered key is injected by surrogate; the
agent never reads or stores it; path overridable via `CG_PRO_HELPER`):

| Pro endpoint | Used for |
|---|---|
| `GET /api/v3/onchain/networks/solana/tokens/<mint>/top_holders` | Full top-holder list: rank, address, label, share %, USD value |
| `GET /api/v3/onchain/networks/solana/tokens/<mint>/holders_chart?days=30` | 30d holder-count history (daily): trend, range, % change |
| `GET /api/v3/onchain/networks/solana/tokens/<mint>/info` | Pro token info; backfills gt_score / holder / authority fields if the free info call misses them |

If the helper is absent or a Pro call fails, the memo simply falls back to
the free tier and says so. (One integration quirk, documented for honesty:
the helper caps its printed output at 4,000 characters, so Pro list
responses larger than that arrive truncated and are treated as unavailable —
the three endpoints above were chosen because their responses fit, with
`days=30` keeping the holder chart at daily resolution.)

**Free-tier limits hit in v1** (marked in the memo, not faked): full top-holder
address lists and holder-history series, and CoinGecko's on-chain megafilter /
security endpoints, require a paid Analyst+ plan — v2 closes the first two via
the Pro tier above. GeckoTerminal's free
`total_reserve_in_usd` aggregate field returned implausible values during
testing, so the agent computes combined liquidity by summing the per-pool
reserves it actually fetched.

## How Solana is used

- The token is identified by its **Solana mint address**; all on-chain data is
  queried on the `solana` network via GeckoTerminal.
- Solana-specific security properties are first-class memo items: whether the
  **mint authority** and **freeze authority** are still active, pool creation
  dates and DEX distribution across Solana DEXes (Orca, Meteora, Raydium, …),
  and holder concentration of the Solana token.
- A CoinGecko coin id can be given instead of a mint: the agent resolves the
  Solana contract address from the coin's `platforms.solana` field.

## Roadmap

- ✅ Analyst (Pro) tier wired in (v2): top-holder list, holder-history chart,
  Pro token info — see above.
- Program-level verification of mint/freeze authority via a Solana RPC
  (`getAccountInfo` on the mint), independent of any aggregator.
- Megafilter-based new-pool screening (the megafilter endpoint itself is
  integrated in the sister Analytics project; its list responses exceed the
  connector helper's output cap, so per-token screening uses the endpoints
  above instead).
- LLM-written narrative on top of the same cited data assembly (analysis is
  deliberately deterministic/templates so judges can verify every number).
- Batch mode: screen a list of mints and rank by risk score.

## Disclaimer

Data summary tool for research. Not investment advice.
