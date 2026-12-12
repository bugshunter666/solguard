"""Pure scoring logic: turn a token snapshot into findings and a verdict.

Nothing in this module touches the network, so every rule is unit-tested in
``tests/test_risk.py`` against real captured payloads.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Dict, List, Optional

CRITICAL = "critical"
HIGH = "high"
MEDIUM = "medium"
INFO = "info"

LOW = "LOW"
CAUTION = "CAUTION"
HIGH_RISK = "HIGH"
DANGER = "DANGER"
UNKNOWN = "UNKNOWN"

# Points taken off a perfect score of 100.
WEIGHTS = {
    "no_exit_route": 45,
    "exit_value_collapse": 35,
    "permanent_delegate": 30,
    "frozen_account": 30,
    "mint_authority": 25,
    "thin_liquidity": 25,
    "freeze_authority": 20,
    "extreme_impact": 20,
    "transfer_hook": 15,
    "illiquid_exit": 10,
    "medium_liquidity": 10,
    "transfer_fee": 10,
    "high_impact": 8,
}


@dataclass
class Finding:
    severity: str
    code: str
    message: str


@dataclass
class TokenSnapshot:
    mint: str
    decimals: int
    raw_amount: int
    program: str = "spl"
    state: str = "initialized"
    mint_authority: Optional[str] = None
    freeze_authority: Optional[str] = None
    extensions: List[str] = field(default_factory=list)
    extension_state: Dict[str, Dict] = field(default_factory=dict)
    usd_price: Optional[float] = None
    liquidity: Optional[float] = None
    mint_readable: bool = True
    quote_ok: bool = False
    quote_error: Optional[str] = None
    quote_error_message: Optional[str] = None
    quote_out_raw: Optional[int] = None
    quote_out_decimals: int = 6
    quote_impact_pct: Optional[float] = None
    quote_hops: Optional[int] = None

    @property
    def ui_amount(self) -> float:
        return self.raw_amount / (10 ** self.decimals) if self.decimals >= 0 else float(self.raw_amount)

    @property
    def nominal_usd(self) -> Optional[float]:
        if self.usd_price is None:
            return None
        return self.ui_amount * self.usd_price

    @property
    def exit_usd(self) -> Optional[float]:
        if self.quote_out_raw is None:
            return None
        return self.quote_out_raw / (10 ** self.quote_out_decimals)

    @property
    def quote_tested(self) -> bool:
        return self.quote_ok or self.quote_error is not None


@dataclass
class Assessment:
    score: Optional[int]
    verdict: str
    findings: List[Finding]
    nominal_usd: Optional[float]
    exit_usd: Optional[float]

    @property
    def exit_ratio(self) -> Optional[float]:
        if not self.nominal_usd or self.exit_usd is None or self.nominal_usd <= 0:
            return None
        return self.exit_usd / self.nominal_usd

    def codes(self) -> List[str]:
        return [finding.code for finding in self.findings]


def verdict_for(score: int) -> str:
    if score >= 80:
        return LOW
    if score >= 55:
        return CAUTION
    if score >= 25:
        return HIGH_RISK
    return DANGER


def assess(snapshot: TokenSnapshot) -> Assessment:
    """Score one token. Rules are additive and clamped to 0..100."""
    findings: List[Finding] = []
    score = 100
    nominal = snapshot.nominal_usd
    exit_usd = snapshot.exit_usd

    # 1. Can it be sold at all?
    if snapshot.quote_error == "TOKEN_NOT_TRADABLE":
        findings.append(
            Finding(CRITICAL, "no_market", "Jupiter reports this token as not tradable: there is no market to sell into.")
        )
        score = 0
    elif snapshot.quote_error == "NO_ROUTES_FOUND":
        findings.append(
            Finding(CRITICAL, "no_exit_route", "No swap route exists for a sale of your full balance at this size.")
        )
        score -= WEIGHTS["no_exit_route"]
        # A real position you cannot exit is a trap; a dust position you cannot
        # exit is noise, so only the meaningful ones are capped into DANGER.
        if not (nominal is not None and nominal < 0.01):
            score = min(score, 20)
    elif snapshot.quote_error == "ZERO_AMOUNT":
        findings.append(Finding(INFO, "zero_amount", "Balance is zero, so no sell test was possible."))
    elif snapshot.quote_error:
        findings.append(
            Finding(MEDIUM, "quote_error", f"Jupiter returned {snapshot.quote_error}: no reliable sell route.")
        )
        score -= WEIGHTS["high_impact"]

    # 2. Paper value versus what you could actually take out.
    if nominal is not None and exit_usd is not None and nominal >= 1.0:
        ratio = exit_usd / nominal
        if ratio < 0.10:
            findings.append(
                Finding(
                    HIGH,
                    "exit_value_collapse",
                    f"You could exit for ${exit_usd:,.4f} against a paper value of ${nominal:,.2f} "
                    f"({ratio * 100:.2f}% of it).",
                )
            )
            score -= WEIGHTS["exit_value_collapse"]
            score = min(score, 30)
        elif ratio < 0.5:
            findings.append(
                Finding(
                    MEDIUM,
                    "illiquid_exit",
                    f"Selling would return about {ratio * 100:.0f}% of the token's paper value.",
                )
            )
            score -= WEIGHTS["illiquid_exit"]

    # 3. Who still controls the mint.
    if snapshot.mint_authority:
        findings.append(
            Finding(
                HIGH,
                "mint_authority",
                "Mint authority is still active: the creator can print unlimited new supply at any time.",
            )
        )
        score -= WEIGHTS["mint_authority"]
    if snapshot.freeze_authority:
        findings.append(
            Finding(
                HIGH,
                "freeze_authority",
                "Freeze authority is still active: the creator can freeze your token account so you cannot sell.",
            )
        )
        score -= WEIGHTS["freeze_authority"]
    if snapshot.state == "frozen":
        findings.append(Finding(HIGH, "frozen_account", "This token account is frozen: the tokens cannot be moved."))
        score -= WEIGHTS["frozen_account"]

    # 4. Token-2022 extensions that change the deal.
    if "permanentDelegate" in snapshot.extensions:
        delegate = (snapshot.extension_state.get("permanentDelegate") or {}).get("delegate")
        suffix = f" ({delegate})" if delegate else ""
        findings.append(
            Finding(
                HIGH,
                "permanent_delegate",
                f"Token-2022 permanent delegate{suffix} can move or burn your tokens without your signature.",
            )
        )
        score -= WEIGHTS["permanent_delegate"]
    if "transferHook" in snapshot.extensions:
        findings.append(
            Finding(
                MEDIUM,
                "transfer_hook",
                "Token-2022 transfer hook: an external program runs on every transfer and can block it.",
            )
        )
        score -= WEIGHTS["transfer_hook"]
    fee_state = snapshot.extension_state.get("transferFeeConfig") or {}
    fee_bps = 0
    for key in ("newerTransferFee", "olderTransferFee"):
        try:
            fee_bps = max(fee_bps, int((fee_state.get(key) or {}).get("transferFeeBasisPoints") or 0))
        except (TypeError, ValueError):
            continue
    if fee_bps > 0:
        findings.append(
            Finding(MEDIUM, "transfer_fee", f"Token-2022 transfer fee of {fee_bps / 100:.2f}% is taken on every transfer.")
        )
        score -= WEIGHTS["transfer_fee"]

    # 5. Market depth.
    liquidity = snapshot.liquidity
    if liquidity is not None:
        if liquidity < 1_000:
            findings.append(
                Finding(HIGH, "thin_liquidity", f"Only ${liquidity:,.0f} of liquidity backs the whole market.")
            )
            score -= WEIGHTS["thin_liquidity"]
        elif liquidity < 10_000:
            findings.append(
                Finding(MEDIUM, "medium_liquidity", f"Thin market: ${liquidity:,.0f} of liquidity in total.")
            )
            score -= WEIGHTS["medium_liquidity"]

    impact = snapshot.quote_impact_pct
    if impact is not None:
        if impact > 25:
            findings.append(Finding(HIGH, "extreme_impact", f"Selling your balance moves the price by {impact:.1f}%."))
            score -= WEIGHTS["extreme_impact"]
        elif impact > 5:
            findings.append(Finding(MEDIUM, "high_impact", f"Selling your balance moves the price by {impact:.1f}%."))
            score -= WEIGHTS["high_impact"]

    # 6. Notes that do not change the score.
    if nominal is None:
        findings.append(Finding(INFO, "no_price", "No USD price feed: this token has no recognised market."))
    elif nominal < 0.01:
        findings.append(Finding(INFO, "dust", "Dust: worth less than one cent at the quoted price."))
    if not snapshot.quote_tested:
        findings.append(Finding(INFO, "not_quoted", "Sell route not tested (quote limit reached or --fast)."))
    if not snapshot.mint_readable:
        findings.append(
            Finding(
                MEDIUM,
                "mint_unreadable",
                "The mint account could not be read from this RPC endpoint: authorities and extensions are unchecked.",
            )
        )
        score -= WEIGHTS["high_impact"]
    if "mintCloseAuthority" in snapshot.extensions:
        findings.append(Finding(INFO, "mint_close_authority", "Token-2022 mint can be closed by its authority."))

    # Nothing at all could be measured: say so instead of guessing "low risk".
    if nominal is None and not snapshot.quote_tested:
        return Assessment(score=None, verdict=UNKNOWN, findings=findings, nominal_usd=nominal, exit_usd=exit_usd)

    score = max(0, min(100, int(round(score))))
    verdict = DANGER if score == 0 else verdict_for(score)
    return Assessment(score=score, verdict=verdict, findings=findings, nominal_usd=nominal, exit_usd=exit_usd)


@dataclass
class WalletSummary:
    sol_balance: float
    sol_usd: Optional[float]
    token_count: int
    nominal_usd: float
    exit_usd: float
    trapped_share: Optional[float]
    counts: Dict[str, int]
    verdict: str
    priced_count: int = 0
    unverified_count: int = 0


def summarise(assessments: List[Assessment], sol_balance: float, sol_usd: Optional[float]) -> WalletSummary:
    """Wallet verdict: how much of the *priced* token value could actually be exited.

    SOL is reported separately and never mixed into the token totals.
    """
    priced = [a for a in assessments if a.nominal_usd is not None and a.exit_usd is not None and a.nominal_usd > 0]
    nominal = sum(a.nominal_usd for a in priced)
    exit_total = sum(a.exit_usd for a in priced)
    # A token with no price feed but a working sell route still holds real,
    # measurable value: count what the route says instead of dropping it.
    for assessment in assessments:
        if assessment.nominal_usd is None and assessment.exit_usd:
            nominal += assessment.exit_usd
            exit_total += assessment.exit_usd
    counts = {LOW: 0, CAUTION: 0, HIGH_RISK: 0, DANGER: 0, UNKNOWN: 0}
    for assessment in assessments:
        counts[assessment.verdict] = counts.get(assessment.verdict, 0) + 1
    trapped = None
    if nominal > 0:
        trapped = max(0.0, 1.0 - (exit_total / nominal))
    if trapped is None:
        verdict = CAUTION
    elif trapped <= 0.10:
        verdict = LOW
    elif trapped <= 0.40:
        verdict = CAUTION
    elif trapped <= 0.75:
        verdict = HIGH_RISK
    else:
        verdict = DANGER
    return WalletSummary(
        sol_balance=sol_balance,
        sol_usd=sol_usd,
        token_count=len(assessments),
        nominal_usd=nominal,
        exit_usd=exit_total,
        trapped_share=trapped,
        counts=counts,
        verdict=verdict,
        priced_count=len(priced),
        unverified_count=counts.get(UNKNOWN, 0),
    )
