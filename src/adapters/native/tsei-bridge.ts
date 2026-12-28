import { defineTransformationProfileV0 } from '../../../vendor/tsei/src/receiptos/challenge/transformation-stability';
import {
  defineCoverageProfileV0, evaluateTransformationStabilityWithCoverageV0,
} from '../../../vendor/tsei/src/receiptos/challenge/transformation-stability-coverage';

type Observation = { content: string; policy: string; encoding: string; subject: string };
const read = (value: Observation) => ({ state: 'evaluated' as const, value });

// The parent parses each document strictly and materializes its canonical content.
// Subject is deliberately undeclared. The native coverage rule assigns it F.
const coverage = defineCoverageProfileV0({
  same_type: true, history_sensitive_policy: 'violation',
  declarations: [
    { selector: 'content', targetClass: 'N' },
    { selector: 'policy', targetClass: 'S' },
    { selector: 'encoding', targetClass: 'A' },
  ],
});
if (!coverage.ok) throw new Error('Invalid fixed TSEI coverage profile');
const { source, target }: { source: Observation; target: Observation } = JSON.parse(await Bun.stdin.text());
const profile = defineTransformationProfileV0<Observation, Observation, Observation>({
  transformation_family: 'supplied-json-pair',
  transformation_profile_id: 'receiptos.verify.tsei.v1',
  source_object_kind: 'json-record', target_object_kind: 'json-record',
  recompute_procedure_id: 'strict-json-observation-v1', comparison_rule_id: 'canonical-content-v1',
  history_sensitive_policy: 'violation',
  precondition: () => ({ ok: true }),
  transform: () => target, recompute_source: read, recompute_target: read,
  normative_projection: x => x.content, stability_projection: x => x.policy,
  allowed_variant_projection: x => x.encoding, forbidden_variant_projection: x => x.subject,
});
const { base, coverage: counts, classification, escalated_by_coverage } =
  await evaluateTransformationStabilityWithCoverageV0(coverage.profile, profile, source);

// Return only classifications and counts. Neither source nor target is echoed.
console.log(JSON.stringify({
  runtime: 'Bun ' + Bun.version, classification, escalated_by_coverage,
  contentMatch: base.normative_match, policyMatch: base.stability_match,
  subjectMatch: base.forbidden_variant_match, encodingChanged: base.allowed_variant_changed,
  coverage: counts && {
    universe_size: counts.universe_size, classified_n: counts.classified_n, classified_s: counts.classified_s,
    classified_a: counts.classified_a, derived_f: counts.derived_f,
  },
}));
