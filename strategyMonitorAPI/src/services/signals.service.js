const fs = require('node:fs');
const path = require('node:path');
const engineRoot = path.resolve(__dirname, '../../../quantEngine');
function listModels() {
  const base = path.join(engineRoot, 'artifacts/entry_ai');
  if (!fs.existsSync(base)) return [];
  return fs.readdirSync(base, { withFileTypes: true }).filter(d => d.isDirectory()).flatMap(d => {
    try {
      const model = readModel(path.join(base, d.name));
      return [{ id: d.name, run_id: model.run_id, architecture: model.architecture,
        modified: fs.statSync(path.join(model.directory, 'manifest.json')).mtime.toISOString() }];
    } catch { return []; }
  }).sort((a, b) => b.modified.localeCompare(a.modified));
}
function resolveModel(modelId) {
  const base = path.join(engineRoot, 'artifacts/entry_ai');
  if (modelId !== undefined) {
    if (typeof modelId !== 'string' || !listModels().some(m => m.id === modelId)) throw new Error('Selected model is unavailable or incomplete');
    return readModel(path.join(base, modelId));
  }
  const candidates = process.env.ENTRY_AI_RUN_DIR
    ? [path.resolve(process.env.ENTRY_AI_RUN_DIR)]
    : fs.readdirSync(base, { withFileTypes: true }).filter(d => d.isDirectory())
      .map(d => path.join(base, d.name)).filter(p => fs.existsSync(path.join(p, 'manifest.json')))
      .sort((a, b) => fs.statSync(path.join(b, 'manifest.json')).mtimeMs - fs.statSync(path.join(a, 'manifest.json')).mtimeMs);
  if (!candidates.length) throw new Error('No trained Entry AI model is available');
  const directory = candidates[0];
  return readModel(directory);
}
function readModel(directory) {
  const manifest = JSON.parse(fs.readFileSync(path.join(directory, 'manifest.json'), 'utf8'));
  if (!manifest.selected_policy) throw new Error('Model manifest has no selected confidence policy');
  for (const file of ['stage1_move.json', 'stage2_direction.json', 'metadata.json']) {
    if (!fs.existsSync(path.join(directory, 'model', file))) throw new Error(`Missing model file: ${file}`);
  }
  return { directory, run_id: manifest.run_id, architecture: manifest.architecture,
    policy: manifest.selected_policy, symbol: manifest.symbol, source: 'computed_inference',
    modelRunId: manifest.run_id };
}
module.exports = { resolveModel, listModels, engineRoot };
