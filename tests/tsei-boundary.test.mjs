import test from 'node:test';
import assert from 'node:assert/strict';
import { readFile } from 'node:fs/promises';
import { createHash } from 'node:crypto';
import { verify } from '../src/core/verify.mjs';
import { validateV2Schema } from '../src/core/admission-v2.mjs';
import { validateSourceManifest } from '../src/adapters/native/pins.mjs';
import { evaluateTsei } from '../src/adapters/tsei.mjs';
import { syntheticPair } from '../tools/tsei-example.mjs';

const read = name => readFile(new URL('../' + name, import.meta.url));
const saved = JSON.parse(await read('examples/tsei/T01.json'));
const pair = JSON.parse(Buffer.from(saved.bundle.evidence.find(entry => entry.id === 'artifact').bytes_base64, 'base64'));
async function run(packet) {
  const report = await verify(packet.request, packet.bundle);
  assert.equal(validateV2Schema('report', report), true);
  return report;
}

test('TSEI uses the unmodified, fully pinned public inventory', async () => {
  const [m] = JSON.parse(await read('provenance/tsei-sources.json')).sources;
  assert.equal(m.files.length, 5);
  validateSourceManifest('tsei', m);
  for (const file of m.files) {
    const bytes = await read(file.vendoredPath);
    assert.equal(bytes.length, file.size);
    assert.equal(createHash('sha256').update(bytes).digest('hex'), file.sha256);
    assert.equal(createHash('sha1').update('blob ' + bytes.length + '\0').update(bytes).digest('hex'), file.gitBlobSha1);
  }
  m.files.pop();
  assert.throws(() => validateSourceManifest('tsei', m), /inventory/);
});

test('protected JSON has exact types, ordered arrays, and a closed envelope', async () => {
  for (const [target, expected] of [
    [pair.source, 'VERIFIED'],
    [pair.source.replace('"price":50', '"price":"50"'), 'CONTRADICTED'],
    [pair.source.replace('"content":', '"extra":false,"content":'), 'REJECTED_MALFORMED'],
    [pair.source.replace('"price":50', '"price":0.50'), 'REJECTED_MALFORMED'],
  ]) {
    const report = await run(await syntheticPair(pair.source, target));
    assert.equal(report.overall, expected, report.explanation);
    if (expected === 'VERIFIED') assert.equal(report.layers.DOMAIN_ADAPTERS.nativeResult.encodingChanged, false);
  }
  const record = order => JSON.stringify({ subject: 'case', policy: 'v1', content: { order } });
  assert.equal((await run(await syntheticPair(record([1,2]), record([2,1])))).overall, 'CONTRADICTED');
});

test('PRF source binding rejects an unrelated, otherwise preserved relation', async () => {
  const source = pair.source.replace('"price":50', '"price":51');
  const report = await run(await syntheticPair(source, source, { prf: saved }));
  assert.equal(report.overall, 'CONTRADICTED');
  assert.equal(report.layers.GUARANTEE_PRESERVATION.status, 'PRESERVED');
  assert.ok(report.reason_codes.includes('TSEI_PRF_SOURCE_MISMATCH'));
});

test('a stable transformation cannot mask a PRF contradiction or a missing guarantee request', async () => {
  const packet = structuredClone(saved);
  packet.request.guarantee_requirement.required_relation_input_digest = '1'.repeat(64);
  let report = await run(packet);
  assert.equal(report.overall, 'CONTRADICTED');
  assert.equal(report.layers.DOMAIN_ADAPTERS.status, 'PRESERVED');
  assert.equal(report.layers.GUARANTEE_PRESERVATION.status, 'VIOLATED');
  packet.request.requested_guarantees = [];
  delete packet.request.guarantee_requirement;
  packet.request.policy.required_layers = [];
  report = await run(packet);
  assert.equal(report.overall, 'INSUFFICIENT_EVIDENCE');
  assert.ok(report.reason_codes.includes('TSEI_GUARANTEE_REQUEST_MISSING'));
});

test('preserve separate signature, attachment, scope and replay failures', async () => {
  for (const [edit, expected] of [
    [p => { p.bundle.signature_base64 = Buffer.alloc(64).toString('base64'); }, 'CONTRADICTED'],
    [p => { p.bundle.evidence.find(x => x.id === 'artifact').bytes_base64 = 'e30='; }, 'REJECTED_MALFORMED'],
    [p => { p.request.scope.evidence_member = 'other'; }, 'CONTRADICTED'],
    [p => { p.request.subject.id = 'other'; }, 'CONTRADICTED'],
    [p => { p.bundle.evidence = p.bundle.evidence.filter(x => x.id !== 'artifact'); }, 'CANNOT_RECOMPUTE'],
    [p => { p.request.policy.trusted_keys = []; }, 'INSUFFICIENT_EVIDENCE'],
  ]) {
    const packet = structuredClone(saved);
    edit(packet);
    const report = await run(packet);
    assert.equal(report.overall, expected, report.explanation);
  }
});

test('binding demands one identical digest in Crystal, caller, signature, RVR and the artifact', async () => {
  const packet = structuredClone(saved);
  const hash = saved.request.subject.artifact_digest;
  const inspected = { entries: [{ role: 'artifact', digest: hash }] };
  const check = observedArtifactDigest => evaluateTsei(packet.request, packet.bundle, inspected, { observedArtifactDigest });
  assert.equal((await check(null)).status, 'CANNOT_RECOMPUTE');
  assert.deepEqual((await check('0'.repeat(64))).reasonCodes, ['TSEI_REPLAY_BINDING_MISMATCH']);
  packet.bundle.payload.crystal.changes.diff_sha256 = '1'.repeat(64);
  assert.deepEqual((await check(hash)).reasonCodes, ['TSEI_ARTIFACT_BINDING_MISMATCH']);
});

test('a generic signed packet cannot be upgraded to a TSEI comparison through request metadata alone', async () => {
  const packet = JSON.parse(await read('vectors/v0.2/G15.json'));
  packet.request.verification_profile = saved.request.verification_profile;
  const report = await run(packet);
  assert.equal(report.overall, 'UNSUPPORTED_PROFILE');
  assert.notEqual(report.layers.DOMAIN_ADAPTERS.status, 'PRESERVED');
});
