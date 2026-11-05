const test = require('node:test');
const assert = require('node:assert/strict');
const fs = require('node:fs');
const os = require('node:os');
const path = require('node:path');
const { readModel, resolveModel, listModels, engineRoot, FEATURE_PIPELINE_VERSION } = require('../src/services/signals.service');

function compactFixture(parent = os.tmpdir()) {
  const directory = fs.mkdtempSync(path.join(parent, 'compact-entry-ai-'));
  const sha256 = file => require('node:crypto').createHash('sha256').update(fs.readFileSync(file)).digest('hex');
  const hash = file => sha256(path.join(directory, file));
  const write = (file, value) => fs.writeFileSync(path.join(directory, file), JSON.stringify(value));
  const source = 'entry_ai/raw_events/config.py';
  const sources = { [source]: sha256(path.join(engineRoot, source)) };
  const manifest = { architecture: 'raw_event_v2', storage_version: 'compact_model_inputs_v1', run_id: path.basename(directory),
    supported_replay: { from_date: '2020-01-01', to_date: '2026-12-31' }, status: 'rejected_validation' };
  const freeze = () => {
    write('freeze.json', { hashes: Object.fromEntries(['stage1.json', 'stage2.json', 'inputs.json'].map(file => [file, hash(file)])) });
    Object.assign(manifest, { verification_sha256: hash('verification.json'), freeze_sha256: hash('freeze.json'), metadata_sha256: hash('metadata.json') });
    write('manifest.json', manifest);
  };
  write('stage1.json', {}); write('stage2.json', {}); write('metadata.json', {});
  write('inputs.json', { source_hashes: sources });
  write('verification.json', { verification_passed: true, checks: { independent_policy: true } });
  write('results.json', { selection: { frequency: {}, actionable: {} } });
  freeze();
  return { directory, source, sources, hash, write, freeze, manifest, cleanup: () => {
    assert.equal(path.dirname(path.resolve(directory)), path.resolve(parent));
    assert.ok(path.basename(directory).startsWith('compact-entry-ai-'));
    fs.rmSync(directory, { recursive: true, force: true });
  } };
}

test('compact model discovery checks frozen files and retains offline status', () => {
  const fixture = compactFixture();
  const { directory, write } = fixture;
  try {
    const model = readModel(directory);
    assert.equal(model.offline_only, true); assert.equal(model.deployment_eligible, false);
    assert.equal(model.status, 'rejected_validation');
    assert.equal(model.supported_replay.from_date, '2020-01-01');
    write('stage1.json', { tampered: true });
    assert.throws(() => readModel(directory), /Frozen model artifact changed/);
  } finally {
    fixture.cleanup();
  }
});

test('compact model source maps must be nonempty and pinned by the artifact freeze', () => {
  const fixture = compactFixture();
  const { directory, write, hash, freeze, manifest } = fixture;
  try {
    write('inputs.json', { source_hashes: {} });
    assert.throws(() => readModel(directory), /Frozen model artifact changed: inputs.json/);
    for (const source_hashes of [undefined, {}, [], 'invalid']) {
      write('inputs.json', { source_hashes }); freeze();
      assert.throws(() => readModel(directory), /no frozen source hashes/);
    }
    write('freeze.json', { hashes: { 'stage1.json': hash('stage1.json') } });
    write('manifest.json', { ...manifest, freeze_sha256: hash('freeze.json') });
    assert.throws(() => readModel(directory), /inputs are not frozen/);
  } finally { fixture.cleanup(); }
});

test('compact model rejects changed production sources and omits them from discovery', () => {
  const parent = path.join(engineRoot, 'artifacts', 'entry_ai');
  fs.mkdirSync(parent, { recursive: true });
  const fixture = compactFixture(parent);
  const { directory, source, write, freeze, manifest } = fixture;
  try {
    assert.ok(listModels().some(model => model.id === manifest.run_id));
    write('inputs.json', { source_hashes: { [source]: '0'.repeat(64) } }); freeze();
    assert.throws(() => readModel(directory), /Frozen model source changed/);
    assert.ok(!listModels().some(model => model.id === manifest.run_id));
    assert.throws(() => resolveModel(manifest.run_id), /unavailable or incomplete/);
  } finally { fixture.cleanup(); }
});

test('compact source paths cannot escape entry_ai lexically or through symlinks', t => {
  const fixture = compactFixture();
  const { directory, source, sources, write, freeze } = fixture;
  try {
    for (const file of ['../entry_ai/raw_events/config.py', 'entry_ai/../train.py', 'entry_ai\\..\\train.py',
      '/entry_ai/raw_events/config.py', 'C:\\entry_ai\\train.py', 'entry_ai/raw_events/config.py:stream',
      'research/file.py', 'entry_ai//train.py']) {
      write('inputs.json', { source_hashes: { [file]: sources[source] } }); freeze();
      assert.throws(() => readModel(directory), /Invalid frozen model source/, file);
    }
    write('inputs.json', { source_hashes: sources }); freeze();
    const originalRealpath = fs.realpathSync;
    const target = path.resolve(engineRoot, source);
    const mocked = t.mock.method(fs, 'realpathSync', (file, ...args) => path.resolve(file) === target
      ? path.join(os.tmpdir(), 'escaped-model-source.py') : originalRealpath(file, ...args));
    assert.throws(() => readModel(directory), /source escaped entry_ai/);
    mocked.mock.restore();
    write('inputs.json', { source_hashes: { [source.replaceAll('/', '\\')]: sources[source] } }); freeze();
    assert.equal(readModel(directory).offline_only, true, 'Windows source keys remain compatible');
  } finally { fixture.cleanup(); }
});

test('model feature contracts and independently verified precision gate live eligibility', () => {
  const directory = fs.mkdtempSync(path.join(os.tmpdir(), 'strategy-monitor-model-'));
  const originalOverride = process.env.ENTRY_AI_RUN_DIR;
  const manifest = {
    run_id: 'test', feature_pipeline_version: FEATURE_PIPELINE_VERSION, status: 'accepted',
    deployment_eligible: true, verification_passed: true, selected_policy: { move_threshold: .9 },
    validation_metrics: { resolved_directional_precision: .85, signal_count: 75, resolved_signal_count: 20, strict_directional_precision: 17 / 75 },
    final_test_metrics: { resolved_directional_precision: .82, signal_count: 80, resolved_signal_count: 50, strict_directional_precision: 41 / 80 },
  };
  const writeManifest = () => fs.writeFileSync(path.join(directory, 'manifest.json'), JSON.stringify(manifest));
  try {
    fs.mkdirSync(path.join(directory, 'model'));
    for (const file of ['stage1_move.json', 'stage2_direction.json']) fs.writeFileSync(path.join(directory, 'model', file), '{}');
    fs.writeFileSync(path.join(directory, 'model', 'metadata.json'), JSON.stringify({ feature_pipeline_version: FEATURE_PIPELINE_VERSION }));
    writeManifest();
    assert.equal(readModel(directory).deployment_eligible, true);
    process.env.ENTRY_AI_RUN_DIR = directory;
    assert.equal(resolveModel(undefined, { requireApproved: true }).test_resolved_precision, .82);
    assert.equal(readModel(directory).validation_resolved_signal_count, 20);
    assert.equal(readModel(directory).test_resolved_signal_count, 50);
    assert.equal(readModel(directory).test_strict_precision, 41 / 80);
    manifest.final_test_metrics.resolved_directional_precision = .79;
    writeManifest();
    assert.equal(readModel(directory).deployment_eligible, false);
    assert.equal(resolveModel().deployment_eligible, false, 'Rejected compatible model remains available for offline diagnostics');
    assert.throws(() => resolveModel(undefined, { requireApproved: true }), /Live inference requires/);
    manifest.final_test_metrics.resolved_directional_precision = .82;
    manifest.verification_passed = false;
    writeManifest();
    assert.throws(() => readModel(directory), /verification is incomplete or failed/);
    manifest.verification_passed = true;
    manifest.feature_pipeline_version = 'legacy';
    writeManifest();
    assert.throws(() => readModel(directory), /incompatible calendar/);
    manifest.feature_pipeline_version = FEATURE_PIPELINE_VERSION;
    writeManifest();
    fs.writeFileSync(path.join(directory, 'model', 'metadata.json'), '{}');
    assert.throws(() => readModel(directory), /metadata uses incompatible/);
  } finally {
    if (originalOverride === undefined) delete process.env.ENTRY_AI_RUN_DIR;
    else process.env.ENTRY_AI_RUN_DIR = originalOverride;
    const safeRoot = path.resolve(os.tmpdir()) + path.sep;
    assert.ok(path.resolve(directory).startsWith(safeRoot) && path.basename(directory).startsWith('strategy-monitor-model-'));
    fs.rmSync(directory, { recursive: true, force: true });
  }
});

test('precision-first live approval requires both directions, all-signal accuracy, and sample support without a daily quota', () => {
  const directory = fs.mkdtempSync(path.join(os.tmpdir(), 'strategy-monitor-model-'));
  const metrics = { resolved_directional_precision: .9, strict_directional_precision: .85,
    signal_count: 60, resolved_signal_count: 57, trading_session_count: 100,
    signal_counts: { CALL: 30, PUT: 30 }, per_class: { CALL: { precision: .85 }, PUT: { precision: .85 } } };
  const baseline = { run_id: 'precision-test', feature_pipeline_version: FEATURE_PIPELINE_VERSION, status: 'accepted',
    policy_profile: 'precision_first', deployment_eligible: true, verification_passed: true,
    policy_search: { target_signals_per_session: [2, 3] },
    selected_policy: { move_threshold: .6, call_threshold: .8, put_threshold: .8, minimum_direction_margin: .25 },
    validation_metrics: structuredClone(metrics), final_test_metrics: structuredClone(metrics),
    stage1_validation: { balanced_accuracy: .6 }, stage1_test: { balanced_accuracy: .6 } };
  const read = manifest => {
    fs.writeFileSync(path.join(directory, 'manifest.json'), JSON.stringify(manifest));
    return readModel(directory);
  };
  try {
    fs.mkdirSync(path.join(directory, 'model'));
    for (const file of ['stage1_move.json', 'stage2_direction.json']) fs.writeFileSync(path.join(directory, 'model', file), '{}');
    fs.writeFileSync(path.join(directory, 'model', 'metadata.json'), JSON.stringify({ feature_pipeline_version: FEATURE_PIPELINE_VERSION }));
    const approved = read(baseline);
    assert.equal(approved.deployment_eligible, true);
    assert.equal(approved.target_signals_per_session, null, 'An inherited frequency target must not become a precision-first quota');
    assert.equal(approved.test_signals_per_session, .6, 'Low frequency alone must not reject a precision-first model');
    assert.deepEqual(approved.policy, baseline.selected_policy);
    for (const split of ['validation_metrics', 'final_test_metrics']) {
      for (const measure of ['strict_directional_precision', 'resolved_directional_precision']) {
        const failing = structuredClone(baseline); failing[split][measure] = .79;
        assert.equal(read(failing).deployment_eligible, false, `${split} ${measure} must reach 80%`);
      }
      for (const side of ['CALL', 'PUT']) {
        const inaccurate = structuredClone(baseline); inaccurate[split].per_class[side].precision = .79;
        assert.equal(read(inaccurate).deployment_eligible, false, `${split} ${side} must individually reach 80%`);
        const sparse = structuredClone(baseline); sparse[split].signal_counts[side] = 29;
        assert.equal(read(sparse).deployment_eligible, false, `${split} ${side} requires 30 evaluated signals`);
      }
      const incomplete = structuredClone(baseline); delete incomplete[split].per_class;
      assert.equal(read(incomplete).deployment_eligible, false, 'Missing direction metrics cannot imply approval');
    }
    for (const split of ['stage1_validation', 'stage1_test']) {
      const chance = structuredClone(baseline); chance[split].balanced_accuracy = .5;
      assert.equal(read(chance).deployment_eligible, false, `${split} must perform above chance`);
    }
    const legacy = structuredClone(baseline); legacy.policy_profile = 'active_moves';
    assert.deepEqual(read(legacy).target_signals_per_session, [2, 3], 'Older profile metadata stays intact');
  } finally {
    const safeRoot = path.resolve(os.tmpdir()) + path.sep;
    assert.ok(path.resolve(directory).startsWith(safeRoot) && path.basename(directory).startsWith('strategy-monitor-model-'));
    fs.rmSync(directory, { recursive: true, force: true });
  }
});
