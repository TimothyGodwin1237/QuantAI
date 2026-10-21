const fs = require('node:fs');
const path = require('node:path');
const engineRoot = path.resolve(__dirname, '../../../quantEngine');
function resolveModel() {
  const base = path.join(engineRoot, 'artifacts/entry_ai');
  const candidates = process.env.ENTRY_AI_RUN_DIR
    ? [path.resolve(process.env.ENTRY_AI_RUN_DIR)]
    : fs.readdirSync(base, { withFileTypes: true }).filter(d => d.isDirectory())
      .map(d => path.join(base, d.name)).filter(p => fs.existsSync(path.join(p, 'manifest.json')))
      .sort((a, b) => fs.statSync(path.join(b, 'manifest.json')).mtimeMs - fs.statSync(path.join(a, 'manifest.json')).mtimeMs);
  if (!candidates.length) throw new Error('No trained Entry AI model is available');
  const directory = candidates[0];
  const manifest = JSON.parse(fs.readFileSync(path.join(directory, 'manifest.json'), 'utf8'));
  if (!manifest.selected_policy) throw new Error('Model manifest has no selected confidence policy');
  for (const file of ['stage1_move.json', 'stage2_direction.json', 'metadata.json']) {
    if (!fs.existsSync(path.join(directory, 'model', file))) throw new Error(`Missing model file: ${file}`);
  }
  return { directory, run_id: manifest.run_id, architecture: manifest.architecture,
    policy: manifest.selected_policy, symbol: manifest.symbol, source: 'computed_inference',
    modelRunId: manifest.run_id };
}
module.exports = { resolveModel, engineRoot };
