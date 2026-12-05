# Superteam Earn Submission — Token Due-Diligence Agent

**Hackathon:** CoinGecko "Long Tail" (Superteam Earn)
**Track:** AI Agents
**Submission deadline:** 2026-12-15 23:59 UTC

> Draft answers for the Superteam Earn submission form. Replace the three
> placeholder links before submitting.

---

## Project name

Token Due-Diligence Agent

## One-line summary

An agent that takes any Solana token mint, gathers live market, liquidity, holder and security data from the CoinGecko API, and writes a due-diligence memo where every single figure is cited to its source endpoint — nothing estimated, nothing fabricated.

## Description

Anyone can paste a Solana token address into a block explorer, but turning the scattered data into a trustworthy risk picture still takes manual work across half a dozen pages — and AI tools that "summarise" tokens routinely invent numbers. The Token Due-Diligence Agent does the research legwork like an analyst agent, with one hard rule: **every figure in the memo carries the API endpoint it came from and the fetch timestamp**, and anything the free APIs don't provide is explicitly marked "unavailable (paid-tier)" rather than guessed.

Give it a Solana mint address (or a CoinGecko coin id — the mint is resolved automatically) and it produces a Markdown memo with:

- **Snapshot** — price, market cap, FDV, rank, 24h volume/change, 30-day change and volatility computed from daily closes, distance from ATH, supply.
- **Liquidity & Pools** — top pools across Solana DEXes with reserve, 24h volume, buy/sell counts and pool age; combined tracked liquidity and liquidity/market-cap ratio.
- **Holders & Security Flags** — holder count and concentration, GeckoTerminal gt_score, and the Solana-specific checks that matter: is the **mint authority** still active? Is the **freeze authority** still active? Honeypot flag and developer holding.
- **Category Comparables** — the token against the largest peers in its own CoinGecko category.
- **Red Flags & Verdict** — a deterministic rule set (no LLM judgement in v1, so judges can verify every trigger) producing a rule-based risk score out of 100.

A real sample memo for BONK, generated live on 2026-12-05, is included in the repo (`examples/bonk-memo.md`): 1,015,135 holders, top-10 holders at 40.75%, mint and freeze authorities both inactive, developer holding 0.0% — flagged for thin tracked DEX liquidity (0.44% of market cap) and a −97% drawdown from ATH, scoring 84/100. The agent runs on the free CoinGecko/GeckoTerminal tiers with built-in pacing and 429 backoff; an optional demo/Analyst key raises rate limits.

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

GeckoTerminal is CoinGecko's on-chain data product. Known free-tier limits (full top-holder address lists, holder-history, megafilter/security endpoints) are declared in the memo itself, not papered over.

## How Solana is used

- The token is identified by its **Solana mint address**; all on-chain data is queried on the `solana` network via GeckoTerminal.
- Solana-specific security properties are first-class memo items: active/inactive **mint authority** and **freeze authority**, pool creation dates and DEX distribution across Solana DEXes (Orca, Meteora, Raydium, …), and holder concentration of the Solana token.
- A CoinGecko coin id can be given instead of a mint: the agent resolves the Solana contract address from the coin's `platforms.solana` field and backfills the on-chain sections.

## What was built during the hackathon window (from 2026-12-01)

Everything in this repository was built from scratch during the hackathon window (project work began 2026-12-05):

- `agent.py` — the CLI agent (only dependency: `requests`): mint/id resolution in both directions, per-host request pacing and exponential backoff on 429/5xx, optional `COINGECKO_API_KEY` support, deterministic data assembly, the red-flag rule set and risk score, and the cited Markdown memo writer.
- `examples/bonk-memo.md` — a real memo generated live from API responses on 2026-12-05 (plus a JUP smoke test via coin id during development).
- README with setup/run steps, an endpoint-by-endpoint "How CoinGecko API is used" table, a "How Solana is used" section, and a sample-output excerpt.

No pre-existing project was extended; there is no "built before 1 Dec" component to declare.

## Links

- **Live demo:** <TODO: paste live demo URL — for this CLI agent, link the repo or a hosted run-through page>
- **Public GitHub repo:** https://github.com/sasigay3/token-due-diligence-agent
- **Demo video (≤ 3 min):** <TODO: paste demo video URL — see DEMO_VIDEO.md for the recording plan>
- **Builder X (Twitter):** https://x.com/p18068482 (@p18068482)
