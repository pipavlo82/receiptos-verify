"""Pinned historical preservation with separate inventory metadata and byte-pinned product revisions."""
import hashlib
import json
import os
import pathlib
import subprocess
import sys

RESEARCH = pathlib.Path(__file__).resolve().parents[1]
HOST = RESEARCH.parents[1]
BASELINE_SHA256 = '35152e9ba590f8bb8493e75bea8a00ea2752af765a40ed91847f8580e965dce8'
BASELINE_COUNT = 2156
POLICY = 'receiptos.verify.historical-preservation.v4'
VERSIONED_METADATA = {
    'source-lock.json': ('provenance/source-inventory-v1/source-lock.json', '938820d6a5608fcb34eda832289c539802f51577f6f6e8eb72cd4b11559a9511'),
    'tools/check-sources.mjs': ('provenance/source-inventory-v1/check-sources.mjs', 'c6cb62c308762ba4d3722dc14de74c0898a700c7f65f174deeb68354b0b00fe6'),
}

# The baseline inventory pins original bytes. PR 3 pins two reviewed replacements.
REVIEWED_PRODUCT = {
    'README.md': ('provenance/product-gate-baseline/README.md.txt', '6199a9b93548bf53a7386c30bc4202ae4a73b179de0b7777f8dd34b8de3b4305'),
    'src/adapters/native/process.mjs': ('provenance/product-gate-baseline/src/adapters/native/process.mjs.txt', '9d1820a087478b9c83c2dbdad8f4e37ad6fbf7930b1501be580054d8ce82022d'),
}

# Product revision at 6271cbc93fcc2f639f0e6d9b53e55ea6804b4ba1 was copied byte for byte.
# Both earlier snapshots and this revision remain mandatory for the two PR 3 paths.
TSEI_REVISIONS = {
    'README.md': ('provenance/pre-tsei/README.md.txt', 'bb4ba2a6dd5172529fc34dab116616e8ecc833fc41fdab739b9fee2f8b792c03'),
    'THIRD_PARTY_NOTICES.md': ('provenance/pre-tsei/THIRD_PARTY_NOTICES.md.txt', 'b0400f78588e8021d4b962e13a849c21d1174d59b36482bad7250a86370c8435'),
    'src/adapters/native/pins.mjs': ('provenance/pre-tsei/src/adapters/native/pins.mjs.txt', '1fbc52012e740f36142852337b4a8f32db9e58c02adc3143fc8951ca2efe0e4b'),
    'src/adapters/native/process.mjs': ('provenance/pre-tsei/src/adapters/native/process.mjs.txt', '47eee737c4f521564d4bce9f8e01995a923e4b2a1e4266e374e98163971dc784'),
    'src/core/verify-v2.mjs': ('provenance/pre-tsei/src/core/verify-v2.mjs.txt', 'f40f8d71943ded2a092b5f4ccc06f264ec6cf2ce6e1ab4e79f7571296c253185'),
    'src/server.mjs': ('provenance/pre-tsei/src/server.mjs.txt', 'ad2853815070cc6b8ca17677433d241673c4dff73c3b7e21eefd2ca564151aa2'),
    'tests/ui-v2.test.mjs': ('provenance/pre-tsei/tests/ui-v2.test.mjs.txt', 'a89df5d6ef2caa5c6e81d091f26fce8f6db41227643e0e1cef4acc6dbf3219bc'),
    'web/app.mjs': ('provenance/pre-tsei/web/app.mjs.txt', 'cbd31c1e2b80c8af36b5430b8024f1852a171517b46ef7b4074f7243c15d0def'),
}


def digest(file):
    return hashlib.sha256(file.read_bytes()).hexdigest()


def unique_fields(pairs):
    result = {}
    for key, value in pairs:
        if key in result:
            raise ValueError('duplicate JSON field: ' + key)
        result[key] = value
    return result


def read_baseline(data):
    if hashlib.sha256(data).hexdigest() != BASELINE_SHA256:
        raise ValueError('HISTORICAL_BASELINE_INVENTORY_CHANGED')
    baseline = json.loads(data, object_pairs_hook=unique_fields)
    if not isinstance(baseline, dict) or len(baseline) != BASELINE_COUNT:
        raise ValueError('HISTORICAL_BASELINE_COUNT_CHANGED')
    return baseline


def regular_inside(host, path):
    """Resolve the host alias, then reject links/junctions within its boundary."""
    current = host.resolve()
    for part in pathlib.PurePosixPath(path).parts:
        current = current / part
        if current.is_symlink() or current.is_junction():
            return False
    return current.is_file() and current.resolve().is_relative_to(host.resolve())


def verify_history(host, baseline, counts=None):
    """Check each baseline entry against its in-place file or its retained original."""
    failures = []
    unchanged = 0
    for path, expected in baseline.items():
        if path in VERSIONED_METADATA:
            snapshot, frozen = VERSIONED_METADATA[path]
            if expected != frozen:
                failures.append('HISTORICAL_METADATA_BASELINE_CHANGED:' + path)
            file = host / snapshot
            if not regular_inside(host, snapshot) or digest(file) != frozen:
                failures.append('HISTORICAL_METADATA_SNAPSHOT_CHANGED:' + path)
            current = host / path
            if not regular_inside(host, path):
                failures.append('CURRENT_METADATA_NOT_REGULAR:' + path)
        elif path in TSEI_REVISIONS:
            prior, current = TSEI_REVISIONS[path]
            if path in REVIEWED_PRODUCT:
                snapshot, replacement = REVIEWED_PRODUCT[path]
                if not regular_inside(host, snapshot) or digest(host / snapshot) != expected:
                    failures.append('PRODUCT_ORIGINAL_CHANGED:' + path)
                if not regular_inside(host, prior) or digest(host / prior) != replacement:
                    failures.append('PRODUCT_REVISION_CHANGED:' + path)
            elif not regular_inside(host, prior) or digest(host / prior) != expected:
                failures.append('TSEI_BASELINE_CHANGED:' + path)
            if not regular_inside(host, path) or digest(host / path) != current:
                failures.append('TSEI_REVISION_CHANGED:' + path)
        else:
            file = host / path
            if not regular_inside(host, path) or digest(file) != expected:
                failures.append('HISTORICAL_FILE_CHANGED:' + path)
            else:
                unchanged += 1
    for path in VERSIONED_METADATA:
        if path not in baseline:
            failures.append('HISTORICAL_METADATA_BASELINE_MISSING:' + path)
    if counts is not None:
        counts['historical_files_unchanged'] = unchanged
    return failures


def main():
    support = pathlib.Path(os.environ.get('AGENT_ACTION_SUPPORT', 'D:/PAVLO HQ/Workspaces/agent-action-verify-v0'))
    failures = []
    counts = {'historical_files_unchanged': 0}
    try:
        baseline = read_baseline((RESEARCH / 'evidence/baseline-file-inventory.json').read_bytes())
        failures.extend(verify_history(HOST, baseline, counts))
    except (OSError, ValueError, TypeError) as error:
        baseline = {}
        failures.append(str(error))
    pins = json.loads((RESEARCH / 'source-pins.json').read_text('utf-8'))
    for row in pins['repositories']:
        if not row['runtime_dependency']:
            continue
        checkout = support / 'sources' / row['repository'].replace('/', '--')
        process = subprocess.run(['git', 'rev-parse', 'HEAD'], cwd=checkout, stdout=subprocess.PIPE, stderr=subprocess.PIPE)
        if process.returncode or process.stdout.decode().strip() != row['sha']:
            failures.append('EXTERNAL_SOURCE_PIN:' + row['repository'])
        for path, expected in row['runtime_files'].items():
            file = checkout / path
            if file.is_symlink() or not file.is_file() or digest(file) != expected:
                failures.append('EXTERNAL_SOURCE_BYTES:' + row['repository'] + '/' + path)
    print(json.dumps({
        'policy': POLICY, 'historical_files': len(baseline),
        'historical_files_unchanged': counts['historical_files_unchanged'],
        'historical_files_expected_unchanged': len(baseline) - len(VERSIONED_METADATA) - len(TSEI_REVISIONS) if baseline else 0,
        'versioned_metadata_paths': list(VERSIONED_METADATA),
        'original_metadata_snapshots': [row[0] for row in VERSIONED_METADATA.values()],
        'reviewed_product_paths': list(REVIEWED_PRODUCT),
        'original_product_snapshots': [row[0] for row in REVIEWED_PRODUCT.values()],
        'tsei_product_paths': list(TSEI_REVISIONS),
        'pre_tsei_snapshots': [row[0] for row in TSEI_REVISIONS.values()],
        'runtime_repositories': sum(row['runtime_dependency'] for row in pins['repositories']),
        'failures': failures,
        'boundary': 'Current inventory validity is a separate check:sources gate; no historical report or receipt exception.',
    }))
    return bool(failures)


if __name__ == '__main__':
    sys.exit(main())
