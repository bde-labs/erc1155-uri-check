# erc1155-uri-check

Check an ERC-1155 uri template, a token-ID list, and a metadata folder offline.

[![Checks](https://github.com/bde-labs/erc1155-uri-check/actions/workflows/checks.yml/badge.svg)](https://github.com/bde-labs/erc1155-uri-check/actions/workflows/checks.yml) ![Python 3.9+](https://img.shields.io/badge/python-3.9%2B-blue) ![Zero Dependencies](https://img.shields.io/badge/dependencies-none-brightgreen) ![MIT License](https://img.shields.io/badge/license-MIT-green)

## Quickstart

Run directly with `uvx` or install with `pipx` (Python 3.9+, zero dependencies):

```sh
# Run without installing on your own template, ID list and metadata folder
uvx --from git+https://github.com/bde-labs/erc1155-uri-check erc1155-uri-check --uri 'https://example.invalid/meta/{id}.json' --ids IDS.txt DIR

# Or install as a CLI command
pipx install git+https://github.com/bde-labs/erc1155-uri-check
erc1155-uri-check --uri 'https://example.invalid/meta/{id}.json' --ids IDS.txt DIR

# Or clone the repository and run on a bundled sample
git clone https://github.com/bde-labs/erc1155-uri-check.git && cd erc1155-uri-check
python3 -B -m erc1155_uri_check --uri 'https://example.invalid/meta/{id}.json' --ids samples/clean-ids.txt samples/clean
```

The bundled clean sample exits 0:

```
314592 hex info: 000000000000000000000000000000000000000000000000000000000004cce0
0x2a hex info: 000000000000000000000000000000000000000000000000000000000000002a
0 hex info: 0000000000000000000000000000000000000000000000000000000000000000
000000000000000000000000000000000000000000000000000000000004cce0.json substituted info: image becomes "https://s3.amazonaws.com/your-bucket/images/000000000000000000000000000000000000000000000000000000000004cce0.png"
000000000000000000000000000000000000000000000000000000000000002a.json substituted info: image becomes "https://example.invalid/images/000000000000000000000000000000000000000000000000000000000000002a.png"
000000000000000000000000000000000000000000000000000000000000002a.json substituted info: localization.uri becomes "https://example.invalid/meta/{locale}/000000000000000000000000000000000000000000000000000000000000002a.json"
0000000000000000000000000000000000000000000000000000000000000000.json field-unknown info: "attributes" is not a field of the standard's schema; allowed
table: id file present
table: 314592 000000000000000000000000000000000000000000000000000000000004cce0.json yes
table: 0x2a 000000000000000000000000000000000000000000000000000000000000002a.json yes
table: 0 0000000000000000000000000000000000000000000000000000000000000000.json yes
not checked: whether any URL answers, image contents, the contract's uri() return value, ERC-165, events
```

An offline checker for a made-up ERC-1155 `uri` template, a list of made-up token IDs and a folder of made-up metadata files.

Engineering demo on made-up data. It is not about any real token, contract or project. It never contacts a network. It does not judge any token's value, rarity or price.

## Run

```
python3 -B -m erc1155_uri_check [--standard erc1155|erc721] --uri TEMPLATE --ids IDS.txt DIR
bash check
```

Python 3.9 or newer, standard library only. `-B` keeps Python from writing `__pycache__`.

## Input

- `--uri TEMPLATE`: the text a contract's `uri` function returns, for example `https://example.invalid/meta/{id}.json`.
- `--ids IDS.txt`: one token ID per line, as decimal digits (`314592`) or as `0x` hex (`0x4cce0`). Blank lines and lines that start with `#` are skipped. Spaces, tabs and carriage returns around an ID are ignored.
- `DIR`: the metadata files. A file's name is the template's last path segment (cut the template at the first `?` or `#`, then take the text after the last `/`) with every `{id}` replaced. For `meta/{id}.json` the file for token 314592 is `000000000000000000000000000000000000000000000000000000000004cce0.json`. Only regular files directly in `DIR` count; folders and symbolic links are skipped. The tool first lists the file names only. It then reads each expected file one at a time, when that file is checked. It never reads orphan or near-name files. Each read refuses a symbolic link or any non-regular file, so a name swapped after the listing is reported `unreadable` and its target is never read. The tool opens `DIR` once and lists and reads every file through that open folder, so renaming or replacing `DIR` (or a folder above it) after the listing cannot send a read to another folder. A symbolic link given as `DIR` itself is followed when it is opened.
- `--standard`: `erc1155` (default) or `erc721`.

## Rules used

The standard says (ERC-1155, "Metadata", "ERC-1155 Metadata URI JSON Schema" and "Localization"):
- If `{id}` is in a URI, clients replace it with the token ID in hexadecimal: lower-case `[0-9a-f]`, no `0x` prefix, left-padded with zeros to 64 characters. Token 314592 becomes `000000000000000000000000000000000000000000000000000000000004cce0`.
- The same applies to `{id}` inside any JSON value of a metadata file.
- The schema lists `name` (string), `decimals` (integer), `description` (string), `image` (string), `properties` (object) and `localization` (object). None is required. `localization` requires `uri`, `default` and `locales`; its `uri` should contain `{locale}`.
- Token IDs are `uint256`: 0 to 2^256 - 1.

ERC-721's metadata schema lists only `name`, `description` and `image`, and ERC-721 defines no `{id}` substitution. With `--standard erc721` the tool still builds file names with the ERC-1155 rule and says so. In `erc721` mode, `decimals`, `properties` and `localization` get only the `erc1155-field` info. The tool does not check their types or contents, so `"properties": []` is not an error.

This README says what the standard says. It does not say what any wallet, marketplace or indexer does.

## Output

One line per finding, `<target> <check-id> <severity>: <message>`, where the target is `uri`, an ID as written, or a file name. A target that is not printable ASCII without spaces is shown JSON-quoted. Then a table (`table: id file present`) and one footer line.

| check-id | severity | meaning |
|---|---|---|
| `no-id` | error (info with `erc721`) | the uri has no `{id}` |
| `id-case` | warning | the uri has `{ID}`, `{Id}`, `%7Bid%7D` or another spelling; it is not substituted |
| `id-twice` | warning | `{id}` appears more than once; each one is substituted |
| `erc721-id` | info | `erc721` with `{id}` in the uri |
| `files-skipped` | info | the last path segment has no `{id}`, so `DIR` is not checked |
| `id-format` | error | not decimal digits or `0x` hex, or longer than 100 characters |
| `id-range` | error | 2^256 or more |
| `id-duplicate` | warning | the same token ID was listed before; it is checked once |
| `hex` | info | the 64-character form of each ID |
| `missing` | error | no file has the exact name |
| `near-name` | warning | a file uses decimal digits, a `0x` prefix, upper-case hex or no zero padding |
| `orphan` | warning | no listed ID maps to this file |
| `unreadable` | error | the file is in `DIR` but cannot be opened or read |
| `json` | error | the file is not one strict JSON object |
| `type` | error | a listed field has the wrong JSON type (`decimals` and `properties`: `erc1155` only) |
| `localization` | error or warning | a missing or wrong `localization` part (warning for a `uri` without `{locale}` and for a `default` that is not in `locales`; `erc1155` only) |
| `substituted` | info | a string value with `{id}`, as it reads after substitution (`erc1155` only) |
| `field-unknown` | info | a top-level key outside the six schema fields; allowed |
| `erc1155-field` | info | `erc721`: `decimals`, `properties` or `localization` |

Two checks are a little stricter than the schema text: `decimals` must be a JSON integer literal (`18.0` is refused), and the items of `localization.locales` must be strings (the schema only says "array"; its description says the items are locales).

Strict JSON means: UTF-8, at most 1,000,000 bytes, no duplicate keys, no `NaN` or `Infinity`, integers of at most 100 digits. A trailing comma is named with the line and column of the comma. The tool finds it itself, because Python's own message for it differs between versions.

The EIP's second JSON Schema block (the one with `localization`) has a comma before `}` on line 7, so it is not valid JSON. A test keeps that text.

Exit code: 1 if any finding is an error, else 0. Exit 2 for a usage error, an unreadable or empty ID list, an ID list that is not UTF-8 or larger than 1,000,000 bytes, an unreadable `DIR`, or a `DIR` with more than 10,000 files. The file count is checked before any file is read.

## Not covered

Whether any URL answers, image contents, the contract's `uri()` return value, ERC-165, events, IPFS or Arweave, marketplace-specific fields such as the layout of `attributes`, and what real clients do.

## Sources

- ERC-1155: Multi Token Standard, https://eips.ethereum.org/EIPS/eip-1155 (CC0).
- ERC-721: Non-Fungible Token Standard, https://eips.ethereum.org/EIPS/eip-721 (CC0).

## Contributing

Bug reports and sanitized fixtures are welcome. Open an [issue](https://github.com/bde-labs/erc1155-uri-check/issues) or start a [discussion](https://github.com/bde-labs/erc1155-uri-check/discussions). Run `bash check` from the repository root to verify all tests offline.
