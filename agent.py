#!/usr/bin/env python3
"""
Token Due-Diligence Agent (CoinGecko "Long Tail" hackathon, AI Agents track)

Input : a Solana token mint address and/or a CoinGecko coin id.
Output: a Markdown due-diligence memo in which every figure carries its
        source (API endpoint URL + fetch timestamp). No number is ever
        invented: anything the free APIs do not provide is explicitly
        marked as unavailable / paid-tier instead of being estimated.

Data sources (all free, no key required):
  * CoinGecko public API      https://api.coingecko.com/api/v3
  * GeckoTerminal public API  https://api.geckoterminal.com/api/v2
    (GeckoTerminal is CoinGecko's on-chain DEX data product.)

An optional COINGECKO_API_KEY (free demo key) is used when present in the
environment or in a local .env file; the agent works fully without it.

Usage:
  python agent.py DezXAZ8z7PnrnRJjz3wXBoRgixCa6xjnB7YaB1pPB263   # by mint
  python agent.py bonk                                            # by coin id
  python agent.py --mint <MINT> --id <CG_ID> --output memo.md
"""

from __future__ import annotations

import argparse
import json
import math
import os
import re
import subprocess
import sys
import time
from datetime import datetime, timezone
from pathlib import Path
from urllib.parse import urlencode

import requests

CG_BASE = "https://api.coingecko.com/api/v3"
GT_BASE = "https://api.geckoterminal.com/api/v2"
NETWORK = "solana"

# Free CoinGecko is rate-limited (~5-15 calls/min from shared IPs).
# Pace requests per host and retry with backoff on 429 / 5xx.
MIN_INTERVAL = {"api.coingecko.com": 3.0, "api.geckoterminal.com": 1.2}
MAX_RETRIES = 4

BASE58_RE = re.compile(r"^[1-9A-HJ-NP-Za-km-z]{32,44}$")


def load_dotenv() -> None:
    """Minimal .env loader (no dependency). Real environment wins."""
    for candidate in (Path.cwd() / ".env", Path(__file__).with_name(".env")):
        if candidate.is_file():
            for line in candidate.read_text(encoding="utf-8").splitlines():
                line = line.strip()
                if not line or line.startswith("#") or "=" not in line:
                    continue
                key, _, value = line.partition("=")
                os.environ.setdefault(key.strip(), value.strip().strip('"').strip("'"))
            break


def utcnow_iso() -> str:
    return datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


class Fetcher:
    """Rate-limit-friendly JSON fetcher that records provenance for every call."""

    def __init__(self, cg_api_key: str | None):
        self.session = requests.Session()
        self.session.headers.update(
            {"User-Agent": "longtail-dd-agent/1.0 (hackathon; contact via repo README)"}
        )
        self.cg_api_key = cg_api_key
        self._last_call: dict[str, float] = {}
        self.sources: list[dict] = []  # {label, url, fetched_at}

    def get_json(self, label: str, url: str, params: dict | None = None):
        """GET JSON with pacing + retries. Returns parsed JSON or None on failure."""
        host = re.sub(r"^https?://", "", url).split("/")[0]
        full_url = url + (("?" + urlencode(params)) if params else "")
        headers = {}
        if "api.coingecko.com" in host and self.cg_api_key:
            headers["x-cg-demo-api-key"] = self.cg_api_key

        for attempt in range(MAX_RETRIES):
            wait = MIN_INTERVAL.get(host, 1.0) - (time.time() - self._last_call.get(host, 0))
            if wait > 0:
                time.sleep(wait)
            try:
                resp = self.session.get(url, params=params, headers=headers, timeout=30)
            except requests.RequestException as exc:  # network hiccup -> backoff
                if attempt == MAX_RETRIES - 1:
                    print(f"[warn] {label}: request failed ({exc})", file=sys.stderr)
                    return None
                time.sleep(2**attempt * 2)
                continue
            self._last_call[host] = time.time()
            if resp.status_code == 200:
                fetched_at = utcnow_iso()
                self.sources.append({"label": label, "url": full_url, "fetched_at": fetched_at})
                try:
                    return resp.json()
                except ValueError:
                    print(f"[warn] {label}: non-JSON response", file=sys.stderr)
                    return None
            if resp.status_code in (429, 500, 502, 503, 504) and attempt < MAX_RETRIES - 1:
                retry_after = resp.headers.get("Retry-After")
                delay = float(retry_after) if retry_after and retry_after.isdigit() else 2**attempt * 5
                print(f"[warn] {label}: HTTP {resp.status_code}, retrying in {delay:.0f}s",
                      file=sys.stderr)
                time.sleep(delay)
                continue
            print(f"[warn] {label}: HTTP {resp.status_code} (giving up)", file=sys.stderr)
            return None
        return None


# ------------------------------------------------------- CoinGecko Pro tier
# When the Muse custom.coingecko connector is present, its helper
# (cg.py) serves CoinGecko Pro API calls with the registered Analyst key
# injected by surrogate — the key itself is never read or stored here.
# Pro unlocks: full top-holder list, holder-count history, Pro token info.
# Everything degrades gracefully to the free tier when the helper is absent.
CG_HELPER = os.environ.get(
    "CG_PRO_HELPER",
    str(Path.home() / "workspace/custom-connectors/custom.coingecko/bin/cg.py"),
)
PRO_BASE = "https://pro-api.coingecko.com"


def cg_pro_get(fetcher: "Fetcher", label: str, path: str):
    """GET a Pro API path via the connector helper. Records provenance in
    fetcher.sources exactly like Fetcher.get_json. Returns parsed JSON or
    None (helper missing, HTTP error, or output truncated by the helper's
    4000-char print cap — callers must treat None as 'unavailable')."""
    if not os.path.exists(CG_HELPER):
        return None
    try:
        proc = subprocess.run(
            [sys.executable, CG_HELPER, "get", path],
            capture_output=True, text=True, timeout=60,
        )
    except Exception as exc:
        print(f"[warn] {label}: helper call failed ({exc})", file=sys.stderr)
        return None
    txt = (proc.stdout or "").strip()
    if not txt:
        return None
    try:
        data = json.loads(txt)
    except ValueError:
        print(f"[warn] {label}: helper output not parseable (truncated?)", file=sys.stderr)
        return None
    if isinstance(data, dict) and "http_error" in data:
        print(f"[warn] {label}: Pro HTTP {data['http_error']}", file=sys.stderr)
        return None
    fetcher.sources.append(
        {"label": label, "url": PRO_BASE + path, "fetched_at": utcnow_iso()}
    )
    return data


# ---------------------------------------------------------------- formatting

def fmt_usd(value, digits=2):
    if value is None:
        return "n/a"
    try:
        v = float(value)
    except (TypeError, ValueError):
        return "n/a"
    if abs(v) >= 1:
        return f"${v:,.{digits}f}"
    if v == 0:
        return "$0"
    # Sub-cent prices (memecoins): fixed decimals, trailing zeros trimmed,
    # never scientific notation.
    s = f"{v:.10f}".rstrip("0")
    return f"${s}"


def fmt_num(value):
    if value is None:
        return "n/a"
    try:
        return f"{float(value):,.0f}"
    except (TypeError, ValueError):
        return "n/a"


def fmt_pct(value, signed=True):
    if value is None:
        return "n/a"
    try:
        v = float(value)
    except (TypeError, ValueError):
        return "n/a"
    return f"{v:+.2f}%" if signed else f"{v:.2f}%"


def src_line(fetcher: Fetcher, *labels: str) -> str:
    parts = []
    for s in fetcher.sources:
        if s["label"] in labels:
            parts.append(f"`GET {s['url']}` — fetched {s['fetched_at']} UTC")
    return "_Source: " + "; ".join(parts) + "_" if parts else ""


# ------------------------------------------------------------------- helpers

def is_mint(text: str) -> bool:
    return bool(BASE58_RE.match(text)) and len(text) >= 32 and not text.islower()


def pct_change(first: float, last: float):
    if not first:
        return None
    return (last - first) / first * 100.0


def daily_volatility(prices: list[float]):
    """Stdev of daily log returns, in %. Deterministic, computed from CG data."""
    if len(prices) < 3:
        return None
    rets = [math.log(b / a) for a, b in zip(prices, prices[1:]) if a and b]
    if len(rets) < 2:
        return None
    mean = sum(rets) / len(rets)
    var = sum((r - mean) ** 2 for r in rets) / (len(rets) - 1)
    return math.sqrt(var) * 100.0


# --------------------------------------------------------------------- agent

def run(args) -> str:
    load_dotenv()
    cg_key = os.environ.get("COINGECKO_API_KEY") or None
    fetcher = Fetcher(cg_key)

    mint = args.mint
    coin_id = args.id
    target = args.target
    if target:
        if args.mint is None and args.id is None:
            if is_mint(target):
                mint = target
            else:
                coin_id = target
        elif args.mint is None:
            mint = target
        elif args.id is None:
            coin_id = target
    if not mint and not coin_id:
        raise SystemExit("Provide a Solana mint address and/or a CoinGecko coin id.")

    generated_at = utcnow_iso()
    gt_token = gt_info = None
    pools: list[dict] = []
    pro_holders = pro_holders_updated = pro_info = None
    holder_history: list = []

    # --- resolve mint <-> coin id, gather GeckoTerminal data ---------------
    if mint:
        gt_token = fetcher.get_json(
            "GeckoTerminal token",
            f"{GT_BASE}/networks/{NETWORK}/tokens/{mint}",
        )
        if gt_token and not coin_id:
            coin_id = (gt_token.get("data", {}).get("attributes", {}) or {}).get("coingecko_coin_id")
        gt_info = fetcher.get_json(
            "GeckoTerminal token info",
            f"{GT_BASE}/networks/{NETWORK}/tokens/{mint}/info",
        )
        pools_resp = fetcher.get_json(
            "GeckoTerminal top pools",
            f"{GT_BASE}/networks/{NETWORK}/tokens/{mint}/pools",
            params={"page": 1},
        )
        if pools_resp:
            pools = pools_resp.get("data", []) or []

        # --- CoinGecko Pro (Analyst) via connector helper, when present ---
        th = cg_pro_get(
            fetcher, "CoinGecko Pro top holders",
            f"/api/v3/onchain/networks/{NETWORK}/tokens/{mint}/top_holders",
        )
        if th:
            attrs = th.get("data", {}).get("attributes", {}) or {}
            pro_holders = attrs.get("holders") or None
            pro_holders_updated = attrs.get("last_updated_at")
        hc = cg_pro_get(
            fetcher, "CoinGecko Pro holder history",
            f"/api/v3/onchain/networks/{NETWORK}/tokens/{mint}/holders_chart?days=30",
        )
        if hc:
            holder_history = (
                hc.get("data", {}).get("attributes", {}) or {}
            ).get("token_holders_list") or []
        pi = cg_pro_get(
            fetcher, "CoinGecko Pro token info",
            f"/api/v3/onchain/networks/{NETWORK}/tokens/{mint}/info",
        )
        if pi:
            pro_info = pi.get("data", {}).get("attributes", {}) or None

    # --- CoinGecko data ------------------------------------------------------
    cg_market = cg_coin = None
    chart_prices: list[float] = []
    if coin_id:
        markets = fetcher.get_json(
            "CoinGecko markets",
            f"{CG_BASE}/coins/markets",
            params={"vs_currency": "usd", "ids": coin_id},
        )
        if markets:
            cg_market = markets[0]
        cg_coin = fetcher.get_json(
            "CoinGecko coin detail",
            f"{CG_BASE}/coins/{coin_id}",
            params={
                "localization": "false", "tickers": "false", "market_data": "false",
                "community_data": "false", "developer_data": "false",
            },
        )
        if cg_coin and not mint:
            mint = ((cg_coin.get("platforms") or {}).get("solana")) or mint
            if mint and gt_token is None:  # backfill GT data now that mint is known
                return run_with_mint(args, mint, coin_id)
        chart = fetcher.get_json(
            "CoinGecko 30d market chart",
            f"{CG_BASE}/coins/{coin_id}/market_chart",
            params={"vs_currency": "usd", "days": 30, "interval": "daily"},
        )
        if chart:
            chart_prices = [p[1] for p in chart.get("prices", [])]

    comparables, comparable_category = fetch_comparables(fetcher, cg_coin, coin_id)

    return build_memo(
        generated_at=generated_at, mint=mint, coin_id=coin_id,
        gt_token=gt_token, gt_info=gt_info, pools=pools,
        cg_market=cg_market, cg_coin=cg_coin, chart_prices=chart_prices,
        comparables=comparables, comparable_category=comparable_category,
        fetcher=fetcher, cg_key_present=bool(cg_key),
        pro_holders=pro_holders, pro_holders_updated=pro_holders_updated,
        holder_history=holder_history, pro_info=pro_info,
    )


def run_with_mint(args, mint, coin_id):
    """Re-run once a coin-id-only lookup revealed the Solana mint."""
    args.mint, args.id, args.target = mint, coin_id, None
    return run(args)


def fetch_comparables(fetcher: Fetcher, cg_coin, coin_id):
    """Same-category comparables via CoinGecko category list + markets."""
    if not cg_coin:
        return [], None
    names = cg_coin.get("categories") or []
    if not names:
        return [], None
    cat_list = fetcher.get_json("CoinGecko category list", f"{CG_BASE}/coins/categories/list")
    if not cat_list:
        return [], None
    by_name = {c["name"].lower(): c["category_id"] for c in cat_list}
    # Prefer a thematic category (e.g. "Meme") over chain/ecosystem buckets
    # ("BNB Chain Ecosystem" -> id "binance-smart-chain" is a chain bucket,
    # not a peer group). Check the category NAME, not just the id.
    thematic = [n for n in names if "ecosystem" not in n.lower()]
    chosen = None
    for name in thematic:  # "Meme" first if the token carries it
        if name.lower() == "meme" and by_name.get(name.lower()):
            chosen = (name, by_name[name.lower()])
            break
    if not chosen:
        for name in thematic:
            cid = by_name.get(name.lower())
            if cid:
                chosen = (name, cid)
                break
    if not chosen:
        for name in names:
            cid = by_name.get(name.lower())
            if cid:
                chosen = (name, cid)
                break
    if not chosen:
        return [], None
    markets = fetcher.get_json(
        "CoinGecko category markets",
        f"{CG_BASE}/coins/markets",
        params={
            "vs_currency": "usd", "category": chosen[1],
            "order": "market_cap_desc", "per_page": 6, "page": 1,
        },
    )
    peers = [m for m in (markets or []) if m.get("id") != coin_id][:5]
    return peers, chosen[0]


# ---------------------------------------------------------------------- memo

def build_memo(**kw) -> str:
    fetcher: Fetcher = kw["fetcher"]
    gt_token = (kw["gt_token"] or {}).get("data", {}).get("attributes", {}) if kw["gt_token"] else {}
    info = (kw["gt_info"] or {}).get("data", {}).get("attributes", {}) if kw["gt_info"] else {}
    mkt = kw["cg_market"] or {}
    coin = kw["cg_coin"] or {}
    pools = kw["pools"] or []
    prices = kw["chart_prices"] or []

    # Pro token info (Analyst) mirrors the GeckoTerminal info schema; use it
    # to backfill anything the free info call did not return.
    pro_info = kw.get("pro_info") or {}
    if pro_info:
        merged = dict(info)
        for key in ("name", "symbol", "gt_score", "gt_score_details", "gt_verified",
                    "holders", "mint_authority", "freeze_authority", "is_honeypot",
                    "developer_holding_percentage", "developer_address",
                    "websites", "twitter_handle"):
            if merged.get(key) in (None, "", {}) and pro_info.get(key) not in (None, "", {}):
                merged[key] = pro_info[key]
        info = merged
    pro_holders = kw.get("pro_holders") or []
    holder_history = kw.get("holder_history") or []
    pro_used = bool(pro_holders or holder_history or pro_info)
    pro_top10_pct = None
    if pro_holders:
        try:
            pro_top10_pct = sum(float(h.get("percentage") or 0) for h in pro_holders[:10])
        except (TypeError, ValueError):
            pro_top10_pct = None

    name = info.get("name") or gt_token.get("name") or mkt.get("name") or kw["coin_id"] or "Unknown token"
    symbol = (info.get("symbol") or gt_token.get("symbol") or mkt.get("symbol") or "?").upper()

    lines: list[str] = []
    lines.append(f"# Due-Diligence Memo — {name} ({symbol})")
    lines.append("")
    lines.append(f"- **Solana mint:** `{kw['mint'] or 'n/a'}`")
    lines.append(f"- **CoinGecko id:** `{kw['coin_id'] or 'not listed on CoinGecko'}`")
    lines.append(f"- **Generated:** {kw['generated_at']} UTC by longtail-dd-agent {'v2' if pro_used else 'v1'}")
    lines.append(f"- **CoinGecko API key:** {'present (demo key header sent)' if kw['cg_key_present'] else 'not set — free public tier used'}")
    if pro_used:
        lines.append("- **CoinGecko Pro (Analyst plan):** connected via the Muse connector — "
                     "top-holder list, 30d holder history and Pro token info are included below.")
    lines.append("")
    lines.append("> Every figure below is copied from a live API response and is followed by its "
                 "source endpoint and fetch time. Figures the available APIs do not provide are "
                 "marked **unavailable** rather than estimated. This memo is a "
                 "data summary, not investment advice.")
    lines.append("")

    # ---- Snapshot -----------------------------------------------------------
    lines.append("## Snapshot")
    lines.append("")
    lines.append("| Metric | Value |")
    lines.append("|---|---|")
    price = mkt.get("current_price", gt_token.get("price_usd"))
    lines.append(f"| Price (USD) | {fmt_usd(price, digits=8 if price and float(price) < 0.01 else 2)} |")
    lines.append(f"| Market cap (USD) | {fmt_usd(mkt.get('market_cap', gt_token.get('market_cap_usd')))} |")
    lines.append(f"| Fully diluted valuation (USD) | {fmt_usd(mkt.get('fully_diluted_valuation', gt_token.get('fdv_usd')))} |")
    lines.append(f"| Market cap rank (CoinGecko) | {mkt.get('market_cap_rank', 'n/a')} |")
    lines.append(f"| 24h trading volume, all markets (USD) | {fmt_usd(mkt.get('total_volume'))} |")
    lines.append(f"| 24h change | {fmt_pct(mkt.get('price_change_percentage_24h'))} |")
    if prices:
        chg30 = pct_change(prices[0], prices[-1])
        lines.append(f"| 30d change (computed from daily closes) | {fmt_pct(chg30)} |")
        vol = daily_volatility(prices)
        lines.append(f"| 30d daily volatility (stdev of log returns) | {fmt_pct(vol, signed=False) if vol else 'n/a'} |")
    lines.append(f"| Circulating supply | {fmt_num(mkt.get('circulating_supply'))} |")
    lines.append(f"| Total supply | {fmt_num(mkt.get('total_supply', gt_token.get('normalized_total_supply')))} |")
    lines.append(f"| All-time high | {fmt_usd(mkt.get('ath'), digits=8 if mkt.get('ath') and float(mkt['ath']) < 0.01 else 2)} "
                 f"({fmt_pct(mkt.get('ath_change_percentage'))} from ATH, {str(mkt.get('ath_date', ''))[:10]}) |")
    genesis = coin.get("genesis_date")
    if genesis:
        lines.append(f"| Genesis / launch date (CoinGecko) | {genesis} |")
    lines.append("")
    s = src_line(fetcher, "CoinGecko markets", "GeckoTerminal token", "CoinGecko 30d market chart",
                 "CoinGecko coin detail")
    if s:
        lines.append(s)
        lines.append("")

    # ---- Liquidity & pools ---------------------------------------------------
    lines.append("## Liquidity & Pools")
    lines.append("")
    if pools:
        total_reserve = 0.0
        total_vol24 = 0.0
        lines.append("| Pool | DEX | Reserve (USD) | 24h volume (USD) | 24h txns (buy/sell) | Created |")
        lines.append("|---|---|---|---|---|---|")
        for p in pools[:5]:
            a = p.get("attributes", {})
            reserve = float(a.get("reserve_in_usd") or 0)
            vol24 = float((a.get("volume_usd") or {}).get("h24") or 0)
            total_reserve += reserve
            total_vol24 += vol24
            tx = (a.get("transactions") or {}).get("h24", {})
            dex_id = ((p.get("relationships") or {}).get("dex") or {}).get("data", {}).get("id", "?")
            lines.append(
                f"| {a.get('name', '?')} | {dex_id} | {fmt_usd(reserve)} | {fmt_usd(vol24)} | "
                f"{tx.get('buys', '?')}/{tx.get('sells', '?')} | {str(a.get('pool_created_at', ''))[:10]} |"
            )
        all_reserve = sum(float(p.get("attributes", {}).get("reserve_in_usd") or 0) for p in pools)
        lines.append("")
        lines.append(f"- **Combined reserve, top {len(pools)} pools returned:** {fmt_usd(all_reserve)}")
        mcap = mkt.get("market_cap") or gt_token.get("market_cap_usd")
        if mcap:
            lines.append(f"- **On-chain DEX liquidity / market cap:** {float(all_reserve) / float(mcap) * 100:.2f}%")
        lines.append(f"- **24h DEX volume, top {min(len(pools), 5)} pools:** {fmt_usd(total_vol24)}")
    else:
        lines.append("No GeckoTerminal pool data returned for this mint (token may have no tracked Solana DEX pools).")
    lines.append("")
    s = src_line(fetcher, "GeckoTerminal top pools")
    if s:
        lines.append(s)
        lines.append("")

    # ---- Holders / security ---------------------------------------------------
    lines.append("## Holders & Security Flags")
    lines.append("")
    holders = info.get("holders") or {}
    if info:
        gt_score_txt = f"{float(info['gt_score']):.1f}/100" if info.get("gt_score") is not None else "n/a"
        gt_details = ""
        if info.get("gt_score_details"):
            d = info["gt_score_details"]
            gt_details = (f" (pool {d.get('pool')}, transactions {d.get('transaction')}, "
                          f"creation {d.get('creation')}, info {d.get('info')}, "
                          f"holders {d.get('holders')})")
        lines.append(f"- **GeckoTerminal gt_score:** {gt_score_txt}{gt_details}")
        lines.append(f"- **gt_verified:** {info.get('gt_verified', 'n/a')}")
        lines.append(f"- **Holder count:** {fmt_num(holders.get('count'))}"
                     f" (as of {holders.get('last_updated', 'n/a')})")
        dist = holders.get("distribution_percentage") or {}
        if dist:
            lines.append(f"- **Holder distribution:** top 10 hold {dist.get('top_10', 'n/a')}%, "
                         f"11–20 hold {dist.get('11_20', 'n/a')}%, 21–40 hold {dist.get('21_40', 'n/a')}%, "
                         f"rest hold {dist.get('rest', 'n/a')}%")
        lines.append(f"- **Mint authority still active:** {info.get('mint_authority', 'n/a')} "
                     "(`no` = supply cannot be inflated by the mint authority, per GeckoTerminal)")
        lines.append(f"- **Freeze authority still active:** {info.get('freeze_authority', 'n/a')} "
                     "(`no` = holders' accounts cannot be frozen by the authority, per GeckoTerminal)")
        lines.append(f"- **Honeypot flag:** {info.get('is_honeypot', 'n/a')}")
        lines.append(f"- **Developer holding:** {info.get('developer_holding_percentage', 'n/a')}% "
                     f"(developer address `{info.get('developer_address', 'n/a')}`)")
        lines.append(f"- **Websites:** {', '.join(info.get('websites') or []) or 'none listed'}"
                     f" · **X/Twitter:** @{info.get('twitter_handle') or 'n/a'}")
    else:
        lines.append("GeckoTerminal token info unavailable for this mint.")
    lines.append("")
    if pro_holders:
        lines.append(f"### Top holders (CoinGecko Pro, as of {kw.get('pro_holders_updated') or 'n/a'})")
        lines.append("")
        lines.append("| Rank | Address | Label | Share | Value (USD) |")
        lines.append("|---|---|---|---|---|")
        for h in pro_holders[:10]:
            lines.append(
                f"| {h.get('rank', '?')} | `{h.get('address', '?')}` | {h.get('label') or '—'} | "
                f"{fmt_pct(float(h['percentage']), signed=False) if h.get('percentage') is not None else 'n/a'} | "
                f"{fmt_usd(h.get('value'))} |"
            )
        lines.append("")
        if pro_top10_pct is not None:
            lines.append(f"- **Combined share of the top {min(len(pro_holders), 10)} holders (Pro list):** "
                         f"{pro_top10_pct:.2f}% of supply")
        labelled = [h for h in pro_holders if h.get("label")]
        if labelled:
            lines.append("- **Labelled top holders:** " + ", ".join(
                f"#{h.get('rank')} {h['label']}" for h in labelled))
        lines.append("")
    if holder_history:
        counts = [c for _, c in holder_history if isinstance(c, (int, float))]
        if len(counts) >= 2:
            first_ts, first_n = holder_history[0]
            last_ts, last_n = holder_history[-1]
            chg = pct_change(float(first_n), float(last_n))
            lines.append(f"- **Holder count, last 30 days (CoinGecko Pro):** {fmt_num(first_n)} on "
                         f"{str(first_ts)[:10]} → {fmt_num(last_n)} on {str(last_ts)[:10]} "
                         f"({fmt_pct(chg)}); range {fmt_num(min(counts))}–{fmt_num(max(counts))} "
                         f"over {len(counts)} daily snapshots.")
            lines.append("")
    if pro_used:
        lines.append("- **Still unavailable (not estimated):** mint/freeze authority *program-level* "
                     "verification directly against a Solana RPC (planned), and holder history at "
                     "sub-daily resolution. Everything else in this section — including the full "
                     "top-holder list and holder history — now comes from the Analyst plan.")
    else:
        lines.append("- **Not available on free tier (not estimated):** full top-holder address list and "
                     "holder-history time series, mint/freeze authority *program-level* verification, and "
                     "CoinGecko on-chain megafilter / security endpoints — these require a paid CoinGecko "
                     "API plan (Analyst+) or a separate on-chain RPC inspection, which is planned for v2.")
    lines.append("")
    s = src_line(fetcher, "GeckoTerminal token info", "CoinGecko Pro top holders",
                 "CoinGecko Pro holder history", "CoinGecko Pro token info")
    if s:
        lines.append(s)
        lines.append("")

    # ---- Comparables -----------------------------------------------------------
    lines.append("## Category Comparables")
    lines.append("")
    if kw["comparables"]:
        lines.append(f"Category used: **{kw['comparable_category']}** (CoinGecko category of this token; "
                     "peers are the largest by market cap in that category, excluding the token itself).")
        lines.append("")
        lines.append("| Token | Price (USD) | Market cap (USD) | 24h change | 24h volume (USD) |")
        lines.append("|---|---|---|---|---|")
        if mkt:
            lines.append(f"| **{symbol} (this token)** | {fmt_usd(mkt.get('current_price'))} | "
                         f"{fmt_usd(mkt.get('market_cap'))} | {fmt_pct(mkt.get('price_change_percentage_24h'))} | "
                         f"{fmt_usd(mkt.get('total_volume'))} |")
        for p in kw["comparables"]:
            lines.append(f"| {p.get('name')} ({str(p.get('symbol', '')).upper()}) | {fmt_usd(p.get('current_price'))} | "
                         f"{fmt_usd(p.get('market_cap'))} | {fmt_pct(p.get('price_change_percentage_24h'))} | "
                         f"{fmt_usd(p.get('total_volume'))} |")
    else:
        lines.append("No CoinGecko category comparables could be resolved on the free tier for this token.")
    lines.append("")
    s = src_line(fetcher, "CoinGecko category markets", "CoinGecko category list")
    if s:
        lines.append(s)
        lines.append("")

    # ---- Red flags (deterministic rules over the fetched data) ------------------
    flags: list[tuple[str, str]] = []  # (severity, text)
    if info:
        if info.get("mint_authority") not in (None, "no"):
            flags.append(("HIGH", f"Mint authority is '{info.get('mint_authority')}' — supply can still be inflated."))
        if info.get("freeze_authority") not in (None, "no"):
            flags.append(("HIGH", f"Freeze authority is '{info.get('freeze_authority')}' — holder accounts can be frozen."))
        if str(info.get("is_honeypot")).lower() == "yes":
            flags.append(("HIGH", "GeckoTerminal flags this token as a honeypot."))
        score = info.get("gt_score")
        if score is not None and float(score) < 40:
            flags.append(("MEDIUM", f"Low GeckoTerminal gt_score: {float(score):.1f}/100."))
        dist = (info.get("holders") or {}).get("distribution_percentage") or {}
        try:
            top10 = float(dist.get("top_10"))
            if top10 > 50:
                flags.append(("MEDIUM", f"Top 10 holders control {top10:.1f}% of supply."))
        except (TypeError, ValueError):
            pass
        hcount = (info.get("holders") or {}).get("count")
        if hcount is not None and float(hcount) < 1000:
            flags.append(("MEDIUM", f"Only {fmt_num(hcount)} holders — very thin holder base."))
    if pro_top10_pct is not None and pro_top10_pct > 50 and not any(
        "Top 10 holders control" in t for _, t in flags
    ):
        flags.append(("MEDIUM", f"Top 10 holders control {pro_top10_pct:.1f}% of supply "
                                "(CoinGecko Pro holder list)."))
    if pools:
        all_reserve = sum(float(p.get("attributes", {}).get("reserve_in_usd") or 0) for p in pools)
        top_reserve = float(pools[0].get("attributes", {}).get("reserve_in_usd") or 0)
        if top_reserve < 50_000:
            flags.append(("MEDIUM", f"Largest pool holds only {fmt_usd(top_reserve)} — exit liquidity is thin."))
        mcap = mkt.get("market_cap") or gt_token.get("market_cap_usd")
        if mcap and all_reserve / float(mcap) < 0.005:
            flags.append(("MEDIUM", "Tracked DEX liquidity is under 0.5% of market cap."))
    if mkt:
        ath_drop = mkt.get("ath_change_percentage")
        if ath_drop is not None and float(ath_drop) < -90:
            flags.append(("LOW", f"Price is {abs(float(ath_drop)):.1f}% below its all-time high ({str(mkt.get('ath_date', ''))[:10]})."))
        chg24 = mkt.get("price_change_percentage_24h")
        if chg24 is not None and abs(float(chg24)) > 20:
            flags.append(("LOW", f"High 24h volatility: {float(chg24):+.1f}% in the last 24h."))
    if prices:
        vol = daily_volatility(prices)
        if vol and vol > 8:
            flags.append(("LOW", f"30d daily volatility is {vol:.1f}% — large day-to-day swings."))

    lines.append("## Red Flags")
    lines.append("")
    lines.append("Deterministic rules applied to the data above (no LLM judgement):")
    lines.append("")
    if flags:
        for sev, text in flags:
            lines.append(f"- **[{sev}]** {text}")
    else:
        lines.append("- No rule-based red flags triggered on the data fetched. "
                     "This is not a safety guarantee — see the unavailable-data note above.")
    lines.append("")

    # ---- Verdict ------------------------------------------------------------------
    lines.append("## Verdict")
    lines.append("")
    deductions = {"HIGH": 30, "MEDIUM": 12, "LOW": 4}
    risk_score = max(0, 100 - sum(deductions[s] for s, _ in flags))
    if any(s == "HIGH" for s, _ in flags):
        band = "HIGH RISK — at least one structural red flag (authority / honeypot class) is present."
    elif risk_score >= 75:
        band = "LOWER RISK on verifiable on-chain/market data — no structural flags; market risk remains."
    elif risk_score >= 50:
        band = "MODERATE RISK — tradeable data profile, with the caveats listed under Red Flags."
    else:
        band = "HIGH RISK on the verifiable data — multiple medium flags compound."
    lines.append(f"- **Rule-based risk score:** {risk_score}/100")
    lines.append(f"- **Assessment:** {band}")
    lines.append(f"- **Flags triggered:** {len(flags)} "
                 f"({sum(1 for s, _ in flags if s == 'HIGH')} high, "
                 f"{sum(1 for s, _ in flags if s == 'MEDIUM')} medium, "
                 f"{sum(1 for s, _ in flags if s == 'LOW')} low)")
    lines.append("")
    lines.append("## Sources")
    lines.append("")
    for s in fetcher.sources:
        lines.append(f"- {s['label']}: `GET {s['url']}` — fetched {s['fetched_at']} UTC")
    lines.append("")
    lines.append("---")
    lines.append("Generated by the Token Due-Diligence Agent for the CoinGecko 'Long Tail' "
                 "hackathon (Superteam Earn, AI Agents track). Data: CoinGecko API & "
                 "GeckoTerminal API. Not investment advice.")
    return "\n".join(lines) + "\n"


def main(argv=None) -> int:
    parser = argparse.ArgumentParser(description="Token Due-Diligence Agent (Solana / CoinGecko)")
    parser.add_argument("target", nargs="?", help="Solana mint address or CoinGecko coin id")
    parser.add_argument("--mint", help="Solana mint address")
    parser.add_argument("--id", dest="id", help="CoinGecko coin id")
    parser.add_argument("--output", "-o", help="Write memo to this file (default: output/<symbol>-memo.md)")
    parser.add_argument("--stdout", action="store_true", help="Print memo to stdout instead of a file")
    args = parser.parse_args(argv)

    memo = run(args)
    if args.stdout:
        print(memo)
        return 0
    out = Path(args.output) if args.output else None
    if out is None:
        m = re.search(r"# Due-Diligence Memo — .*?\((.*?)\)", memo)
        slug = (m.group(1).lower() if m else "token")
        out = Path(__file__).with_name("output") / f"{slug}-memo.md"
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_text(memo, encoding="utf-8")
    print(f"Memo written to {out}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
