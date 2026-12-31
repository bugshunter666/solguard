# solguard

A read-only risk audit for any Solana wallet or token.

```
pipx install solguard
```

## Example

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
```

MIT. Source and issues: https://github.com/bugshunter666/solguard
