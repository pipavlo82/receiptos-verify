// Local synthetic fixture builder. No signing material leaves this process.
import { generateKeyPairSync, sign } from 'node:crypto';
import { mkdir, readFile, writeFile } from 'node:fs/promises';
import { resolve } from 'node:path';
import { fileURLToPath } from 'node:url';
import { canonicalize, digest, sha256 } from '../src/core/common.mjs';
import { parseStrict } from '../src/core/strict-json.mjs';
import { requestSurface } from '../src/core/claim-surface.mjs';
import { signingBytesV2 } from '../src/core/authenticity-v2.mjs';
import { buildCrystalEvidence } from '../src/adapters/crystal.mjs';
import { buildRvrEvidence } from '../src/adapters/rvr.mjs';
import { REQUIRED_V2 } from '../src/projection/project-v2.mjs';

export const profile = 'receiptos.verify.tsei.v1';
export async function syntheticPair(source, target, options = {}) {
  const { publicKey, privateKey } = generateKeyPairSync('ed25519');
  const authority = { id: 'synthetic-tsei-local', class: 'INDEPENDENT_RECOMPUTATION' };
  const artifact = canonicalize({ schema: 'receiptos.tsei.json-pair.v1', source, target });
  const hash = sha256(artifact);
  const input = parseStrict(source);
  const request = {
    schema: 'receiptos.verify.request.v2', verification_profile: profile, adapter: 'rvr',
    claim: { id: 'tsei-json-pair', kind: 'SHA256_EQUALS', parameters: { expected_digest: hash } },
    subject: { kind: 'tsei-json-pair', id: input.subject, version: '1', artifact_digest: hash },
    scope: { evidence_member: 'artifact' }, authority,
    policy: {
      id: input.policy, version: '1',
      trusted_keys: [{ id: authority.id, spki_base64: publicKey.export({ type: 'spki', format: 'der' }).toString('base64') }],
      accepted_authorities: [authority], minimum_grade: 'LOCAL_RECOMPUTATION', verification_time: 1,
      required_layers: [...REQUIRED_V2, 'DOMAIN_ADAPTERS', ...(options.prf ? ['GUARANTEE_PRESERVATION'] : [])],
      established_assumptions: [], dependency_results: [],
    },
    version: '1', time: { not_before: 0, not_after: 2 }, assumptions: [], dependencies: [],
    evidence_requirements: ['artifact', 'adapter-input', 'native-result', 'execution'],
    evidence: ['artifact', 'adapter-input', 'native-result'],
    requested_guarantees: options.prf ? options.prf.request.requested_guarantees : [],
    ...(options.prf ? { guarantee_requirement: options.prf.request.guarantee_requirement } : {}),
  };
  const adapter = await buildRvrEvidence(artifact.toString('base64'), hash);
  const crystal = await buildCrystalEvidence({
    session_id: 'tsei-synthetic-json-pair',
    task: { title: 'Compare two supplied JSON representations' },
    changes: { files_changed: ['pair.json'], diff_sha256: hash },
  });
  const entries = [
    ['artifact', artifact], ['adapter-input', canonicalize(adapter)],
    ['native-result', canonicalize(adapter.originalBundle.canonicalResult)],
  ];
  const payload = { crystal, adapter, guarantees: options.prf?.bundle.payload.guarantees ?? null, continuity: null };
  const statement = {
    schema: 'receiptos.verify.statement.v2', verification_profile: profile, adapter: 'rvr',
    surface: structuredClone(requestSurface(request)), asserted_result: 'PASS',
    evidence_manifest: entries.map(([id, b]) => ({ id, role: id, digest: sha256(b), size: b.length })),
    payload_digest: digest(payload), crypto: { provider: 'ed25519', key_id: authority.id },
  };
  const bundle = {
    schema: 'receiptos.verify.bundle.v2', canonicalization_profile: 'receiptos.verify.canonical-json.v1',
    statement, signature_base64: sign(null, signingBytesV2(statement), privateKey).toString('base64'),
    evidence: entries.map(([id, b]) => ({ id, bytes_base64: b.toString('base64') })), payload,
  };
  return { request, bundle };
}

export async function awardExample(id) {
  const prf = parseStrict(await readFile(new URL('../vectors/v0.2/G15.json', import.meta.url)));
  const { award, settlements } = prf.bundle.payload.guarantees.upstream;
  const source = { subject: award.target_ref, policy: 'synthetic-settlement-v1', content: { award, settlements } };
  const target = structuredClone({ content: { settlements, award }, policy: source.policy, subject: source.subject });
  if (id === 'T02') target.content.settlements[0].amount += 1;
  else if (id === 'T03') target.policy = 'synthetic-settlement-v2';
  else if (id !== 'T01') throw new Error('Unknown synthetic control');
  return syntheticPair(JSON.stringify(source), JSON.stringify(target, null, 2), { prf });
}

if (process.argv[1] && resolve(process.argv[1]) === fileURLToPath(import.meta.url)) {
  const args = process.argv.slice(2);
  const out = args.at(-2) === '--out' ? args.splice(-2)[1] : null;
  if (args.length !== 2 && !(args.length === 1 && /^T0[123]$/.test(args[0]))) {
    throw new Error('Usage: node tools/tsei-example.mjs (source.json target.json | T01 | T02 | T03) [--out new-directory]');
  }
  const packet = args.length === 1 ? await awardExample(args[0])
    : await syntheticPair(...await Promise.all(args.map(async f => new TextDecoder('utf-8', { fatal: true, ignoreBOM: true }).decode(await readFile(f)))));
  if (out === null) process.stdout.write(JSON.stringify(packet, null, 2) + '\n');
  else {
    await mkdir(out);
    for (const [kind, data] of Object.entries(packet)) {
      await writeFile(resolve(out, kind + '.json'), JSON.stringify(data, null, 2) + '\n', { flag: 'wx' });
    }
  }
}
