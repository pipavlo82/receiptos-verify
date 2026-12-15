# NOSAI revocation evidence | ReceiptOS contribution candidate

Pavlo Tvardovskyi · 15 December 2026 · AI-assisted local research · [Discussion 2](https://github.com/NOSAI-Federation/community/discussions/2#discussioncomment-20432603)

**Eight comparisons matched on the fields below.** The most informative result is a pair of identical reader inputs. Both E3 readers see active notices 1, 2′ and 3. Only a reviewer with a prior commitment to 2 can detect a conflict. That digest does not reveal the contents of 2.

## Quick replay

Use Linux with Python 3.12, Python cryptography 41.0.7, Node 24 and OpenSSL on PATH. Tested versions are in [environment.json](observed/environment.json). Node 20 returns unsupported_runtime. The commands run offline once those dependencies are present. From this directory run

```sh
set -eu
sha256sum -c SHA256SUMS
T=$(mktemp -d)
python3 -IB replay.py "$T/run"
cmp observed/observations.json "$T/run/observations.json"
diff -r observed/inputs "$T/run/inputs"
diff -r observed/reviewer "$T/run/reviewer"
python3 -IB generate.py "$T/fresh"
python3 -IB replay.py "$T/second" "$T/fresh"
```

The fixed run must reproduce the observations byte for byte. The second creates fresh signing keys for A/B/D and E3. Its signed bytes and digests will differ. The same decisions must pass. No private signing material is saved. For a direct view, see [the comparison](observed/run.txt), [observations](observed/observations.json) and [case paths](CASES.json).

## What is pinned

- [Val's eight expected files](https://github.com/altrudev/revocation-evidence/tree/cee4706ee8c09b180f0d479a953ffb9f81248166/nosai/expected) at `cee4706ee8c09b180f0d479a953ffb9f81248166`. The wider directory also has C variants and F. No F2.expected.json is present at that revision. Those cases are outside this comparison.
- [VATE runtime status example](https://github.com/Poke-nushi/Verifiable-Agent-Trust-Envelope/tree/0e40d3e7dcfe21c39d0cdc5c6a05701617c23df9/reference/runtime-key-recovery/fixtures/status-replay) and [provider sample](https://github.com/Poke-nushi/Verifiable-Agent-Trust-Envelope/tree/0e40d3e7dcfe21c39d0cdc5c6a05701617c23df9/reference/post-admission-revocation-sample) at `0e40d3e7dcfe21c39d0cdc5c6a05701617c23df9`. The included selection of source files is byte-identical to that revision. The pinned Python and Node readers use different application code and have shared OpenSSL lineage.
- [ReceiptOS Verify](https://github.com/pipavlo82/receiptos-verify/tree/6271cbc93fcc2f639f0e6d9b53e55ea6804b4ba1) at `6271cbc93fcc2f639f0e6d9b53e55ea6804b4ba1` is the proposed parent only. A/B/D and E3 are new synthetic fixtures here. The comparison code is a separate research reader. No released ReceiptOS adapter or VATE maintainer approval is claimed.
- [Source inventory](SOURCES.json) lists repository, commit, tree, Git blob and SHA-256 for copied files. Source bytes and license texts remain under source/vate and source/val. No external script or repository is needed to replay the files in this directory.

## What each case establishes

| Case | Observable evidence | Reader result | Separate assessment |
| --- | --- | --- | --- |
| A | Grant 0, acceptance 10, completion 20, revocation 30 | Valid before revocation | No work in flight at 30 |
| B | Issuer revokes at 30, point admits at 40 | Notice unestablished | Admission unclassified. Neither compliance nor violation follows |
| D | Acceptance 10, revocation 30, completion 40 | Valid before revocation | Same operation in flight at 30 |
| E1 | Original manifest, file 2 absent | invalid_input_or_history | Incomplete |
| E2-consecutive | Signed 1 and 3, shortened manifest | none_observed | Incomplete under the prescribed numbering rule |
| E2-sparse | Identical E2 files | none_observed | Unknown |
| E3-notice3-only | Signed 1, 2′ and 3, matching manifest | none_observed | Replacement undetectable against retained 3 |
| E3-manifest-retained | Identical E3 files | none_observed | Conflict at 2 against the retained digest |

The E cases have unknown interval revocation status. A gap cannot identify the missing state. A digest conflict cannot by itself establish which history is authoritative. A trusted checkpoint, predecessor link or other independent evidence would change the question.

### A, B and D

The fixture assumes the supplied trust file, a shared clock for the declared synthetic events, and one authorized issuer and enforcement point. A signed grant is a common precondition. A also includes it in the four-event interval. An Ed25519 clock signs the ordered list of record hashes. Each event binds the scope, operation and grant. Revocation is effective at the signed tick. Signatures cover ASCII bytes `NOSAI-TRACE-V1`, one zero byte, then sorted, compact JSON of the record. Strings and integers in this profile have simple ASCII encodings. Sequence numbers start at one. The clock signs a fixture schedule, with no external timestamp claim.

“Complete” here means all entries in this declared interval for this one path are present. In B an issuer record and a later point decision provide no evidence of receipt at that point. In A and D notice is not applicable to classifying the earlier admission. The test rejects an omitted event, a reordered schedule, an alternate signed completion and swapped role keys.

### VATE controls

The warehouse reader at 14:01:14Z and 14:01:15Z changes its deadline finding from unproven to established. Both evaluations leave receiver decisions unproven because the export is missing. This demonstrates only the notice-evidence boundary of B. The separate B timeline supplies the later admission.

The native D export was made with the pinned sample's `sample/run_demo.py run --out <new-directory>`, scenario `revoke-after-accept`. The included public selection, anchor and evidence replay with `sample/read_evidence.py`. Decision 7, revocation 9 and native completion 10 agree on the local order. The reader checks the attempt, operation, admission hash and input hash across decision and completion. The anchor and observations belong to this synthetic provider run.

### E1 to E3

VATE uses file names status-3, status-5 and status-8 for the signed sequence numbers 1, 2 and 3. The original and newly signed full controls both return key_revoked. E1 and E2 have identical available notice files and differ only in input.json. E2's two runs differ only in the numbering rule applied in the assessment.

E3 uses a fresh P-256 status authority and recomputed selection context. All three original test notices were signed afresh. The alternate 2′ is signed by that same test authority over the same fields with only state changed. The alternate manifest changes only the digest for position 2. The original signed 3 is byte-identical across those two histories. This construction makes no claim about control of an upstream signing key.

Both E3 input directories have the same canonical path-to-SHA-256 map hash `0abac53f0f8526d0a3b044343f8244fc6687b13155f20edc7417b4ae46fadaa6`. Compute that hash over compact sorted JSON of all relative POSIX paths and lowercase file hashes, with no terminal newline. Only the reviewer inputs change. For a separate trial, give the reader just its observed/inputs/<case> subtree and the selected reader code. Give the reviewer only its corresponding observed/reviewer/<case> file. The full kit exposes controls and expected answers and is unsuitable for a blind evaluation.

### Gate and limits

The comparison reads the expected files after deriving outputs. It checks the case name, reader fields, expected claims, coverage assessment, numbering rule, interval, single-path scope, presence of retained evidence and exclusion of the listed forbidden decision labels. It does not grade explanatory wording. For E1 the reader exits 1 with its explicit invalid-history result. An unsupported runtime, crash or unexpected exit fails the replay.

The additional signature check uses Python cryptography to verify ES256 signing inputs, selector and runtime bindings for the signed notices. It is a scoped check of these fixtures. No production trust decision, network delivery, global history completeness, independent real-world clock, APS compatibility or joint adoption is inferred.
