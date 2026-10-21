const fs = require('fs');
const path = require('path');
const readline = require('readline');

class SignalsService {
  constructor() {
    this.signalsMap = new Map();
    this.modelInfo = null;
    this.isLoaded = false;
    this.loadingPromise = null;
    this.callCount = 0;
    this.putCount = 0;
    this.noTradeCount = 0;
  }

  normalizeTimestampToMinute(ts) {
    if (!ts) return null;
    const date = new Date(ts);
    if (isNaN(date.getTime())) return null;
    return Math.floor(date.getTime() / 60000);
  }

  async loadModelArtifacts() {
    if (this.isLoaded) return;
    if (this.loadingPromise) return this.loadingPromise;

    this.loadingPromise = (async () => {
      try {
        const artifactsBase = path.resolve(
          __dirname,
          '../../../quantEngine/artifacts/entry_ai'
        );

        if (!fs.existsSync(artifactsBase)) {
          console.warn(`[SignalsService] Artifacts dir not found at ${artifactsBase}`);
          this.isLoaded = true;
          return;
        }

        // Find latest model folder
        const entries = fs.readdirSync(artifactsBase, { withFileTypes: true });
        const modelDirs = entries
          .filter((d) => d.isDirectory() && d.name.startsWith('model_'))
          .map((d) => d.name)
          .sort()
          .reverse();

        if (modelDirs.length === 0) {
          console.warn('[SignalsService] No model directories found');
          this.isLoaded = true;
          return;
        }

        const modelDirName = modelDirs[0];
        const modelPath = path.join(artifactsBase, modelDirName);

        // Load manifest
        const manifestPath = path.join(modelPath, 'manifest.json');
        if (fs.existsSync(manifestPath)) {
          try {
            const manifestData = JSON.parse(fs.readFileSync(manifestPath, 'utf8'));
            this.modelInfo = {
              run_id: manifestData.run_id,
              architecture: manifestData.architecture,
              symbol: manifestData.symbol,
              train_end: manifestData.config?.train_end,
              validation_start: manifestData.config?.validation_start,
              validation_end: manifestData.config?.validation_end,
              test_start: manifestData.config?.test_start,
              policy: manifestData.selection?.policy || {},
              status: manifestData.status,
            };
          } catch (e) {
            console.error('[SignalsService] Error reading manifest.json:', e.message);
          }
        }

        // Load prediction files
        const predictionFiles = [
          path.join(modelPath, 'test_predictions.csv'),
          path.join(modelPath, 'validation_predictions.csv'),
        ];

        let totalLoaded = 0;
        for (const filePath of predictionFiles) {
          if (!fs.existsSync(filePath)) continue;
          const fileName = path.basename(filePath);
          console.log(`[SignalsService] Loading signals from ${fileName}...`);

          const fileStream = fs.createReadStream(filePath);
          const rl = readline.createInterface({
            input: fileStream,
            crlfDelay: Infinity,
          });

          let isHeader = true;
          let headerCols = [];

          for await (const line of rl) {
            if (!line.trim()) continue;
            if (isHeader) {
              headerCols = line.split(',').map((c) => c.trim());
              isHeader = false;
              continue;
            }

            const values = line.split(',');
            const row = {};
            headerCols.forEach((col, idx) => {
              row[col] = values[idx];
            });

            const minuteKey = this.normalizeTimestampToMinute(row.timestamp);
            if (minuteKey === null) continue;

            const predNum = parseInt(row.prediction, 10);
            let signalName = 'NO_TRADE';
            if (predNum === 0) {
              signalName = 'CALL';
              this.callCount++;
            } else if (predNum === 1) {
              signalName = 'PUT';
              this.putCount++;
            } else {
              this.noTradeCount++;
            }

            const moveVal = row.move_score ? parseFloat(row.move_score) : null;
            const callVal = row.call_score ? parseFloat(row.call_score) : null;
            const isTest = fileName.includes('test');
            const sourcePartition = isTest ? 'Test Set (XGBoost)' : 'Validation Set (XGBoost)';

            let decisionReason = 'Below threshold or cooldown';
            if (predNum === 0) {
              decisionReason = `Stage 1 Move (${moveVal !== null ? moveVal.toFixed(3) : '—'} ≥ 0.50) & Bullish Call (${callVal !== null ? callVal.toFixed(3) : '—'} ≥ 0.830)`;
            } else if (predNum === 1) {
              const putProb = callVal !== null ? (1 - callVal).toFixed(3) : '—';
              decisionReason = `Stage 1 Move (${moveVal !== null ? moveVal.toFixed(3) : '—'} ≥ 0.50) & Bearish Put (${putProb} ≥ 0.842)`;
            } else {
              if (moveVal !== null && moveVal < 0.5) {
                decisionReason = `Stage 1 Move (${moveVal.toFixed(3)} < 0.50) → No breakout`;
              } else if (callVal !== null) {
                decisionReason = `Direction margin not met (Call score: ${callVal.toFixed(3)})`;
              } else {
                decisionReason = 'No trade decision';
              }
            }

            this.signalsMap.set(minuteKey, {
              prediction: predNum,
              signal: signalName,
              move_score: moveVal,
              call_score: callVal,
              timestamp: row.timestamp,
              source: isTest ? 'test_set' : 'validation_set',
              source_partition: sourcePartition,
              source_file: fileName,
              decision_reason: decisionReason,
            });
            totalLoaded++;
          }
        }

        console.log(
          `[SignalsService] Successfully indexed ${totalLoaded} AI predictions across validation & test sets! (CALL: ${this.callCount}, PUT: ${this.putCount})`
        );
        this.isLoaded = true;
      } catch (err) {
        console.error('[SignalsService] Failed to load model artifacts:', err);
        this.isLoaded = true;
      }
    })();

    return this.loadingPromise;
  }

  getSignalForTimestamp(ts) {
    const minuteKey = this.normalizeTimestampToMinute(ts);
    if (minuteKey === null) return null;
    return this.signalsMap.get(minuteKey) || null;
  }

  getModelInfo() {
    return {
      model: this.modelInfo,
      totalPredictionsIndexed: this.signalsMap.size,
      signalCounts: {
        CALL: this.callCount,
        PUT: this.putCount,
        NO_TRADE: this.noTradeCount,
      },
    };
  }
}

const signalsService = new SignalsService();
module.exports = signalsService;
