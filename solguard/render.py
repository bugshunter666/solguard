"""Terminal and JSON rendering."""

from __future__ import annotations

import json
import os
import sys
from typing import Any, Dict, List, Optional

from solguard import __version__
from solguard.risk import (
    CAUTION,
    DANGER,
    HIGH_RISK,
    LOW,
    UNKNOWN,
    Assessment,
    WalletSummary,
)

RESET = "\033[0m"
BOLD = "\033[1m"
DIM = "\033[2m"
RED = "\033[31m"
GREEN = "\033[32m"
YELLOW = "\033[33m"
CYAN = "\033[36m"
MAGENTA = "\033[35m"

VERDICT_COLOR = {LOW: GREEN, CAUTION: YELLOW, HIGH_RISK: MAGENTA, DANGER: RED, UNKNOWN: DIM}
SEVERITY_MARK = {"critical": "x", "high": "x", "medium": "!", "info": "-"}
SEVERITY_COLOR = {"critical": RED, "high": RED, "medium": YELLOW, "info": DIM}


class Painter:
    def __init__(self, enabled: bool) -> None:
        self.enabled = enabled

    def __call__(self, text: str, color: str = "") -> str:
        if not self.enabled or not color:
            return text
        return f"{color}{text}{RESET}"


def color_enabled(no_color: bool) -> bool:
    if no_color or os.environ.get("NO_COLOR"):
        return False
    return sys.stdout.isatty()


def shorten(mint: str, head: int = 4, tail: int = 4) -> str:
    if len(mint) <= head + tail + 2:
        return mint
    return f"{mint[:head]}..{mint[-tail:]}"


def fmt_amount(value: float) -> str:
    if value >= 1_000_000_000:
        return f"{value / 1_000_000_000:.2f}B"
    if value >= 1_000_000:
        return f"{value / 1_000_000:.2f}M"
    if value >= 1_000:
        return f"{value:,.2f}"
    if value >= 1:
        return f"{value:.4f}".rstrip("0").rstrip(".")
    if value == 0:
        return "0"
    return f"{value:.6f}".rstrip("0").rstrip(".")


def fmt_usd(value: Optional[float], dash: str = "-") -> str:
    if value is None:
        return dash
    if value == 0:
        return "$0.00"
    if value >= 1000:
        return f"${value:,.0f}"
    if value >= 1:
        return f"${value:,.2f}"
    if value >= 0.01:
        return f"${value:.3f}"
    return f"${value:.6f}".rstrip("0").rstrip(".")


def build_rows(
    assessments: List[Assessment],
    mints: List[str],
    accounts: List[Any],
    limit: int,
) -> List[List[str]]:
    rows: List[List[str]] = []
    for index, (assessment, mint, account) in enumerate(zip(assessments, mints, accounts), start=1):
        if index > limit:
            break
        rows.append(
            [
                str(index),
                shorten(mint),
                fmt_amount(account.ui_amount),
                fmt_usd(assessment.nominal_usd),
                fmt_usd(assessment.exit_usd),
                "-" if assessment.score is None else str(assessment.score),
                assessment.verdict,
            ]
        )
    return rows


def render_table(header: List[str], rows: List[List[str]], paint: Painter) -> List[str]:
    """Pad every column except the last one, then colour only the last cell."""
    widths = [len(cell) for cell in header]
    widths[0] = max(widths[0], 2)
    for row in rows:
        for index, cell in enumerate(row):
            widths[index] = max(widths[index], len(cell))
    out: List[str] = []

    def pad(cells: List[str]) -> str:
        parts = []
        for index, cell in enumerate(cells):
            parts.append(cell if index == len(cells) - 1 else cell.ljust(widths[index]))
        return "  " + "  ".join(parts)

    out.append(paint(pad(header), DIM))
    out.append(paint("  " + "  ".join("-" * width for width in widths), DIM))
    for row in rows:
        body = pad(row[:-1])
        out.append(body + "  " + paint(row[-1], VERDICT_COLOR.get(row[-1], "")))
    return out


def print_scan(
    wallet: str,
    assessments: List[Assessment],
    mints: List[str],
    accounts: List[Any],
    summary: WalletSummary,
    meta: Dict[str, Any],
    top: int = 5,
    no_color: bool = False,
    row_limit: int = 25,
) -> None:
    paint = Painter(color_enabled(no_color))
    print()
    print(paint("SolGuard", BOLD) + paint(f"  v{__version__}", DIM) + "  wallet risk report")
    print(paint(f"  wallet   {wallet}", DIM))
    print(paint(f"  network  {meta.get('rpc_label', 'mainnet-beta')}  ·  {meta.get('generated_at', '')}", DIM))
    print()

    sol_line = f"  SOL balance    {fmt_amount(summary.sol_balance)} SOL"
    if summary.sol_usd is not None:
        sol_line += f"   {fmt_usd(summary.sol_usd)}"
    print(sol_line + paint("   always liquid", GREEN))
    print()

    if not assessments:
        print(paint("  No SPL tokens in this wallet. Nothing to audit.", DIM))
        print()
        print("  verdict: " + paint(LOW, VERDICT_COLOR[LOW] + BOLD))
        print()
        return

    header = ["#", "TOKEN", "AMOUNT", "PAPER", "EXIT", "SCORE", "RISK"]
    rows = build_rows(assessments, mints, accounts, row_limit)
    for line in render_table(header, rows, paint):
        print(line)
    if len(assessments) > len(rows):
        print(paint(f"  ... {len(assessments) - len(rows)} more token(s) hidden, use --limit to show them", DIM))
    print()

    worst = [(index, a) for index, a in enumerate(assessments) if a.verdict in (DANGER, HIGH_RISK)][:top]
    if worst:
        print(paint("  WHAT IS WRONG", BOLD))
        for index, assessment in worst:
            mint = mints[index]
            score_label = "unscored" if assessment.score is None else f"{assessment.score}/100"
            print(
                "  "
                + paint(shorten(mint, 6, 6), BOLD)
                + "  "
                + paint(f"{assessment.verdict} {score_label}", VERDICT_COLOR.get(assessment.verdict, ""))
            )
            for finding in assessment.findings:
                if finding.severity == "info":
                    continue
                print(
                    "    "
                    + paint(SEVERITY_MARK.get(finding.severity, "-"), SEVERITY_COLOR.get(finding.severity, ""))
                    + " "
                    + finding.message
                )
        print()

    counts = summary.counts
    print(paint("  SUMMARY", BOLD))
    print(
        f"    tokens             {summary.token_count} total  ·  "
        f"{paint(str(counts.get(DANGER, 0)) + ' danger', RED if counts.get(DANGER) else DIM)}  ·  "
        f"{paint(str(counts.get(HIGH_RISK, 0)) + ' high', MAGENTA if counts.get(HIGH_RISK) else DIM)}  ·  "
        f"{paint(str(counts.get(CAUTION, 0)) + ' caution', YELLOW if counts.get(CAUTION) else DIM)}  ·  "
        f"{paint(str(counts.get(LOW, 0)) + ' low', GREEN if counts.get(LOW) else DIM)}  ·  "
        f"{paint(str(counts.get(UNKNOWN, 0)) + ' unverified', DIM)}"
    )
    print(f"    paper value        {fmt_usd(summary.nominal_usd)}   (over {summary.priced_count} priced token(s))")
    print(f"    real exit value    {fmt_usd(summary.exit_usd)}")
    if summary.trapped_share is not None:
        print(f"    trapped            {summary.trapped_share * 100:.2f}% of priced value")
    print()
    verdict_line = "  verdict: " + paint(summary.verdict, VERDICT_COLOR.get(summary.verdict, "") + BOLD)
    unsellable = counts.get(DANGER, 0)
    if unsellable and (summary.trapped_share or 0) <= 0.10:
        verdict_line += paint(
            f"   ({unsellable} unsellable token(s), but none of them holds value: nothing of yours is stuck)",
            DIM,
        )
    print(verdict_line)
    if meta.get("quotes_skipped"):
        print(paint("  (sell routes were not tested: run without --fast for the exit-value check)", DIM))
    print()


def to_json(
    wallet: str,
    assessments: List[Assessment],
    mints: List[str],
    accounts: List[Any],
    summary: WalletSummary,
    meta: Dict[str, Any],
) -> Dict[str, Any]:
    tokens = []
    for assessment, mint, account in zip(assessments, mints, accounts):
        tokens.append(
            {
                "mint": mint,
                "program": account.program,
                "decimals": account.decimals,
                "ui_amount": account.ui_amount,
                "paper_usd": assessment.nominal_usd,
                "exit_usd": assessment.exit_usd,
                "exit_ratio": assessment.exit_ratio,
                "score": assessment.score,
                "verdict": assessment.verdict,
                "findings": [
                    {"severity": f.severity, "code": f.code, "message": f.message} for f in assessment.findings
                ],
            }
        )
    return {
        "tool": "solguard",
        "version": __version__,
        "generated_at": meta.get("generated_at"),
        "rpc": meta.get("rpc"),
        "wallet": wallet,
        "sol": {
            "lamports": int(round(summary.sol_balance * 1_000_000_000)),
            "ui": summary.sol_balance,
            "usd": summary.sol_usd,
        },
        "tokens": tokens,
        "summary": {
            "token_count": summary.token_count,
            "priced_count": summary.priced_count,
            "paper_usd": summary.nominal_usd,
            "exit_usd": summary.exit_usd,
            "trapped_share": summary.trapped_share,
            "counts": summary.counts,
            "verdict": summary.verdict,
        },
    }


def print_json(payload: Dict[str, Any]) -> None:
    print(json.dumps(payload, indent=2))
