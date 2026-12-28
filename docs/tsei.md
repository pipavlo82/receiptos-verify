# Comparing a source record with an export

The `receiptos.verify.tsei.v1` profile runs Transformation-Stable Evidence Interoperability (TSEI) in the standard v2 verifier. The same signed pair reaches the CLI, the local UI and the hosted Verify API. No external service is needed to evaluate a pair.

A receipt may have a valid signature and a reproducible digest even if the exported amount is wrong. This profile asks a second question. Did the export preserve the content, subject and policy of the source?

## Try the controls

Open [Verify](https://re4ctor.com/verify#tsei), select a TSEI control and verify the evidence. The controls use synthetic awards and ephemeral test signers. Each control carries a complete signed pair. The expected labels are separate and never enter the verification call.

| ID | Export | Crystal and signature | RVR | Semantic ABI | PRF on source | TSEI | Overall |
| --- | --- | --- | --- | --- | --- | --- | --- |
| [T01](../examples/tsei/T01.json) | Key order and whitespace change | VERIFIED | REPRODUCED | COMPATIBLE | PRESERVED | PRESERVED | VERIFIED |
| [T02](../examples/tsei/T02.json) | Amount changes from 50 to 51 | VERIFIED | REPRODUCED | COMPATIBLE | PRESERVED | VIOLATED | CONTRADICTED |
| [T03](../examples/tsei/T03.json) | Policy ID changes | VERIFIED | REPRODUCED | COMPATIBLE | PRESERVED | VIOLATED | CONTRADICTED |

The 68 earlier controls and their original meanings are preserved. Use the commands below from the repository root after installing the [project prerequisites](../README.md). The builder writes to a new directory and refuses an existing one.

```sh
node tools/tsei-example.mjs T01 --out example-pass
node src/cli.mjs verify example-pass/request.json example-pass/bundle.json --text
node tools/tsei-example.mjs T02 --out example-change
node src/cli.mjs verify example-change/request.json example-change/bundle.json --text
```

The second verification returns exit code 2. A fresh fixture uses a new ephemeral Ed25519 test key. Expect the same verdict and a different signature. To replay the exact saved bytes, use the request and bundle from a checked-in control.

## Compare your own public test records

Each file must contain exactly three top-level properties. Both identifiers are nonblank strings. Content is a JSON object. For example, save the following two documents as `source.json` and `export.json`.

```json
{"subject":"order-17","policy":"invoice-v1","content":{"amount":50,"currency":"USD"}}
```

```json
{"content":{"currency":"USD","amount":50},"policy":"invoice-v1","subject":"order-17"}
```

```sh
node tools/tsei-example.mjs source.json export.json --out example-local
node src/cli.mjs verify example-local/request.json example-local/bundle.json
```

For a public synthetic example, open the two generated files in Verify and choose **Verify evidence**. Keep sensitive files local. Both documents are recoverable from the bundle. The example builder trusts its own temporary test key and pins the observed pair for demonstration. It cannot establish the identity or authorization of a real issuer. In independent use, choose the expected digest, trust keys, policy and subject separately from the received bundle. An ordinary JSON pair carries no award guarantee and reports PRF as `NOT_REQUESTED`.

## Contract

- Both the caller request and the signed statement select `receiptos.verify.tsei.v1` and the `rvr` adapter. The product requires `DOMAIN_ADAPTERS` for this profile even if the caller omits that layer. The existing v2 schema, projections and other profiles retain their original semantics.
- The artifact is a canonical JSON object with exactly `schema`, `source` and `target`. The schema is `receiptos.tsei.json-pair.v1`. The other two values are the original JSON texts as strings. Strict UTF-8 parsing rejects duplicate keys, invalid Unicode, fractions, unsafe integers, unsafe keys, unexpected envelope fields and excessive nesting. Whitespace and key order inside each record may vary. Array order, string content and scalar types matter.
- The `SHA256_EQUALS` claim, subject artifact digest, manifest, Crystal `changes.diff_sha256` and observed RVR digest must name the same pair bytes. The subject kind is `tsei-json-pair`. Subject and policy versions are `1`. Their requested and signed IDs must match the source record. Semantic ABI checks the caller-selected claim surface against the signed one.
- For the optional `award-actual-settlement-v0` guarantee, source `content` equals the canonical upstream `{award, settlements}` and `award.target_ref` equals the subject. PRF checks the caller-selected relation digest, native result and downstream dependencies. The signed guarantee cannot be silently omitted from the request. A PRF success describes the source only. TSEI evaluates the export.
- The fixed [bridge](../src/adapters/native/tsei-bridge.ts) invokes the [pinned Crystal Receipt engine](../provenance/tsei-sources.json). Each record produces four observations. N is the full canonical content string, S is the policy ID, A is the SHA-256 digest of the original JSON text and F is the subject ID. F is assigned by the native default. A policy change counts as a violation. Success requires all four observations to be covered, one per class, and agreement between the native result and direct comparisons. No user-provided transformation code or normalizer runs.
- The v2 report stores the result under `layers.DOMAIN_ADAPTERS` with `provenance.profileId` and `nativeResult`. The latter contains coverage counts, comparisons, digests and a diagnostic sample of at most three changed JSON Pointers of up to 240 characters each. `moreChanges` marks truncation. The sample has no effect on the verdict. A missing runtime or incomplete native result cannot yield success.

The comparison concerns two supplied observations. It does not prove who exported them, that the named process ran, or that the source was true. All other required checks still apply.

## Reproduce the checks

```sh
node tools/check-sources.mjs
node --test --test-concurrency=1 tests/tsei.test.mjs tests/tsei-boundary.test.mjs tests/ui-v2.test.mjs
```

The [native source](https://github.com/pipavlo82/crystal-receipt/tree/45b46bf7df3a60b32583291f577a36bf19d22f00/src/receiptos/challenge) and [TSEI v0 specification](https://github.com/pipavlo82/crystal-receipt/blob/45b46bf7df3a60b32583291f577a36bf19d22f00/docs/TRANSFORMATION_STABLE_EVIDENCE_INTEROPERABILITY_V0.md) are pinned to the same commit as the existing Crystal receipt adapter.
