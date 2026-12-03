# ledger

Reads bank, card and PayPal statements (CSV) and prints the total of each month:

    python3 -m ledger bank:samples/bank.csv card:samples/card.csv paypal:samples/paypal.csv --currency EUR --decimal ,

Amounts may be written `1,234.56`, `-12.50`, `(12.50)` (negative) or `$12`; dates `2026-03-01`, `03/01/2026` or
`1 Mar 2026`. Amounts are kept as integer cents. Tests: `python3 -m unittest -q`
