# Superteam Earn submission — exact text to paste

Listing: Build Station: Winter Challenge | Race Updates
https://superteam.fun/earn/listing/build-station-winter-challenge-race-updates/

Fill the three placeholders first: `<VIDEO_LINK>`, `<POST_LINK>`, `<REPO_LINK>`.

---

## If there is a title / one-line field

> SolGuard — a wallet risk auditor that shows what you can actually sell

## If there is a description field

> SolGuard is a command-line tool that audits any Solana wallet and answers the question a
> portfolio screen never answers: if I sold this right now, would anything come out?
>
> It reads the wallet's token accounts, then the mint accounts behind them (mint and freeze
> authorities, plus Token-2022 extensions such as a permanent delegate, a transfer hook or
> a transfer fee), and then asks Jupiter for a real swap route for the exact balance held.
> That route is what produces the "exit value" column, and the gap between paper value and
> exit value is the whole point: in the first wallet I tested, 14 of 18 tokens had no sell
> route at all while the wallet showed a price next to every one of them.
>
> No wallet keys, no transactions, no paid APIs: public Solana RPC and Jupiter's public
> price and quote endpoints only. Python standard library only, 26 unit tests against
> captured real responses, MIT licensed.

## Anything Else (paste this whole block)

```
Entry 1 — SolGuard, a Solana wallet risk auditor.

Video 1 (<DATE>): <VIDEO_LINK>
Public post (<DATE>): <POST_LINK>
Code: <REPO_LINK>

What it does: one command audits a wallet and reports, per token, who can still mint it,
who can freeze it, which Token-2022 extensions apply, how much liquidity backs it, and
what a real Jupiter sell route would pay for the exact balance held. The gap between paper
value and exit value is the headline number.

What I learned so far, in case it is useful to another builder:
1. A price is not a market. Asking Jupiter for a quote on my real balance found tokens
   with a price feed and no buyer; the quote is the honest test.
2. Token-2022 keeps the dangerous parts in extensions, not in the top-level fields.
   permanentDelegate and transferHook never show up in a wallet UI.
3. The public RPC rate limits fast. Batching mint lookups and backing off turned a broken
   script into a tool.
4. My first scoring called an unmeasured token "low risk" because it started at 100. It
   now reports UNKNOWN and says how many tokens it could not verify.

Sessions and support: registered for Build Station: Winter Challenge (<DATE>) and joined
<SESSION NAME> on <DATE>. <DELETE THIS LINE IF NOT TRUE>

Solo entry, no team.
```

## If the form asks for a wallet address

This bounty pays through Superteam Earn, not on-chain, so the Earn payout address is what
matters. If a field asks for a Solana address, it is:
`5762vxcc86gS4jtndhySs6b73RJCTuWuGJtYdu7pTKqo`

## Notes

- One entry per person. Keep this entry and add later videos as updates instead of
  submitting a second one.
- The video must be public and stay public until winners are announced (January 2027).
- Deadline: 19 January 2027, 18:59 Cairo time (23:59 Vietnam time). Earlier is better:
  consistency is part of the judging, and a second update before the deadline is worth
  more than a perfect first one.
