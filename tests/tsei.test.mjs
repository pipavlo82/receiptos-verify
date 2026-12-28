import test from 'node:test';
import assert from 'node:assert/strict';
import { verify } from '../src/core/verify.mjs';
import { awardExample, profile, syntheticPair } from '../tools/tsei-example.mjs';

const check = pair => verify(pair.request, pair.bundle);
const sample = { subject: 'example:job-17', policy: 'example-v1', content: { amount: 10, order: ['a', 'b'] } };
const source = JSON.stringify(sample);
for (const [id, status, reason] of [
  ['T01', 'VERIFIED', 'TSEI_STABLE'],
  ['T02', 'CONTRADICTED', 'TSEI_CONTENT_CHANGED'],
  ['T03', 'CONTRADICTED', 'TSEI_POLICY_CHANGED'],
]) {
  test(id + ' exercises the joint pipeline on one signed artifact', async () => {
    const pair = await awardExample(id);
    const report = await check(pair);
    assert.equal(report.overall, status, report.reason_codes.join(' '));
    const layers = report.layers, tsei = layers.DOMAIN_ADAPTERS;
    assert.equal(layers.INTEGRITY.status, 'VERIFIED');
    assert.equal(layers.AUTHENTICITY.status, 'VERIFIED');
    assert.equal(layers.RECOMPUTATION.status, 'REPRODUCED');
    assert.equal(layers.SEMANTIC_COMPATIBILITY.status, 'COMPATIBLE');
    assert.equal(layers.GUARANTEE_PRESERVATION.status, 'PRESERVED');
    assert.equal(tsei.status, id === 'T01' ? 'PRESERVED' : 'VIOLATED');
    assert.ok(tsei.reasonCodes.includes(reason));
    assert.equal(tsei.nativeResult.coverage.universe_size, 4);
    assert.equal(tsei.nativeResult.encodingChanged, true);
    assert.deepEqual(tsei.nativeResult.changedPaths, id === 'T01' ? [] : id === 'T02' ? ['/content/settlements/0/amount'] : ['/policy']);
    assert.match(report.explanation, /TSEI/);
    assert.match(report.explanation, id === 'T01' ? /preserved/i : /changed/i);
    assert.equal(tsei.nativeResult.classification, id === 'T01' ? 'stable' : 'violation');
    assert.equal(tsei.provenance.profileId, profile);
    assert.equal(tsei.provenance.sourceCommit, '45b46bf7df3a60b32583291f577a36bf19d22f00');
  });
}

test('TSEI is mandatory for its profile even when the caller omits the domain layer', async () => {
  const pair = await syntheticPair(source, JSON.stringify({ ...sample, subject: 'another' }));
  pair.request.policy.required_layers = [];
  const report = await check(pair);
  assert.ok(report.required_layers.includes('DOMAIN_ADAPTERS'));
  assert.equal(report.overall, 'CONTRADICTED');
  assert.ok(report.reason_codes.includes('TSEI_SUBJECT_CHANGED'));
});

test('a generic JSON comparison uses all requested layers without fabricating a PRF claim', async () => {
  const pair = await syntheticPair(source, JSON.stringify(sample, null, 2));
  const report = await check(pair);
  assert.equal(report.overall, 'VERIFIED', report.reason_codes.join(' '));
  assert.equal(report.layers.GUARANTEE_PRESERVATION.status, 'NOT_REQUESTED');
  pair.request.verification_profile = 'receiptos.verify.generic.v2';
  assert.equal((await check(pair)).overall, 'UNSUPPORTED_PROFILE');
});

test('ambiguous target JSON must fail even inside a correctly signed artifact', async () => {
  const pair = await syntheticPair(source, source.replace('"amount":10', '"amount":5,"amount":10'));
  const report = await check(pair);
  assert.equal(report.overall, 'REJECTED_MALFORMED');
  assert.ok(report.reason_codes.includes('TSEI_INVALID_PAIR'));
});

test('changed paths use bounded JSON Pointers without returning document values', async () => {
  const unique = 'DO-NOT-ECHO-THIS-TEXT';
  const target = { ...sample, content: { 'a/b~c': unique, b: 1, c: 2, d: 3 } };
  const report = await check(await syntheticPair(source, JSON.stringify(target)));
  const native = report.layers.DOMAIN_ADAPTERS.nativeResult;
  assert.equal(report.overall, 'CONTRADICTED');
  assert.ok(native.changedPaths.includes('/content/a~1b~0c'));
  assert.ok(native.changedPaths.length <= 3);
  assert.equal(native.moreChanges, true);
  assert.ok(!JSON.stringify(native).includes(unique));
});
