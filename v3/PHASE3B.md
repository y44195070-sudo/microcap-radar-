# Phase 3B · capital review, checkpoint 1

Run offline with Python 3.12 from the repo root. Use the Phase 3A output and the two original capture folders. The supplemental folder is a Store with manifest.json mapping additional document keys to metadata. Supply the externally recorded digest of transport.encode(capital_review.inputs(root,supp)). Refuse observations after the cutoff. The index date remains the original snapshot date even if downloaded later.

```sh
python -B -m unittest discover -s v3
python -B v3/capital_review.py --root r3post --base captures/dec14 --prior extra3 --supp extrab --cut "$UTC" --pin "$PIN" --out review.json
```

Keep source archives and review outputs private. The CLI reads no Outcomes. Each accession retains URL, observation, digest and acceptance. Offsets refer to normalized Unicode text by sequence. Malformed submissions are quarantined as a whole. Missing inputs and pin conflicts stop the run.

Date and text matches are candidates only. A date may refer to a restated period or another class. No automatic promotion to current O/S, float or available capital. Each term rule retains the first mention per document part, including negations and proposed terms. A narrow S-1 exercise scenario requires matched cover components and a matching hypothetical total in text. It excludes other instruments and does not forecast exercise or a price target.

capital.py provides separate arithmetic for reviewed inputs. Each ledger requires a single issuer and class, ordered events and unique economic IDs. Re-anchor after any effective split. Never apply retrospective adjustments twice. Contract balances require one version, denomination, complete draw history and a separate legal availability check. Split overlapping ownership into disjoint lots before subtraction. Unverified ownership is not a lockup. Neither completeness flag is enabled by the CLI. These functions cannot validate source completeness or establish tradability.
