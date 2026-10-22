const test = require('node:test');
const assert = require('node:assert/strict');
const fs = require('node:fs');
const os = require('node:os');
const path = require('node:path');
const { readModel, resolveModel, FEATURE_PIPELINE_VERSION } = require('../src/services/signals.service');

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
