# Whirlpool false positives

The `manual` list in [false_cjtxs.json](false_cjtxs.json) identifies transactions
to exclude from the Whirlpool rounds detected by Dumplings.

## Block 815011

Dumplings classified [`4a49f53d…`][tx] as a round of the 0.5 BTC pool. It
creates five outputs of 0.5 BTC each and spends four outputs from earlier
Whirlpool rounds. We exclude only this transaction and keep the four earlier
rounds. The transaction violates the coordinator's ordering rules for both
inputs and outputs. The remaining input would also fail the standard Tx0 check.

**TXID** `4a49f53d798e64fcca6c5e31baab359e4fcf37e4dd118fff3af1cd0220d2904a`

### Why use whirlpool-server 0.23.36 as the reference?

[Block 815011][block] has a timestamp of 2023-11-02 19:37:55 UTC.
The [last commit on Samourai's public `develop` branch][original] dates
to April 2020. That [earlier implementation][original-build] already sorted
both inputs and outputs. For the 2023 code we use the [server archive][archive].
Its [Maven configuration][scm] identifies the original Samourai Git repository.

In the [archived tags][tags], [`0.23.36`][release36] (2023-05-15) is the
last tag before the block. The next tag, [`1.0.0`][release100], dates to
2024-03-20. The archive also contains a [release commit for `0.23.37`][release37]
on 2023-05-16 without a corresponding tag. The blockchain does not identify
the exact build running on the coordinator.

We checked all 24 commits on the paths from `0.23.36` through
[`9fc25ba`][last], the last archived commit before the block timestamp.
All used the same BIP69 sorting and the same rule for inputs whose parent
lacked an `OP_RETURN`. The table links to the relevant methods in three
of those revisions.

| Revision | Round construction | Input provenance | Tx0 fee data |
| --- | --- | --- | --- |
| [`0.23.36`][release36] (May 15) | [BIP69 sorting][build] | [Rejection rule][reject] | [`OP_RETURN`][opreturn] |
| [`0.23.37`][release37] (May 16) | [BIP69 sorting][build37] | [Rejection rule][reject37] | [`OP_RETURN`][opreturn37] |
| [`9fc25ba` development snapshot][snapshot] (October 28) | [BIP69 sorting][buildOct] | [Rejection rule][rejectOct] | [`OP_RETURN`][opreturnOct] |

To check the dates and commit range in a clone of the archived server:

```sh
git for-each-ref --sort=-creatordate --format='%(creatordate:short) %(refname:short) %(*objectname:short)' refs/tags
git log -1 --before=2023-11-02T19:37:55Z 3b3b1ad4ced19d4234d9ba1e162eafdaccd0a4cd
git rev-list --ancestry-path --count '0.23.36^..9fc25ba'
```

### How the coordinator built a round

On [entering the signing phase][signing], the server called
[`MixService.computeTransaction`][build] to sort both inputs and outputs
according to [BIP69][bip69]. Two adjacent pairs in the [transaction data][json]
are enough to check both violations. Indices below start at zero.

- The [input comparator][inputs] sorts by previous transaction hash in
  ascending order, then by output index. In `vin[1]` and `vin[2]`,
  `b6ee5f5a…` precedes `50e20874…`.
- The [output comparator][outputs] breaks ties in value by comparing script
  bytes. In `vout[0]` and `vout[1]`, `00149585…` precedes `00141248…`.

The [Samourai client][client] signed with `SIGHASH_ALL` without `ANYONECANPAY`.
Under [BIP143][bip143], changing either order after signing would invalidate
the signatures. The server [verified the signatures and broadcast the transaction][broadcast].

### Why the additional input matters

Inputs 0, 1, 2 and 4 spend outputs of earlier rounds
[`0a749eb0…`][p0], [`b6ee5f5a…`][p1], [`50e20874…`][p2] and
[`23de5290…`][p4], respectively. The **fourth input** (`vin[3]`) spends
output 0 of [`22991a07…`][parent] in block 815008. It contributes
0.50008369 BTC. All three outputs of that parent are P2WPKH, so it has
no `OP_RETURN` output.

The server [looked for a zero-value `OP_RETURN` with fee data][opreturn]
in a funding transaction (Tx0). Without it, [decoding failed][decode].
The server then [rejected the input][reject] unless its database contained
[a previous round matching the parent TXID and denomination][lookup].

The server could skip this check in [test mode][test] or for
[explicitly whitelisted TXIDs][whitelist]. Neither exception changes the
sorting in `computeTransaction`.

### Comparison with historical rounds

| Field | Sampled Whirlpool rounds | [`4a49f53d…`][tx] |
| --- | --- | --- |
| Input and output order | Both follow BIP69 | Neither follows BIP69 |
| `nSequence` on every input | `0xffffffff` | `0xfffffffd` |
| Version | `1` | `2` |
| `nLockTime` | `0` | `815008` |

- **Ordering.** Of 541,131 candidates in the CRoCS Whirlpool dataset of
  2024-08-02 (`whirlpool_coinjoin_tx_info.zip`), only `4a49f53d…` failed BIP69.
  The dataset omits input sequences.
- **All four fields.** We checked full transactions for a random sample of
  3,000 candidates across all four pools. All matched the middle column.
  For two public examples from the 0.5 BTC pool, compare [block 812229][before]
  and [block 815448][after].

The draw used Python's `random.Random(20261121).sample(txids, 3000)`.
The input list concatenated the `coinjoins` keys in their original JSON order
from the `50M`, `5M`, `1M` and `100k` files in the archive. Sorting by block
time before sampling changes the selection.

The server [constructed the transaction and its inputs][build] using
bitcoinj without explicitly setting the version, sequences or locktime.
The values above are observations from the sample. The [server build][deps]
uses ExtLibJ 0.0.35.1, which [declares bitcoinj-core 003][bitcoinj].
We could not verify the constructor defaults in that exact library release.

[tx]: https://mempool.space/tx/4a49f53d798e64fcca6c5e31baab359e4fcf37e4dd118fff3af1cd0220d2904a
[block]: https://mempool.space/block/0000000000000000000344be4f8788f33a3cc1c4f481fc0f7b05bfdf8578b4fa
[json]: https://mempool.space/api/tx/4a49f53d798e64fcca6c5e31baab359e4fcf37e4dd118fff3af1cd0220d2904a
[original]: https://github.com/Samourai-Wallet/whirlpool-server/commit/f23c2d3a49ce7c2fb3bc82c06c6284a6bd37cea0
[original-build]: https://github.com/Samourai-Wallet/whirlpool-server/blob/f23c2d3a49ce7c2fb3bc82c06c6284a6bd37cea0/src/main/java/com/samourai/whirlpool/server/services/MixService.java#L668-L716
[archive]: https://github.com/Archive-Samourai-Wallet/whirlpool-server/tree/3b3b1ad4ced19d4234d9ba1e162eafdaccd0a4cd
[scm]: https://github.com/Archive-Samourai-Wallet/whirlpool-server/blob/b7a70e65bb590ac9e9dea3f0f15dcfe66b13696a/pom.xml#L167-L170
[tags]: https://github.com/Archive-Samourai-Wallet/whirlpool-server/tags
[release36]: https://github.com/Archive-Samourai-Wallet/whirlpool-server/commit/b7a70e65bb590ac9e9dea3f0f15dcfe66b13696a
[release37]: https://github.com/Archive-Samourai-Wallet/whirlpool-server/commit/914f70c3462633137dc6e773c9559c821f43cdf4
[release100]: https://github.com/Archive-Samourai-Wallet/whirlpool-server/commit/881ac1e8b7980ab3916803d2b0bd405541ce2052
[last]: https://github.com/Archive-Samourai-Wallet/whirlpool-server/commit/9fc25ba19907f2d33feb950e337f7e81941dc9a0
[snapshot]: https://github.com/Archive-Samourai-Wallet/whirlpool-server/blob/9fc25ba19907f2d33feb950e337f7e81941dc9a0/pom.xml#L4-L7
[build]: https://github.com/Archive-Samourai-Wallet/whirlpool-server/blob/b7a70e65bb590ac9e9dea3f0f15dcfe66b13696a/src/main/java/com/samourai/whirlpool/server/services/MixService.java#L751-L799
[reject]: https://github.com/Archive-Samourai-Wallet/whirlpool-server/blob/b7a70e65bb590ac9e9dea3f0f15dcfe66b13696a/src/main/java/com/samourai/whirlpool/server/services/InputValidationService.java#L73-L91
[opreturn]: https://github.com/Archive-Samourai-Wallet/whirlpool-server/blob/b7a70e65bb590ac9e9dea3f0f15dcfe66b13696a/src/main/java/com/samourai/whirlpool/server/services/Tx0ValidationService.java#L252-L278
[build37]: https://github.com/Archive-Samourai-Wallet/whirlpool-server/blob/914f70c3462633137dc6e773c9559c821f43cdf4/src/main/java/com/samourai/whirlpool/server/services/MixService.java#L751-L799
[reject37]: https://github.com/Archive-Samourai-Wallet/whirlpool-server/blob/914f70c3462633137dc6e773c9559c821f43cdf4/src/main/java/com/samourai/whirlpool/server/services/InputValidationService.java#L73-L91
[opreturn37]: https://github.com/Archive-Samourai-Wallet/whirlpool-server/blob/914f70c3462633137dc6e773c9559c821f43cdf4/src/main/java/com/samourai/whirlpool/server/services/Tx0ValidationService.java#L252-L278
[buildOct]: https://github.com/Archive-Samourai-Wallet/whirlpool-server/blob/9fc25ba19907f2d33feb950e337f7e81941dc9a0/src/main/java/com/samourai/whirlpool/server/services/MixService.java#L729-L776
[rejectOct]: https://github.com/Archive-Samourai-Wallet/whirlpool-server/blob/9fc25ba19907f2d33feb950e337f7e81941dc9a0/src/main/java/com/samourai/whirlpool/server/services/InputValidationService.java#L73-L91
[opreturnOct]: https://github.com/Archive-Samourai-Wallet/whirlpool-server/blob/9fc25ba19907f2d33feb950e337f7e81941dc9a0/src/main/java/com/samourai/whirlpool/server/services/Tx0ValidationService.java#L252-L278
[signing]: https://github.com/Archive-Samourai-Wallet/whirlpool-server/blob/b7a70e65bb590ac9e9dea3f0f15dcfe66b13696a/src/main/java/com/samourai/whirlpool/server/services/MixService.java#L597-L605
[bip69]: https://bips.dev/69/
[inputs]: https://github.com/Archive-Samourai-Wallet/extlibj/blob/e0b2a600b57fb65aaf05ce4c163344db7ac6eb0e/java/com/samourai/wallet/bip69/BIP69InputComparatorGeneric.java#L9-L53
[outputs]: https://github.com/Archive-Samourai-Wallet/extlibj/blob/e0b2a600b57fb65aaf05ce4c163344db7ac6eb0e/java/com/samourai/wallet/bip69/BIP69OutputComparatorGeneric.java#L11-L56
[client]: https://github.com/Archive-Samourai-Wallet/whirlpool-client/blob/0343f73f009a8c64592964938eb31cf376f76060/src/main/java/com/samourai/whirlpool/client/mix/handler/PremixHandler.java#L34-L47
[bip143]: https://bips.dev/143/
[broadcast]: https://github.com/Archive-Samourai-Wallet/whirlpool-server/blob/b7a70e65bb590ac9e9dea3f0f15dcfe66b13696a/src/main/java/com/samourai/whirlpool/server/services/MixService.java#L543-L568
[p0]: https://mempool.space/tx/0a749eb05e067c5b3476c538e9cdc782a7a64a97ff04209589298bc9a155b70b
[p1]: https://mempool.space/tx/b6ee5f5ae4b39d8c0e7e9d67b61521026144f0702a11f327d04a09f2a62c3523
[p2]: https://mempool.space/tx/50e20874dada489f025c80cd141f1e6a83373f5329d1b27e6813bb67ff8eb462
[p4]: https://mempool.space/tx/23de5290e2d6e6480a67c855c96bfb06403f660f85f908a4ec1921530d1d5519
[parent]: https://mempool.space/tx/22991a0798e7e2aadfeda8e05bf9735bce0e4d10dbbed785a41fca9eca00149b
[decode]: https://github.com/Archive-Samourai-Wallet/whirlpool-server/blob/b7a70e65bb590ac9e9dea3f0f15dcfe66b13696a/src/main/java/com/samourai/whirlpool/server/services/Tx0ValidationService.java#L90-L95
[lookup]: https://github.com/Archive-Samourai-Wallet/whirlpool-server/blob/b7a70e65bb590ac9e9dea3f0f15dcfe66b13696a/src/main/java/com/samourai/whirlpool/server/services/DbService.java#L99-L101
[test]: https://github.com/Archive-Samourai-Wallet/whirlpool-server/blob/b7a70e65bb590ac9e9dea3f0f15dcfe66b13696a/src/main/java/com/samourai/whirlpool/server/services/InputValidationService.java#L48-L60
[whitelist]: https://github.com/Archive-Samourai-Wallet/whirlpool-server/blob/b7a70e65bb590ac9e9dea3f0f15dcfe66b13696a/src/main/java/com/samourai/whirlpool/server/services/RegisterInputService.java#L102-L111
[before]: https://mempool.space/tx/1a918b1c3c4a2738596d222e4309a14abefff141d7eed1ea9d9c5e7ddcc0dfab
[after]: https://mempool.space/tx/f2e58fb52617e3f9e780d0ca42aca7f0753779f4559e1f08ac82abd8c1606d2c
[deps]: https://github.com/Archive-Samourai-Wallet/whirlpool-server/blob/b7a70e65bb590ac9e9dea3f0f15dcfe66b13696a/pom.xml#L45-L49
[bitcoinj]: https://github.com/Archive-Samourai-Wallet/extlibj/blob/e0b2a600b57fb65aaf05ce4c163344db7ac6eb0e/pom.xml#L30-L34
