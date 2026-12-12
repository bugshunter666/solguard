# Build log

Notes from building SolGuard. They are here because the interesting part of this project
was not the scoring: it was discovering what the data actually looks like.

## 1. "Is it tradable?" is not the same as "does it have a price"

The first version trusted Jupiter's price feed. A token with a price looked safe.
Then I tested a real wallet and found tokens with a price and no buyer at all.

The fix was to stop asking for a price and start asking for a **quote**: a real swap
route for the exact amount in the wallet. Jupiter answers `TOKEN_NOT_TRADABLE` when there
is no market at all, and `NO_ROUTES_FOUND` when there is a market but not for your size.
Both come back as HTTP 400, so the client has to read the body instead of treating every
400 as a bug.

That distinction is the whole tool: paper value versus what a route would actually pay.

## 2. Token-2022 hides the dangerous parts in extensions

A plain SPL mint has `mintAuthority` and `freezeAuthority` at the top level. A
Token-2022 mint can also carry:

- `permanentDelegate` - a third party that can move or burn your tokens without you
- `transferHook` - an external program that runs on every transfer and can block it
- `transferFeeConfig` - a fee taken on every transfer
- `mintCloseAuthority` - the mint can be closed

They arrive as a list of `{extension, state}` objects under `info.extensions`, not as flat
fields, and only for Token-2022 accounts. Parsing them required reading the raw JSON-RPC
output rather than the SDK types.

## 3. The public RPC endpoint punishes naive code

`api.mainnet-beta.solana.com` returned HTTP 429 within a few seconds of parallel calls.
Two changes fixed it:

- batch mint lookups with `getMultipleAccounts` (100 mints per call instead of 100 calls)
- throttle every request and retry with exponential backoff plus jitter

Holder concentration had to be dropped entirely: `getTokenLargestAccounts` was the first
call to get rate limited, and a tool that half-works is worse than a tool that says what
it does not do.

## 4. "Low risk" was a lie for tokens it could not measure

Early output marked a token with no price and no sell test as `LOW`, because it started at
100 and lost no points. That is exactly the wrong answer: it looked safe because nothing
was checked.

Now a token that could not be measured at all is `UNKNOWN` with no score, and the wallet
summary says how many tokens were unverified.

## 5. Dust changes the meaning of a finding

A token worth $0.000001 with no sell route is technically a trap, but it is a trap that
costs nothing. A token worth $40 with no sell route is the reason this tool exists.
The scoring caps the "no route" finding into `DANGER` only when the position is worth
something; dust keeps the finding but not the alarm.

Same for the wallet verdict: it is about trapped **value**, and a wallet full of worthless
spam still reads `LOW` with the count of unsellable tokens called out on its own line.

## 6. What I would do next

- Holder concentration and top-10 share, with an RPC endpoint that allows it
- Simulate the sell transaction, not just the quote
- A Telegram bot wrapper so it can watch a wallet without a terminal open
- Cache prices and mint accounts between runs; a scan repeats most of its work
