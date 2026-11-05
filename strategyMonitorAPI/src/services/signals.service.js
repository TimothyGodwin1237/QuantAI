const fs = require('node:fs');
const path = require('node:path');
const engineRoot = path.resolve(__dirname, '../../../quantEngine');
const FEATURE_PIPELINE_VERSION = 'session_aware_setups_v9';
function verifyDevelopmentSources(inputs) {
  const sources = inputs.source_hashes;
  if (!sources || typeof sources !== 'object' || Array.isArray(sources) || !Object.keys(sources).length)
    throw new Error('Development model has no frozen source hashes');
  const inside = (root, target) => {
    const relative = path.relative(root, target);
    return relative !== '' && relative !== '..' && !relative.startsWith(`..${path.sep}`) && !path.isAbsolute(relative);
  };
  const sourceRoot = path.join(engineRoot, 'entry_ai');
  const realSourceRoot = fs.realpathSync(sourceRoot);
  if (!inside(fs.realpathSync(engineRoot), realSourceRoot)) throw new Error('Model source directory escaped quantEngine');
  for (const [file, expected] of Object.entries(sources)) {
    const parts = file.split(/[\\/]/);
    if (path.win32.isAbsolute(file) || path.posix.isAbsolute(file) || parts[0] !== 'entry_ai'
        || parts.some(part => !part || part === '.' || part === '..') || /[\x00:]/.test(file)
        || typeof expected !== 'string' || !/^[a-f0-9]{64}$/.test(expected))
      throw new Error(`Invalid frozen model source: ${file}`);
    const source = path.resolve(engineRoot, ...parts);
    if (!inside(sourceRoot, source) || !inside(realSourceRoot, fs.realpathSync(source)))
      throw new Error(`Frozen model source escaped entry_ai: ${file}`);
    const actual = require('node:crypto').createHash('sha256').update(fs.readFileSync(source)).digest('hex');
    if (actual !== expected) throw new Error(`Frozen model source changed: ${file}`);
  }
}
function readDevelopmentModel(directory) {
  const read = name => JSON.parse(fs.readFileSync(path.join(directory, name), 'utf8'));
  const hash = name => require('node:crypto').createHash('sha256').update(fs.readFileSync(path.join(directory, name))).digest('hex');
  const manifest = read('manifest.json'), verification = read('verification.json');
  if (manifest.architecture !== 'raw_event_v2' || manifest.storage_version !== 'compact_model_inputs_v1' || verification.verification_passed !== true
      || !Object.values(verification.checks).every(v => v === true)
      || manifest.verification_sha256 !== hash('verification.json')
      || manifest.freeze_sha256 !== hash('freeze.json') || manifest.metadata_sha256 !== hash('metadata.json'))
    throw new Error('Development model integrity failed');
  const frozen = read('freeze.json');
  if (!Object.hasOwn(frozen.hashes, 'inputs.json')) throw new Error('Model inputs are not frozen');
  for (const [file, expected] of Object.entries(frozen.hashes)) {
    if (path.basename(file) !== file || hash(file) !== expected) throw new Error(`Frozen model artifact changed: ${file}`);
  }
  verifyDevelopmentSources(read('inputs.json'));
  const selection = read('results.json').selection;
  let evaluation = null;
  if (fs.existsSync(path.join(directory, 'evaluation_2026/verification.json'))) {
    const receipt = read('evaluation_2026/verification.json');
    const resultsPath = path.join(directory, 'evaluation_2026/results.json');
    const relative = path.relative(engineRoot, resultsPath);
    const expected = receipt.artifact_sha256[relative];
    if (receipt.verification_passed !== true || !Object.values(receipt.checks).every(v => v === true)
        || expected !== hash('evaluation_2026/results.json')) throw new Error('Evaluation integrity failed');
    evaluation = read('evaluation_2026/results.json').final_test_metrics;
  }
  const output = { id: manifest.run_id, directory, run_id: manifest.run_id, modelRunId: manifest.run_id,
    display_name: `Raw-event | 2020â€“2025 development | ${manifest.run_id}`, architecture: 'raw_event_v2',
    offline_only: true, evaluation_year: 2026, supported_replay: manifest.supported_replay,
    deployment_eligible: false, status: manifest.status, policy_profile: 'raw_event_diagnostic',
    policy: manifest.selected_policy, symbol: 'NIFTY', source: 'computed_raw_event_inference',
    modified: fs.statSync(path.join(directory, 'manifest.json')).mtime.toISOString() };
  for (const [phase, metrics] of [['validation', selection], ['test', evaluation]]) {
    output[`${phase}_signal_count`] = metrics?.frequency.actionable_event_count ?? null;
    output[`${phase}_signals_per_session`] = metrics?.frequency.mean_events_per_session ?? null;
    output[`${phase}_resolved_signal_count`] = metrics?.actionable.resolved_signal_count ?? null;
    output[`${phase}_strict_precision`] = metrics?.actionable.strict_directional_precision ?? null;
    output[`${phase}_resolved_precision`] = metrics?.actionable.resolved_directional_precision ?? null;
  }
  return output;
}
function listModels() {
  const base = path.join(engineRoot, 'artifacts/entry_ai');
  const production = !fs.existsSync(base) ? [] : fs.readdirSync(base, { withFileTypes: true }).filter(d => d.isDirectory()).flatMap(d => {
    try {
      const directory = path.join(base, d.name);
      const root = JSON.parse(fs.readFileSync(path.join(directory, 'manifest.json'), 'utf8'));
      if (root.architecture === 'raw_event_v2') return [readDevelopmentModel(directory)];
      if (root.architecture === 'raw_event_v1') return [];
      const model = readModel(directory);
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
  });
  return production.sort((a, b) => b.modified.localeCompare(a.modified));
}
function resolveModel(modelId, { requireApproved = false } = {}) {
  const base = path.join(engineRoot, 'artifacts/entry_ai');
  const ensureApproved = model => {
    if (requireApproved && !model.deployment_eligible) throw new Error('Live inference requires a verified, approved session-aware model that passes its precision and sample-support acceptance checks');
    return model;
  };
  if (modelId !== undefined) {
    if (typeof modelId !== 'string') throw new Error('Selected model is unavailable or incomplete');
    const selected = listModels().find(m => m.id === modelId);
    if (!selected) throw new Error('Selected model is unavailable or incomplete');
    return ensureApproved(readModel(path.join(base, selected.id)));
  }
  if (process.env.ENTRY_AI_RUN_DIR) return ensureApproved(readModel(path.resolve(process.env.ENTRY_AI_RUN_DIR)));
  const candidates = listModels().filter(model => !requireApproved || model.deployment_eligible);
  if (!candidates.length) throw new Error(requireApproved ? 'No approved model is available for live inference' : 'No verified model is available; run python -m entry_ai.train');
  return resolveModel(candidates[0].id, { requireApproved });
}

function readModel(directory) {
  const manifest = JSON.parse(fs.readFileSync(path.join(directory, 'manifest.json'), 'utf8'));
  if (manifest.architecture === 'raw_event_v2') return readDevelopmentModel(directory);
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
