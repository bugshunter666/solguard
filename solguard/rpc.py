"""Minimal Solana JSON-RPC client built on the standard library.

Only read-only methods are implemented: balances, token accounts and mint
accounts. The public endpoint (api.mainnet-beta.solana.com) is heavily rate
limited, so every call is throttled and retried with exponential backoff.
"""

from __future__ import annotations

import json
import random
import time
import urllib.error
import urllib.request
from dataclasses import dataclass, field
from typing import Any, Dict, Iterable, List, Optional, Tuple

DEFAULT_RPC = "https://api.mainnet-beta.solana.com"
TOKEN_PROGRAM = "TokenkegQfeZyiNwAJbNbGKPFXCWuBvf9Ss623VQ5DA"
TOKEN_2022_PROGRAM = "TokenzQdBNbLqP5VEhdkAS6EPFLC1PHnBqCXEpPxuEb"
WRAPPED_SOL = "So11111111111111111111111111111111111111112"

USER_AGENT = "solguard/0.1 (+https://github.com/)"


class RpcError(RuntimeError):
    """Raised when the RPC endpoint fails or answers with a JSON-RPC error."""


@dataclass
class TokenAccount:
    mint: str
    raw_amount: int
    decimals: int
    program: str          # "spl" or "token-2022"
    state: str            # "initialized" / "frozen" / ...

    @property
    def ui_amount(self) -> float:
        return self.raw_amount / (10 ** self.decimals) if self.decimals >= 0 else float(self.raw_amount)


@dataclass
class MintInfo:
    address: str
    program: str                       # "spl" or "token-2022"
    decimals: Optional[int]
    mint_authority: Optional[str]
    freeze_authority: Optional[str]
    extensions: List[str] = field(default_factory=list)
    extension_state: Dict[str, Dict[str, Any]] = field(default_factory=dict)
    supply: Optional[int] = None

    def extension(self, name: str) -> Optional[Dict[str, Any]]:
        return self.extension_state.get(name)


def _program_kind(owner: str) -> str:
    return "token-2022" if owner == TOKEN_2022_PROGRAM else "spl"


def parse_token_accounts(payload: Dict[str, Any], program: str) -> List[TokenAccount]:
    """Turn a getTokenAccountsByOwner response into TokenAccount objects."""
    out: List[TokenAccount] = []
    value = (payload.get("result") or {}).get("value") or []
    for item in value:
        try:
            info = item["account"]["data"]["parsed"]["info"]
            amount = info["tokenAmount"]
            out.append(
                TokenAccount(
                    mint=info["mint"],
                    raw_amount=int(amount["amount"]),
                    decimals=int(amount["decimals"]),
                    program=program,
                    state=str(info.get("state", "initialized")),
                )
            )
        except (KeyError, TypeError, ValueError):
            continue
    return out


def parse_mint_account(address: str, value: Optional[Dict[str, Any]]) -> Optional[MintInfo]:
    """Turn one getMultipleAccounts entry into a MintInfo (None when the account is missing)."""
    if not value:
        return None
    owner = value.get("owner", TOKEN_PROGRAM)
    data = value.get("data")
    decimals = None
    mint_authority = None
    freeze_authority = None
    extensions: List[str] = []
    extension_state: Dict[str, Dict[str, Any]] = {}
    supply = None
    if isinstance(data, dict):
        parsed = data.get("parsed")
        if isinstance(parsed, dict):
            info = parsed.get("info") or {}
            decimals = info.get("decimals")
            mint_authority = info.get("mintAuthority")
            freeze_authority = info.get("freezeAuthority")
            supply = int(info["supply"]) if isinstance(info.get("supply"), (str, int)) else None
            raw_ext = info.get("extensions")
            if isinstance(raw_ext, list):
                for entry in raw_ext:
                    if isinstance(entry, dict) and entry.get("extension"):
                        name = str(entry["extension"])
                        extensions.append(name)
                        extension_state[name] = entry.get("state") or {}
    return MintInfo(
        address=address,
        program=_program_kind(owner),
        decimals=decimals,
        mint_authority=mint_authority,
        freeze_authority=freeze_authority,
        extensions=extensions,
        extension_state=extension_state,
        supply=supply,
    )


class SolanaRpc:
    def __init__(
        self,
        url: str = DEFAULT_RPC,
        timeout: float = 30.0,
        max_retries: int = 5,
        min_interval: float = 0.15,
        verbose: bool = False,
    ) -> None:
        self.url = url
        self.timeout = timeout
        self.max_retries = max_retries
        self.min_interval = min_interval
        self.verbose = verbose
        self._last_call = 0.0
        self._request_id = 0

    # -- transport ---------------------------------------------------------
    def _throttle(self) -> None:
        if self.min_interval <= 0:
            return
        wait = self.min_interval - (time.monotonic() - self._last_call)
        if wait > 0:
            time.sleep(wait)
        self._last_call = time.monotonic()

    def _sleep(self, attempt: int) -> None:
        delay = min(8.0, 0.7 * (2 ** attempt)) + random.uniform(0, 0.4)
        if self.verbose:
            print(f"  .. rpc retry in {delay:.1f}s")
        time.sleep(delay)

    def _post(self, payload: Dict[str, Any]) -> Dict[str, Any]:
        last_error: Optional[Exception] = None
        for attempt in range(self.max_retries + 1):
            self._throttle()
            request = urllib.request.Request(
                self.url,
                data=json.dumps(payload).encode("utf-8"),
                headers={"Content-Type": "application/json", "User-Agent": USER_AGENT},
            )
            try:
                with urllib.request.urlopen(request, timeout=self.timeout) as response:
                    return json.loads(response.read().decode("utf-8"))
            except urllib.error.HTTPError as exc:
                body = ""
                try:
                    body = exc.read().decode("utf-8", "replace")[:200]
                except Exception:  # pragma: no cover - defensive
                    pass
                last_error = RpcError(f"HTTP {exc.code} from RPC endpoint: {body}")
                if exc.code in (429, 500, 502, 503, 504) and attempt < self.max_retries:
                    self._sleep(attempt)
                    continue
                raise last_error
            except (urllib.error.URLError, TimeoutError, json.JSONDecodeError) as exc:
                last_error = RpcError(f"RPC request failed: {exc}")
                if attempt < self.max_retries:
                    self._sleep(attempt)
                    continue
                raise last_error
        raise last_error or RpcError("RPC request failed")

    def call(self, method: str, params: Iterable[Any]) -> Any:
        self._request_id += 1
        payload = {"jsonrpc": "2.0", "id": self._request_id, "method": method, "params": list(params)}
        response = self._post(payload)
        if "error" in response and response["error"]:
            error = response["error"]
            raise RpcError(f"{method} failed: {error.get('message', error)}")
        return response.get("result")

    # -- methods -----------------------------------------------------------
    def get_sol_balance(self, address: str) -> int:
        result = self.call("getBalance", [address])
        return int((result or {}).get("value") or 0)

    def get_token_accounts(self, owner: str) -> List[TokenAccount]:
        accounts: List[TokenAccount] = []
        for program, label in ((TOKEN_PROGRAM, "spl"), (TOKEN_2022_PROGRAM, "token-2022")):
            payload = self._post(
                {
                    "jsonrpc": "2.0",
                    "id": 0,
                    "method": "getTokenAccountsByOwner",
                    "params": [owner, {"programId": program}, {"encoding": "jsonParsed"}],
                }
            )
            if payload.get("error"):
                error = payload["error"]
                raise RpcError(f"getTokenAccountsByOwner failed: {error.get('message', error)}")
            accounts.extend(parse_token_accounts(payload, label))
        accounts.sort(key=lambda account: account.ui_amount, reverse=True)
        return accounts

    def get_mint_infos(self, mints: Iterable[str]) -> Dict[str, Optional[MintInfo]]:
        unique = list(dict.fromkeys(mints))
        infos: Dict[str, Optional[MintInfo]] = {}
        for start in range(0, len(unique), 100):
            chunk = unique[start : start + 100]
            result = self.call("getMultipleAccounts", [chunk, {"encoding": "jsonParsed"}]) or {}
            values = result.get("value") or []
            for address, value in zip(chunk, values):
                infos[address] = parse_mint_account(address, value)
        return infos
