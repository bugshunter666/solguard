# SolGuard

A read-only risk audit for any Solana wallet or token.

SolGuard answers one question that a portfolio screen never answers: **if I tried to sell
this right now, would anything come out?**

It needs no wallet keys, sends no transactions, and uses only free public endpoints
(the Solana JSON-RPC API and Jupiter's public price and quote APIs). No API key, no
signup, no paid plan.

```
  #   TOKEN       AMOUNT     PAPER      EXIT  SCORE  RISK
  --  ----------  ---------  ---------  ----  -----  ------
  1   9F8J..pump  1,000.00   $0.001452  -     0  DANGER
  2   9neV..nDa6  10,000.00  -          -     0  DANGER
  3   9zTD..i8P1  5,000.00   -          -     20 DANGER
```

## Why I built it

My Phantom wallet kept filling up with tokens I never bought: airdrops, "rewards",
tokens named after real projects. The wallet showed a number next to each one, and I
could not tell which of those numbers meant anything.

The ones that mattered were the ones the wallet did not show: tokens where the creator
can still mint unlimited supply, tokens with a Token-2022 permanent delegate that can
empty my account, and tokens that simply cannot be sold because no swap route exists.

The first wallet I tested held 18 tokens. Fourteen of them could not be sold. The wallet showed them all the same way.

SolGuard checks all of that in one command.

## Quick start

Python 3.9 or newer. Nothing to install: the standard library is the only dependency.

```bash
git clone <repo-url> solguard && cd solguard
python3 -m solguard scan <WALLET_ADDRESS>
```

On Windows, `python` instead of `python3`:

```powershell
python -m solguard scan <WALLET_ADDRESS>
```

Optional, for a `solguard` command on your PATH:

```bash
python3 -m pip install -e .
solguard scan <WALLET_ADDRESS>
```

## Commands

| Command | What it does |
| --- | --- |
| `solguard scan <wallet>` | Audit every token in a wallet, worst first, with a wallet-level verdict |
| `solguard token <mint>` | Audit a single mint: authorities, Token-2022 extensions, market, sell route |
| `solguard watch <wallet>` | Poll a wallet and report tokens that appear while you watch |

Useful flags:

| Flag | Meaning |
| --- | --- |
| `--json` | Machine-readable output for scripts and bots |
| `--fast` | Skip Jupiter entirely: balances and authorities only, no exit values |
| `--max-quotes N` | How many sell routes to test per scan (default 25) |
| `--limit N` | How many rows to print (default 25) |
| `--top N` | How many bad tokens to explain in detail (default 5) |
| `--rpc URL` | Use your own RPC endpoint instead of the public one |
| `--no-color` | Plain text (also honours `NO_COLOR`) |

Exit codes make it usable in a cron job or a bot:
`0` nothing dangerous found, `1` at least one token is dangerous, `2` the run failed.

## Sample output

```
$ python3 -m solguard scan UpDAs5c2KjEFzoX9xEgjvEWfZdgaXJCLj6b9bea3VgF


SolGuard  v0.1.0  wallet risk report
  wallet   UpDAs5c2KjEFzoX9xEgjvEWfZdgaXJCLj6b9bea3VgF
  network  mainnet-beta  ·  2026-12-12 21:01 UTC

  SOL balance    0.520082 SOL   $29.91   always liquid

  #  TOKEN       AMOUNT     PAPER      EXIT  SCORE  RISK
  -  ----------  ---------  ---------  ----  -----  ------
  1  9F8J..pump  1,000.00   $0.001452  -     0  DANGER
  2  AAnT..pump  1          $0.000001  -     0  DANGER
  3  9neV..nDa6  10,000.00  -          -     0  DANGER
  4  9zTD..i8P1  5,000.00   -          -     20  DANGER
  5  A2hp..pump  500        -          -     0  DANGER
  6  7o7P..pump  100        -          -     0  DANGER
  7  AHHD..pump  1          -          -     0  DANGER
  8  7nJA..XDq5  0.01       -          -     0  DANGER
  ... 10 more token(s) hidden, use --limit to show them

  WHAT IS WRONG
  9F8Jfd..57pump  DANGER 0/100
    x Jupiter reports this token as not tradable: there is no market to sell into.
    ! Thin market: $1,259 of liquidity in total.
  AAnTqw..Ltpump  DANGER 0/100
    x Jupiter reports this token as not tradable: there is no market to sell into.
    ! Thin market: $1,416 of liquidity in total.

  SUMMARY
    tokens             18 total  ·  14 danger  ·  0 high  ·  1 caution  ·  3 low  ·  0 unverified
    paper value        $0.708   (over 3 priced token(s))
    real exit value    $0.708
    trapped            0.01% of priced value

  verdict: LOW   (14 unsellable token(s), but none of them holds value: nothing of yours is stuck)
```

`PAPER` is what the token is worth at the quoted price. `EXIT` is what a real Jupiter
route would actually pay out if you sold the whole balance. When those two disagree,
the token is a trap.

## What it checks

| Check | Source | Why it matters |
| --- | --- | --- |
| Sell route for your full balance | Jupiter quote API | No route means no buyer at that size |
| Paper value vs exit value | Jupiter price + quote | Catches tokens you can see but cannot cash out |
| Mint authority | Mint account | Creator can print unlimited new supply |
| Freeze authority | Mint account | Creator can freeze your account so you cannot sell |
| Frozen token account | Token account | The tokens cannot be moved at all |
| Token-2022 permanent delegate | Mint extensions | A third party can move or burn your tokens |
| Token-2022 transfer hook | Mint extensions | External code runs on every transfer and can block it |
| Token-2022 transfer fee | Mint extensions | A cut is taken on every transfer |
| Liquidity | Jupiter price API | How much money is behind the price |
| Price impact | Jupiter quote | How far your own sale moves the market |

## How the score works

Every token starts at 100 and loses points:

| Finding | Points |
| --- | --- |
| No exit route at your size | -45, score capped at 20 |
| Exit value under 10% of paper value | -35, score capped at 30 |
| Permanent delegate | -30 |
| Frozen account | -30 |
| Mint authority active | -25 |
| Liquidity under $1k | -25 |
| Freeze authority active | -20 |
| Price impact over 25% | -20 |
| Transfer hook | -15 |
| Exit value under 50% of paper value | -10 |
| Liquidity under $10k | -10 |
| Transfer fee | -10 |
| Price impact over 5% | -8 |

A token that Jupiter reports as not tradable scores 0.

| Score | Verdict |
| --- | --- |
| 80-100 | `LOW` |
| 55-79 | `CAUTION` |
| 25-54 | `HIGH` |
| 0-24 | `DANGER` |

The wallet verdict is about **value**, not token count: it reports how much of the
priced token value you could actually exit. A wallet full of worthless spam tokens still
shows `LOW`, with the number of unsellable tokens called out separately, because none of
your own money is stuck. SOL is reported on its own line and never mixed into the token
totals.

## How it works

Four steps, in this order, because each one decides what the next one needs:

1. **Token accounts.** `getTokenAccountsByOwner` for both the SPL Token program and the
   Token-2022 program, then merged per mint (a wallet can hold several accounts of the
   same token).
2. **Mint accounts.** One batched `getMultipleAccounts` call for every mint at once:
   authorities, decimals, and the Token-2022 extension list.
3. **Prices.** Jupiter's public price API, in batches of 50 mints: USD price and on-chain
   liquidity per mint.
4. **Sell routes.** A Jupiter quote per token for the exact balance held, biggest positions
   first. This is the step that produces the `EXIT` column, and the only honest way to ask
   "can I get out".

Nothing is signed and nothing is sent. The tool has no wallet keys and cannot move funds.

```
wallet ──▶ token accounts ──▶ mint accounts ──▶ prices ──▶ sell routes ──▶ score
           (2 RPC calls)      (1 batched call)   (1 call)    (N calls)
```

### JSON output

```json
{
  "tool": "solguard",
  "wallet": "UpDA...VgF",
  "sol": { "lamports": 520082000, "ui": 0.520082, "usd": 29.91 },
  "tokens": [
    {
      "mint": "9F8JfdmMeh...",
      "program": "token-2022",
      "ui_amount": 1000.0,
      "paper_usd": 0.001452,
      "exit_usd": null,
      "score": 0,
      "verdict": "DANGER",
      "findings": [
        { "severity": "critical", "code": "no_market", "message": "Jupiter reports this token as not tradable: there is no market to sell into." }
      ]
    }
  ],
  "summary": {
    "token_count": 18,
    "priced_count": 3,
    "paper_usd": 0.708,
    "exit_usd": 0.708,
    "trapped_share": 0.0001,
    "counts": { "LOW": 3, "CAUTION": 1, "HIGH": 0, "DANGER": 14, "UNKNOWN": 0 },
    "verdict": "LOW"
  }
}
```

That shape is what a bot wrapper would consume: one object per token, one summary, no
parsing of terminal output.

## What it deliberately does not do

- **It never guesses.** If a token has no price feed and its sell route was not tested
  (for example when the quote limit is reached), the verdict is `UNKNOWN`, not `LOW`.
- **It does not measure holder concentration.** That needs `getTokenLargestAccounts`,
  which the public RPC rate limits hard. A paid RPC endpoint would allow it.
- **It does not simulate transactions.** A sell route that exists is not a promise the
  transaction will land; it is the best evidence available without signing anything.
- **It does not sign anything, hold keys, or move funds.** It only reads public data.

## Tests

```bash
python3 -m unittest discover -s tests
```

26 unit tests, no network. The fixtures in `tests/fixtures/` are real captured responses:
token accounts, plain SPL mints, a Token-2022 mint with a permanent delegate and a
transfer hook, and Jupiter quote responses for a tradable token, a non-tradable token and
a token with no route at that size.

## Limits worth knowing

- The public RPC endpoint is rate limited. Scans throttle and retry, but a wallet with
  hundreds of tokens will be slow; point `--rpc` at your own endpoint for that.
- Jupiter's price feed only covers tokens it indexes. A token with no price is not
  necessarily worthless, it is simply not measured.
- The exit value is a quote at the moment of the scan, not a guarantee.

## License

MIT. See `LICENSE`.
