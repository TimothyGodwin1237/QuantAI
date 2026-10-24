const fs = require('node:fs');
const path = require('node:path');
const engineRoot = path.resolve(__dirname, '../../../quantEngine');
const FEATURE_PIPELINE_VERSION = 'session_aware_setups_v9';
function listModels() {
  const base = path.join(engineRoot, 'artifacts/entry_ai');
  if (!fs.existsSync(base)) return [];
  return fs.readdirSync(base, { withFileTypes: true }).filter(d => d.isDirectory()).flatMap(d => {
    try {
      const model = readModel(path.join(base, d.name));
      return [{ id: d.name, run_id: model.run_id, architecture: model.architecture,
        deployment_eligible: model.deployment_eligible, status: model.status,
        feature_pipeline_version: model.feature_pipeline_version,
        policy_profile: model.policy_profile, policy: model.policy,
        target_signals_per_session: model.target_signals_per_session,
        validation_signals_per_session: model.validation_signals_per_session,
        test_signals_per_session: model.test_signals_per_session,
        validation_resolved_precision: model.validation_resolved_precision,
        test_resolved_precision: model.test_resolved_precision,
        validation_signal_count: model.validation_signal_count, test_signal_count: model.test_signal_count,
        validation_resolved_signal_count: model.validation_resolved_signal_count,
        test_resolved_signal_count: model.test_resolved_signal_count,
        validation_strict_precision: model.validation_strict_precision, test_strict_precision: model.test_strict_precision,
        modified: fs.statSync(path.join(model.directory, 'manifest.json')).mtime.toISOString() }];
    } catch { return []; }
  }).sort((a, b) => b.modified.localeCompare(a.modified));
}
function resolveModel(modelId, { requireApproved = false } = {}) {
  const base = path.join(engineRoot, 'artifacts/entry_ai');
  const ensureApproved = model => {
    if (requireApproved && !model.deployment_eligible) throw new Error('Live inference requires a verified, approved session-aware model that passes its precision and sample-support acceptance checks');
    return model;
  };
  if (modelId !== undefined) {
    if (typeof modelId !== 'string' || !listModels().some(m => m.id === modelId)) throw new Error('Selected model is unavailable or incomplete');
    return ensureApproved(readModel(path.join(base, modelId)));
  }
  if (process.env.ENTRY_AI_RUN_DIR) return ensureApproved(readModel(path.resolve(process.env.ENTRY_AI_RUN_DIR)));
  const candidates = listModels().filter(model => !requireApproved || model.deployment_eligible);
  if (!candidates.length) throw new Error(requireApproved
    ? 'No approved session-aware model is available for live inference'
    : 'No compatible session-aware Entry AI model is available; retrain with session_aware_setups_v9 features');
  return ensureApproved(readModel(path.join(base, candidates[0].id)));
}
function readModel(directory) {
  const manifest = JSON.parse(fs.readFileSync(path.join(directory, 'manifest.json'), 'utf8'));
  if (manifest.feature_pipeline_version !== FEATURE_PIPELINE_VERSION) throw new Error('Model uses incompatible calendar features; retraining is required');
  if (manifest.verification_passed !== true) throw new Error('Model verification is incomplete or failed');
  if (!manifest.selected_policy) throw new Error('Model manifest has no selected confidence policy');
  for (const file of ['stage1_move.json', 'stage2_direction.json', 'metadata.json']) {
    if (!fs.existsSync(path.join(directory, 'model', file))) throw new Error(`Missing model file: ${file}`);
  }
  const metadata = JSON.parse(fs.readFileSync(path.join(directory, 'model', 'metadata.json'), 'utf8'));
  if (metadata.feature_pipeline_version !== FEATURE_PIPELINE_VERSION) throw new Error('Model metadata uses incompatible calendar features');
  const validation = manifest.validation_metrics || {}, test = manifest.final_test_metrics || {};
  const policyProfile = manifest.policy_profile || 'sniper';
  const passesPrecisionFirst = (metrics, stage1) => metrics.strict_directional_precision >= .8
    && metrics.resolved_directional_precision >= .8 && stage1?.balanced_accuracy > .5
    && ['CALL', 'PUT'].every(side => metrics.per_class?.[side]?.precision >= .8 && metrics.signal_counts?.[side] >= 30);
  const deploymentEligible = manifest.deployment_eligible === true && manifest.verification_passed === true
    && validation.resolved_directional_precision >= .8 && test.resolved_directional_precision >= .8
    && (policyProfile !== 'precision_first'
      || (passesPrecisionFirst(validation, manifest.stage1_validation) && passesPrecisionFirst(test, manifest.stage1_test)));
  return { directory, run_id: manifest.run_id, architecture: manifest.architecture,
    feature_pipeline_version: FEATURE_PIPELINE_VERSION, status: manifest.status,
    policy_profile: policyProfile,
    target_signals_per_session: policyProfile === 'precision_first' ? null : manifest.policy_search?.target_signals_per_session ?? null,
    validation_signals_per_session: validation.trading_session_count ? validation.signal_count / validation.trading_session_count : null,
    test_signals_per_session: test.trading_session_count ? test.signal_count / test.trading_session_count : null,
    deployment_eligible: deploymentEligible,
    validation_resolved_precision: validation.resolved_directional_precision ?? null,
    test_resolved_precision: test.resolved_directional_precision ?? null,
    validation_signal_count: validation.signal_count ?? 0, test_signal_count: test.signal_count ?? 0,
    validation_resolved_signal_count: validation.resolved_signal_count ?? 0,
    test_resolved_signal_count: test.resolved_signal_count ?? 0,
    validation_strict_precision: validation.strict_directional_precision ?? null,
    test_strict_precision: test.strict_directional_precision ?? null,
    policy: manifest.selected_policy, symbol: manifest.symbol, source: 'computed_inference',
    modelRunId: manifest.run_id };
}
module.exports = { resolveModel, listModels, engineRoot, readModel, FEATURE_PIPELINE_VERSION };
