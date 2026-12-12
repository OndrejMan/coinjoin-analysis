# Whirlpool false positives

The `manual` list in [false_cjtxs.json](false_cjtxs.json) identifies transactions
to exclude from the Whirlpool rounds detected by Dumplings.

## Block 815011

Transaction [`4a49f53d…`](https://mempool.space/tx/4a49f53d798e64fcca6c5e31baab359e4fcf37e4dd118fff3af1cd0220d2904a)
resembles a round of the 0.5 BTC pool. It spends four outputs from earlier
Whirlpool rounds and one additional input of 0.50008369 BTC. It creates five
outputs of 0.5 BTC each.

The transaction differs from the rounds the Samourai Whirlpool coordinator
created at the time.

| Field | Coordinator rounds | `4a49f53d…` |
| --- | --- | --- |
| Input and output order | Both follow BIP69 | Neither follows BIP69 |
| `nSequence` on every input | `0xffffffff` | `0xfffffffd` |
| Version | `1` | `2` |
| `nLockTime` | `0` | `815008` |

The [transaction that funded the additional input](https://mempool.space/tx/22991a0798e7e2aadfeda8e05bf9735bce0e4d10dbbed785a41fca9eca00149b)
also lacks the `OP_RETURN` output required for a Whirlpool funding transaction
(Tx0). We therefore exclude `4a49f53d…` and keep the four earlier rounds in
the analysis.
