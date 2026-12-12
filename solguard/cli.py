"""Command line entry point."""

from __future__ import annotations

import argparse
import sys
import time
from dataclasses import dataclass
from datetime import datetime, timezone
from typing import Any, Dict, List, Optional, Sequence

from solguard import __version__
from solguard.jupiter import Jupiter, QuoteResult, USDC_MINT
from solguard.render import (
    VERDICT_COLOR,
    Painter,
    color_enabled,
    fmt_amount,
    fmt_usd,
    print_json,
    print_scan,
    shorten,
    to_json,
)
from solguard.risk import (
    CAUTION,
    DANGER,
    HIGH_RISK,
    LOW,
    UNKNOWN,
    Assessment,
    TokenSnapshot,
    assess,
    summarise,
)
from solguard.rpc import DEFAULT_RPC, WRAPPED_SOL, MintInfo, SolanaRpc, TokenAccount

EXIT_OK = 0
EXIT_RISK = 1
EXIT_ERROR = 2

VERDICT_RANK = {DANGER: 0, HIGH_RISK: 1, CAUTION: 2, UNKNOWN: 3, LOW: 4}


BASE58_ALPHABET = set("123456789ABCDEFGHJKLMNPQRSTUVWXYZabcdefghijkmnopqrstuvwxyz")


def is_address(value: str) -> bool:
    """A Solana address is base58 and 32-44 characters long."""
    if not isinstance(value, str) or not 32 <= len(value) <= 44:
        return False
    return set(value) <= BASE58_ALPHABET


def reject_bad_address(value: str) -> int:
    print(
        f"solguard: '{value}' is not a Solana address (base58, 32-44 characters). "
        "Copy the address from the wallet, not the shortened version.",
        file=sys.stderr,
    )
    return EXIT_ERROR


def note(message: str) -> None:
    print(f"  .. {message}", file=sys.stderr)


def now_utc() -> str:
    return datetime.now(timezone.utc).strftime("%Y-%m-%d %H:%M UTC")


def snapshot_from(
    account: TokenAccount,
    mint_info: Optional[MintInfo],
    price: Any,
    quote: Optional[QuoteResult],
) -> TokenSnapshot:
    snapshot = TokenSnapshot(
        mint=account.mint,
        decimals=account.decimals,
        raw_amount=account.raw_amount,
        program=account.program,
        state=account.state,
        mint_authority=getattr(mint_info, "mint_authority", None),
        freeze_authority=getattr(mint_info, "freeze_authority", None),
        extensions=list(getattr(mint_info, "extensions", []) or []),
        extension_state=dict(getattr(mint_info, "extension_state", {}) or {}),
        usd_price=getattr(price, "usd_price", None),
        liquidity=getattr(price, "liquidity", None),
        mint_readable=mint_info is not None,
    )
    if quote is not None:
        snapshot.quote_ok = quote.ok
        snapshot.quote_error = quote.error_code
        snapshot.quote_error_message = quote.error_message
        snapshot.quote_out_raw = quote.out_amount_raw
        snapshot.quote_impact_pct = quote.price_impact_pct
        snapshot.quote_hops = quote.hops
    return snapshot


def merge_accounts(accounts: List[TokenAccount]) -> List[TokenAccount]:
    """A wallet can hold several accounts of the same mint; report one row per mint."""
    merged: Dict[str, TokenAccount] = {}
    for account in accounts:
        if account.raw_amount <= 0:
            continue
        existing = merged.get(account.mint)
        if existing is None:
            merged[account.mint] = TokenAccount(
                mint=account.mint,
                raw_amount=account.raw_amount,
                decimals=account.decimals,
                program=account.program,
                state=account.state,
            )
        else:
            existing.raw_amount += account.raw_amount
            if account.state == "frozen":
                existing.state = "frozen"
    return sorted(merged.values(), key=lambda account: account.ui_amount, reverse=True)


@dataclass
class AuditResult:
    wallet: str
    accounts: List[TokenAccount]
    assessments: List[Assessment]
    summary: Any
    meta: Dict[str, Any]


def audit_wallet(
    wallet: str,
    rpc: SolanaRpc,
    jupiter: Jupiter,
    fast: bool = False,
    max_quotes: int = 25,
    slippage_bps: int = 100,
) -> AuditResult:
    note("reading SOL balance")
    lamports = rpc.get_sol_balance(wallet)
    sol_balance = lamports / 1_000_000_000

    note("reading token accounts (SPL + Token-2022)")
    accounts = merge_accounts(rpc.get_token_accounts(wallet))
    note(f"{len(accounts)} token(s) with a non-zero balance")

    mints = [account.mint for account in accounts]
    mint_infos: Dict[str, Optional[MintInfo]] = {}
    if mints:
        note("reading mint accounts (authorities, Token-2022 extensions)")
        mint_infos = rpc.get_mint_infos(mints)

    prices: Dict[str, Any] = {}
    sol_usd: Optional[float] = None
    if not fast:
        note(f"pricing {len(mints) + 1} mint(s) through Jupiter")
        try:
            prices = jupiter.prices(mints + [WRAPPED_SOL])
        except Exception as exc:  # noqa: BLE001 - degrade instead of crashing the report
            note(f"price feed unavailable ({exc}); continuing without USD values")
        wrapped = prices.get(WRAPPED_SOL)
        wrapped_price = getattr(wrapped, "usd_price", None)
        if wrapped_price:
            sol_usd = sol_balance * wrapped_price

    # Price first, then quote the biggest positions: an empty route on a dust
    # token tells you less than an empty route on the one holding the value.
    order = list(range(len(accounts)))
    if prices:
        def paper(index: int) -> float:
            price = prices.get(accounts[index].mint)
            usd = getattr(price, "usd_price", None)
            if not usd:
                return 0.0
            return accounts[index].ui_amount * usd

        order.sort(key=paper, reverse=True)

    quotes: Dict[str, QuoteResult] = {}
    if not fast and max_quotes > 0:
        to_quote = [index for index in order if accounts[index].raw_amount > 0][:max_quotes]
        note(f"testing sell routes for {len(to_quote)} token(s) through Jupiter")
        for position, index in enumerate(to_quote, start=1):
            account = accounts[index]
            try:
                quotes[account.mint] = jupiter.sell_quote(account.mint, account.raw_amount, slippage_bps=slippage_bps)
            except Exception as exc:  # noqa: BLE001
                note(f"quote failed for {shorten(account.mint)}: {exc}")
            if position % 10 == 0:
                note(f"{position}/{len(to_quote)} quoted")

    paired = []
    for account in accounts:
        snapshot = snapshot_from(account, mint_infos.get(account.mint), prices.get(account.mint), quotes.get(account.mint))
        assessment = assess(snapshot)
        paired.append((account, assessment))
    paired.sort(key=lambda item: (VERDICT_RANK.get(item[1].verdict, 9), -(item[1].nominal_usd or 0), -item[0].ui_amount))

    ordered_accounts = [account for account, _ in paired]
    assessments = [assessment for _, assessment in paired]
    summary = summarise(assessments, sol_balance, sol_usd)
    meta = {
        "rpc": rpc.url,
        "rpc_label": "mainnet-beta" if rpc.url == DEFAULT_RPC else rpc.url,
        "generated_at": now_utc(),
        "quotes_skipped": fast or max_quotes == 0,
    }
    return AuditResult(
        wallet=wallet,
        accounts=ordered_accounts,
        assessments=assessments,
        summary=summary,
        meta=meta,
    )


def audit_mint(mint: str, rpc: SolanaRpc, jupiter: Jupiter, amount: Optional[float]) -> Dict[str, Any]:
    infos = rpc.get_mint_infos([mint])
    info = infos.get(mint)
    if info is None:
        # The RPC could not load the mint account. That is worth saying out loud,
        # but the price and the sell route can still be measured.
        prices = jupiter.prices([mint])
        price = prices.get(mint)
        quote = jupiter.sell_quote(mint, 1_000_000)
        return {
            "mint": mint,
            "program": "unknown",
            "decimals": None,
            "tested_amount": None,
            "mint_authority": None,
            "freeze_authority": None,
            "extensions": [],
            "liquidity_usd": getattr(price, "liquidity", None),
            "usd_price": getattr(price, "usd_price", None),
            "quote": {
                "ok": quote.ok,
                "error_code": quote.error_code,
                "impact_pct": quote.price_impact_pct,
                "hops": quote.hops,
            },
            "score": None,
            "verdict": "UNKNOWN",
            "findings": [
                {
                    "severity": "medium",
                    "code": "mint_unreadable",
                    "message": "The mint account could not be read from this RPC endpoint: authorities and extensions are unchecked.",
                }
            ],
        }
    decimals = info.decimals or 0
    ui_amount = amount if amount is not None else 1.0
    raw_amount = int(ui_amount * (10 ** decimals))
    prices = jupiter.prices([mint])
    price = prices.get(mint)
    quote = jupiter.sell_quote(mint, raw_amount)
    account = TokenAccount(mint=mint, raw_amount=raw_amount, decimals=decimals, program=info.program, state="initialized")
    snapshot = snapshot_from(account, info, price, quote)
    assessment = assess(snapshot)
    return {
        "mint": mint,
        "program": info.program,
        "decimals": decimals,
        "tested_amount": ui_amount,
        "mint_authority": info.mint_authority,
        "freeze_authority": info.freeze_authority,
        "extensions": info.extensions,
        "liquidity_usd": getattr(price, "liquidity", None),
        "usd_price": getattr(price, "usd_price", None),
        "quote": {
            "ok": quote.ok,
            "error_code": quote.error_code,
            "impact_pct": quote.price_impact_pct,
            "hops": quote.hops,
        },
        "score": assessment.score,
        "verdict": assessment.verdict,
        "findings": [{"severity": f.severity, "code": f.code, "message": f.message} for f in assessment.findings],
    }


def cmd_scan(args: argparse.Namespace) -> int:
    if not is_address(args.wallet):
        return reject_bad_address(args.wallet)
    rpc = SolanaRpc(url=args.rpc, verbose=args.verbose)
    jupiter = Jupiter()
    result = audit_wallet(
        args.wallet,
        rpc,
        jupiter,
        fast=args.fast,
        max_quotes=args.max_quotes,
        slippage_bps=args.slippage_bps,
    )
    mints = [account.mint for account in result.accounts]
    if args.json:
        print_json(
            to_json(result.wallet, result.assessments, mints, result.accounts, result.summary, result.meta)
        )
    else:
        print_scan(
            result.wallet,
            result.assessments,
            mints,
            result.accounts,
            result.summary,
            result.meta,
            top=args.top,
            no_color=args.no_color,
            row_limit=args.limit,
        )
    risky = result.summary.verdict == DANGER or result.summary.counts.get(DANGER, 0) > 0
    return EXIT_RISK if risky else EXIT_OK


def cmd_token(args: argparse.Namespace) -> int:
    if not is_address(args.mint):
        return reject_bad_address(args.mint)
    rpc = SolanaRpc(url=args.rpc, verbose=args.verbose)
    jupiter = Jupiter()
    report = audit_mint(args.mint, rpc, jupiter, args.amount)
    if args.json:
        print_json(report)
    else:
        paint = Painter(color_enabled(args.no_color))
        score_label = "unscored" if report["score"] is None else f"{report['score']}/100"
        print()
        print("SolGuard  ·  single token audit")
        print(f"  mint     {report['mint']}")
        print(f"  program  {report['program']}   decimals {report['decimals']}")
        print(f"  price    {fmt_usd(report['usd_price'])}   liquidity {fmt_usd(report['liquidity_usd'])}")
        print(f"  tested   selling {fmt_amount(report['tested_amount'])} token(s)")
        print()
        print(f"  score    {score_label}")
        print("  verdict  " + paint(report["verdict"], VERDICT_COLOR.get(report["verdict"], "")))
        print()
        for finding in report["findings"]:
            mark = {"critical": "x", "high": "x", "medium": "!", "info": "-"}[finding["severity"]]
            print(f"    {mark} [{finding['severity']}] {finding['message']}")
        print()
    return EXIT_RISK if report["verdict"] == DANGER else EXIT_OK


def cmd_watch(args: argparse.Namespace) -> int:
    if not is_address(args.wallet):
        return reject_bad_address(args.wallet)
    rpc = SolanaRpc(url=args.rpc, verbose=args.verbose)
    jupiter = Jupiter()
    seen: Dict[str, str] = {}
    iterations = 0
    note(f"watching {args.wallet} every {args.interval}s (Ctrl-C to stop)")
    try:
        while True:
            iterations += 1
            result = audit_wallet(args.wallet, rpc, jupiter, fast=False, max_quotes=args.max_quotes)
            current = {
                account.mint: assessment.verdict
                for account, assessment in zip(result.accounts, result.assessments)
            }
            new_mints = [mint for mint in current if mint not in seen]
            if seen:
                for mint in new_mints:
                    print(
                        f"[{now_utc()}] NEW TOKEN {shorten(mint, 6, 6)}  verdict {current[mint]}  "
                        f"(wallet now {result.summary.token_count} tokens, "
                        f"{result.summary.counts.get(DANGER, 0)} dangerous)"
                    )
                if not new_mints:
                    print(
                        f"[{now_utc()}] no change ({result.summary.token_count} tokens, "
                        f"wallet verdict {result.summary.verdict})"
                    )
            else:
                print(
                    f"[{now_utc()}] baseline: {result.summary.token_count} tokens, "
                    f"{result.summary.counts.get(DANGER, 0)} dangerous, wallet verdict {result.summary.verdict}"
                )
            seen = current
            if args.iterations and iterations >= args.iterations:
                return EXIT_OK
            time.sleep(args.interval)
    except KeyboardInterrupt:
        print("\nstopped.")
        return EXIT_OK


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="solguard",
        description="Read-only risk auditor for Solana wallets and tokens. No keys, no transactions, no paid APIs.",
    )
    parser.add_argument("--version", action="version", version=f"solguard {__version__}")
    subparsers = parser.add_subparsers(dest="command", required=True)

    def common(sub: argparse.ArgumentParser) -> None:
        sub.add_argument("--rpc", default=DEFAULT_RPC, help=f"Solana RPC endpoint (default: {DEFAULT_RPC})")
        sub.add_argument("--json", action="store_true", help="print machine-readable JSON")
        sub.add_argument("--no-color", action="store_true", help="disable ANSI colours")
        sub.add_argument("--verbose", action="store_true", help="show RPC retries")

    scan = subparsers.add_parser("scan", help="audit every token in a wallet")
    scan.add_argument("wallet", help="wallet address (base58)")
    scan.add_argument("--fast", action="store_true", help="skip Jupiter pricing and sell tests")
    scan.add_argument("--max-quotes", type=int, default=25, help="how many sell routes to test (default 25)")
    scan.add_argument("--slippage-bps", type=int, default=100, help="slippage used for the sell test (default 100)")
    scan.add_argument("--top", type=int, default=5, help="how many bad tokens to explain (default 5)")
    scan.add_argument("--limit", type=int, default=25, help="how many rows to print (default 25)")
    common(scan)
    scan.set_defaults(func=cmd_scan)

    token = subparsers.add_parser("token", help="audit a single mint")
    token.add_argument("mint", help="token mint address")
    token.add_argument("--amount", type=float, default=None, help="amount to test selling (default 1 token)")
    common(token)
    token.set_defaults(func=cmd_token)

    watch = subparsers.add_parser("watch", help="poll a wallet and report new tokens")
    watch.add_argument("wallet", help="wallet address (base58)")
    watch.add_argument("--interval", type=int, default=60, help="seconds between checks (default 60)")
    watch.add_argument("--iterations", type=int, default=0, help="stop after N checks (0 = forever)")
    watch.add_argument("--max-quotes", type=int, default=10, help="how many sell routes to test per pass")
    common(watch)
    watch.set_defaults(func=cmd_watch)
    return parser


def main(argv: Optional[Sequence[str]] = None) -> int:
    parser = build_parser()
    args = parser.parse_args(argv)
    try:
        return int(args.func(args))
    except KeyboardInterrupt:
        return EXIT_ERROR
    except SystemExit:
        raise
    except Exception as exc:  # noqa: BLE001
        print(f"solguard: {exc}", file=sys.stderr)
        return EXIT_ERROR
