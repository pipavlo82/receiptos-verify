import { canonicalize, equal, keys, result, sha256 } from '../core/common.mjs';
import { parseStrict } from '../core/strict-json.mjs';
import { parsedExecution, runNative } from './native/process.mjs';

export const TSEI_PROFILE = 'receiptos.verify.tsei.v1';
export const descriptor = Object.freeze({
  profileId: TSEI_PROFILE, adapterId: 'tsei', integrationMode: 'PINNED_SOURCE',
  sourceRepository: 'https://github.com/pipavlo82/crystal-receipt',
  sourceCommit: '45b46bf7df3a60b32583291f577a36bf19d22f00',
  sourceManifest: 'provenance/tsei-sources.json', license: 'Apache-2.0',
  function: 'evaluateTransformationStabilityWithCoverageV0',
});
const limitations = [
  'Compares two supplied JSON records. It cannot establish who produced the export or whether a transformation ran.',
  'Only JSON encoding may vary. Subject, policy and the full canonical content must agree.',
  'Any requested award guarantee applies to the source. Export fidelity is checked separately.',
];
const layer = (status, reasons, value = null) => result(status, reasons, value, { provenance: descriptor, limitations });

function observation(text) {
  if (typeof text !== 'string') throw new Error('Expected JSON text');
  const doc = parseStrict(text);
  keys(doc, ['subject', 'policy', 'content']);
  if ([doc.subject, doc.policy].some(v => typeof v !== 'string' || !v.trim())
      || !doc.content || typeof doc.content !== 'object' || Array.isArray(doc.content)) throw new Error('Invalid JSON record');
  return {
    subject: doc.subject, policy: doc.policy,
    content: canonicalize(doc.content).toString('utf8'), encoding: sha256(Buffer.from(text, 'utf8')),
  };
}

function parsePair(bytes) {
  const pair = parseStrict(bytes);
  keys(pair, ['schema', 'source', 'target']);
  if (pair.schema !== 'receiptos.tsei.json-pair.v1' || !canonicalize(pair).equals(bytes)) throw new Error('Expected a canonical pair');
  return { source: observation(pair.source), target: observation(pair.target) };
}

const coverage = { universe_size: 4, classified_n: 1, classified_s: 1, classified_a: 1, derived_f: 1 };
function validNative(comparison, { source, target }) {
  // Require complete coverage and agreement with the independent equality checks.
  return comparison && equal(comparison.coverage ?? null, coverage)
    && comparison.escalated_by_coverage === false
    && comparison.contentMatch === (source.content === target.content)
    && comparison.policyMatch === (source.policy === target.policy)
    && comparison.subjectMatch === (source.subject === target.subject)
    && comparison.encodingChanged === (source.encoding !== target.encoding)
    && comparison.classification === (comparison.contentMatch && comparison.policyMatch && comparison.subjectMatch ? 'stable' : 'violation');
}

// A small diagnostic sample, independent of the native verdict. Never echo values.
function changedPaths({ source, target }, native) {
  const paths = [];
  let moreChanges = false;
  function add(path) {
    if (paths.length === 3 || path.length > 240) moreChanges = true;
    else paths.push(path);
  }
  function walk(a, b, path) {
    if (a === b || moreChanges) return;
    if (!a || !b || typeof a !== 'object' || typeof b !== 'object' || Array.isArray(a) !== Array.isArray(b)) {
      add(path);
      return;
    }
    const fields = Array.isArray(a) ? Array.from({ length: Math.max(a.length, b.length) }, (_, i) => String(i))
      : [...new Set([...Object.keys(a), ...Object.keys(b)])].sort();
    for (const field of fields) {
      if (moreChanges) break;
      const step = path + '/' + field.replaceAll('~', '~0').replaceAll('/', '~1');
      if (!Object.hasOwn(a, field) || !Object.hasOwn(b, field)) add(step);
      else walk(a[field], b[field], step);
    }
  }
  if (!native.subjectMatch) add('/subject');
  if (!native.policyMatch) add('/policy');
  if (!native.contentMatch) walk(JSON.parse(source.content), JSON.parse(target.content), '/content');
  return { changedPaths: paths, moreChanges };
}

export function tseiExplanation(layer) {
  const comparison = layer.nativeResult;
  if (layer.status === 'PRESERVED') return comparison.encodingChanged
    ? 'TSEI found a different JSON encoding. The export preserved the content, subject and policy.'
    : 'TSEI found identical records. The content, subject and policy were preserved.';
  if (layer.status === 'VIOLATED') {
    const fields = ['subject', 'policy', 'content'].filter(key => !comparison[key + 'Match']);
    return 'TSEI found changed ' + fields.join(' and ') + ' in the export.';
  }
  return 'TSEI could not establish that the export preserved the source record.';
}

export async function evaluateTsei(request, bundle, inspected, replay) {
  const artifact = inspected.entries.find(entry => entry.role === 'artifact');
  if (!artifact) return layer('INSUFFICIENT_EVIDENCE', ['TSEI_ARTIFACT_MISSING']);
  if (request.subject.kind !== 'tsei-json-pair' || request.subject.version !== '1' || request.policy.version !== '1'
      || bundle.statement.adapter !== 'rvr') return layer('UNSUPPORTED_PROFILE', ['TSEI_SURFACE_UNSUPPORTED']);
  const hash = artifact.digest;
  const surface = bundle.statement.surface;
  if (hash !== request.subject.artifact_digest || hash !== surface.subject.artifact_digest
      || hash !== request.claim.parameters.expected_digest || hash !== surface.claim.parameters.expected_digest
      || hash !== bundle.payload.crystal?.changes?.diff_sha256) return layer('CONTRADICTED', ['TSEI_ARTIFACT_BINDING_MISMATCH']);
  if (!replay.observedArtifactDigest) return layer('CANNOT_RECOMPUTE', ['TSEI_REPLAY_UNAVAILABLE']);
  if (hash !== replay.observedArtifactDigest) return layer('CONTRADICTED', ['TSEI_REPLAY_BINDING_MISMATCH']);
  let pair;
  try { pair = parsePair(artifact.bytes); }
  catch { return layer('REJECTED_MALFORMED', ['TSEI_INVALID_PAIR']); }
  const { source, target } = pair;
  if (source.subject !== request.subject.id || source.policy !== request.policy.id
      || source.subject !== surface.subject.id || source.policy !== surface.policy.id) {
    return layer('CONTRADICTED', ['TSEI_SOURCE_CONTEXT_MISMATCH']);
  }

  // A signed guarantee cannot be silently dropped or borrowed from a different source.
  const guarantee = bundle.payload.guarantees;
  if (guarantee && !request.requested_guarantees.length) return layer('INSUFFICIENT_EVIDENCE', ['TSEI_GUARANTEE_REQUEST_MISSING']);
  if (guarantee?.profile === 'award-actual-settlement-v0') {
    const { award, settlements } = guarantee.upstream ?? {};
    if (!award || !Array.isArray(settlements)) return layer('REJECTED_MALFORMED', ['TSEI_INVALID_RELATION']);
    if (award.target_ref !== source.subject || source.content !== canonicalize({ award, settlements }).toString('utf8')) {
      return layer('CONTRADICTED', ['TSEI_PRF_SOURCE_MISMATCH']);
    }
  }

  const execution = await runNative('tsei', pair);
  const native = parsedExecution(execution);
  if (!validNative(native, pair)) return layer('CANNOT_RECOMPUTE', ['TSEI_NATIVE_UNAVAILABLE_OR_INCOMPLETE']);
  const reasons = [];
  if (!native.contentMatch) reasons.push('TSEI_CONTENT_CHANGED');
  if (!native.policyMatch) reasons.push('TSEI_POLICY_CHANGED');
  if (!native.subjectMatch) reasons.push('TSEI_SUBJECT_CHANGED');
  const value = {
    ...native, ...changedPaths(pair, native), pairDigest: hash, sourceDigest: source.encoding, targetDigest: target.encoding,
    sourceContentDigest: sha256(source.content), targetContentDigest: sha256(target.content),
  };
  return reasons.length ? layer('VIOLATED', reasons, value) : layer('PRESERVED', ['TSEI_STABLE'], value);
}
