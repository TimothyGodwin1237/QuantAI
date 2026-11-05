"""Descriptive reports and paired weekly-block uncertainty; no model selection."""
from collections import Counter
import json
from pathlib import Path
import numpy as np
import pandas as pd
from tqdm.auto import tqdm

from entry_ai.raw_events.common import read, atomic_json, check_hashes
from entry_ai.raw_events.metrics import signal_metrics, binary_report
from .run import STUDY, BASELINE

VARIANTS=('baseline','natural_probability','natural_weighting','overlap_uniqueness','recent_half_life')


def directory(year,variant):
    parent=STUDY/'stage2_weights' if variant in VARIANTS[3:] else STUDY
    return parent/f'fold_{year}'/variant


def daily_counts(table,report):
    known=table.label>=0
    emitted=table.actionable_event.isin([0,1]) & known
    times=pd.to_datetime(table.timestamp,utc=True).dt.tz_convert('Asia/Kolkata')
    x=pd.DataFrame(dict(date=times.dt.strftime('%Y-%m-%d'),events=emitted.astype(int),
        correct=(emitted & (table.label==table.actionable_event)).astype(int),
        resolved=(emitted & table.label.isin([0,1])).astype(int)))
    x=x.groupby('date').sum()
    freq=pd.DataFrame(report['frequency']['daily']).set_index('trading_date')
    x=x.reindex(freq.index,fill_value=0)
    # Frequency includes unknown-outcome signals; precision denominators do not.
    x['frequency']=freq.actionable_events
    events=pd.DataFrame(report['opportunities']['events'])
    opp=events.groupby('trading_date').agg(opportunities=('captured','size'),captured=('captured','sum'))
    return x.join(opp).fillna(0)


def weekly_paired_interval(base,candidate,repetitions=3000):
    if not base.index.equals(candidate.index):raise ValueError('Comparison dates must match exactly')
    dates=pd.to_datetime(base.index)
    groups=dates.to_period('W-SUN').astype(str)
    columns=['events','correct','resolved','frequency','opportunities','captured']
    joined=pd.concat([base[columns].add_prefix('base_'),candidate[columns].add_prefix('candidate_')],axis=1)
    joined['week']=groups;joined['year']=dates.year
    weeks=joined.groupby(['year','week']).sum();rng=np.random.default_rng(20261029)
    draws=np.zeros((repetitions,12))
    for year in weeks.index.get_level_values(0).unique():
        values=weeks.loc[year].to_numpy(float)
        draws+=values[rng.integers(0,len(values),(repetitions,len(values)))].sum(axis=1)
    def ratios(v):
        return np.column_stack([v[:,1]/v[:,0],v[:,1]/v[:,2],v[:,5]/v[:,4]])
    changes=ratios(draws[:,6:])-ratios(draws[:,:6])
    return dict(zip(('strict_precision_delta','resolved_precision_delta','capture_rate_delta'),
        [np.quantile(changes[:,i],[.025,.975]).tolist() for i in range(3)]))


def main():
    print('Research summary started.')
    for parent in (STUDY,STUDY/'stage2_weights'):
        if read(parent/'study_complete.json')['status']!='complete':raise ValueError('Experiments incomplete')
    tables={};reports={};daily={};rows=[];pooled={}
    with tqdm(total=15,desc='Summarizing verified windows',unit='result') as bar:
        for variant in VARIANTS:
            for year in (2023,2024,2025):
                p=directory(year,variant);check_hashes(p,read(p/'complete.json')['hashes'])
                table=pd.read_csv(p/'predictions.csv');r=read(p/'results.json')
                tables[year,variant]=table;reports[year,variant]=r;daily[year,variant]=daily_counts(table,r)
                a,f,o=r['actionable'],r['frequency'],r['opportunities']
                rows.append(dict(year=year,variant=variant,raw_bars=f['raw_qualified_prediction_bars'],events=a['signal_count'],
                    calls=a['signal_counts']['CALL'],puts=a['signal_counts']['PUT'],sessions=f['observed_regular_sessions'],
                    mean_events=f['mean_events_per_session'],strict=a['strict_directional_precision'],resolved=a['resolved_directional_precision'],
                    stage2_auc=r['stage2_native']['roc_auc'],captured=o['captured'],opportunities=o['opportunity_count'],
                    precision_interval=a['strict_precision_wilson_95'],confusion_matrix=a['confusion_matrix'],
                    acceptance=r['active_moves_acceptance'],report=str(p/'results.json')))
                bar.update()
            table=pd.concat([tables[y,variant] for y in (2023,2024,2025)],ignore_index=True)
            days=pd.concat([daily[y,variant] for y in (2023,2024,2025)])
            times=pd.to_datetime(table.timestamp,utc=True);known=table.label>=0;native=known & table.native_candidate
            signal=signal_metrics(table.label[known].to_numpy(),table.actionable_event[known].to_numpy(),times[known].dt.tz_convert('Asia/Kolkata').dt.date)
            moves=native & (table.label!=2)
            counts=days.frequency.to_numpy(int);opportunities=int(days.opportunities.sum());captured=int(days.captured.sum())
            failures=Counter()
            for year in (2023,2024,2025):failures.update(reports[year,variant]['opportunities']['first_failed_gate_counts'])
            pooled[variant]=dict(actionable=signal,stage2=binary_report((table.label[moves]==0).astype(int),table.call_score[moves]),
                stage1=binary_report((table.label[native]!=2).astype(int),table.move_score[native]),
                raw_prediction_bars=sum(reports[y,variant]['frequency']['raw_qualified_prediction_bars'] for y in (2023,2024,2025)),
                sessions=len(days),mean_events=float(counts.mean()),median_events=float(np.median(counts)),
                event_distribution={str(k):int(v) for k,v in Counter(counts).items()},
                session_percentages=dict(zero=float(np.mean(counts==0)*100),one=float(np.mean(counts==1)*100),
                    two_to_three=float(np.mean((counts>=2)&(counts<=3))*100),more_than_three=float(np.mean(counts>3)*100)),
                opportunities=opportunities,captured=captured,missed=opportunities-captured,capture_rate=captured/opportunities,
                first_failed_gate_counts=dict(failures),label_distribution=signal['label_distribution'])
    comparisons={}
    for variant in VARIANTS[1:]:
        comparisons[variant]={}
        for scope,years in [('2023',[2023]),('2024',[2024]),('2025',[2025]),('pooled',[2023,2024,2025])]:
            a=pd.concat([daily[y,'baseline'] for y in years]);b=pd.concat([daily[y,variant] for y in years])
            comparisons[variant][scope]=weekly_paired_interval(a,b)
    payload=dict(windows=rows,pooled=pooled,paired_weekly_bootstrap_95=comparisons,
        uncertainty='3000 paired calendar-week block resamples stratified by evaluation year. Exploratory; not adjusted for repeated research or all serial dependence.',
        baseline_current=read(BASELINE/'manifest.json')['validation_metrics'],
        production_promoted=False,test_2026_used=False,
        decision='No candidate improves strict precision consistently across all three windows; preserve current production model.')
    atomic_json(STUDY/'comparison.json',payload)
    lines=['# Directional recovery: controlled pre-2026 results','',
        'No production model promoted. No 2026 records used. Original model and production source remain unchanged.','',
        '## Protocol','',
        'Evaluation years 2023, 2024 and 2025. For year Y: fit 2020 through Y-2, calibrate Q1 Y-1, audit Q2, select policy H2, freeze before Y. Thirty-minute purge. Actual eligible fitting starts August 2020 because of options availability. All results are retrospective development evidence.','',
        'Targets are the same 24-minute first-close-passage labels. Same event candidates, features, Stage2 architecture, eight-policy grid and cooldown. Stage1 study changes only probability mapping or training weights. Stage2 study changes only training weights, reusing existing fold models. The baseline here is refitted for each earlier cutoff, so it is not the current 2020-2024 model evaluated on its own development data.','',
        '## Per-window results','',
        '| Year | Variant | Events | Events/session | Strict | Resolved | Direction AUC | Opportunities captured |',
        '|---|---|---:|---:|---:|---:|---:|---:|']
    for r in sorted(rows,key=lambda r:(r['year'],VARIANTS.index(r['variant']))):
        lines.append(f"| {r['year']} | {r['variant']} | {r['events']} | {r['mean_events']:.3f} | {r['strict']:.2%} | {r['resolved']:.2%} | {r['stage2_auc']:.4f} | {r['captured']}/{r['opportunities']} |")
    lines+=['','## Aggregate results','','| Variant | Signals | CALL / PUT | Events/session | Strict | Resolved | Capture |','|---|---:|---:|---:|---:|---:|---:|']
    for name,r in pooled.items():
        a=r['actionable'];s=a['signal_counts']
        lines.append(f"| {name} | {a['signal_count']} | {s['CALL']} / {s['PUT']} | {r['mean_events']:.3f} | {a['strict_directional_precision']:.2%} | {a['resolved_directional_precision']:.2%} | {r['captured']}/{r['opportunities']} |")
    lines+=['','## Interpretation','',
        'Stage1 natural-prior scores are substantially better calibrated, but increased frequency does not create directional information. They fail the unchanged Stage1 balanced-accuracy gate at its fixed 0.5 cutoff and fail directional gates. That gate was not changed. Uniqueness weighting discounts overlapping supervised windows; recency uses a fixed 365-day half-life. Both maintain exactly balanced aggregate class weights. Neither has a repeatable directional advantage.','',
        'The opportunity report uses a separate fixed 30-minute, max(0.15%, 3 ATR) target, one-to-one matching and at least 50% remaining target room before first hit. It is not a count of all visually attractive chart moves. Saved per-window results retain missed-event gate attribution.','',
        'comparison.json includes per-side precision/recall, signal confusion matrices (actual rows and predicted columns: CALL, PUT, NO_TRADE), direction confusion matrices (PUT, CALL), raw bars versus events, label distributions, zero/one/2-3/>3 session frequencies and paired weekly-bootstrap intervals. Individual results.json files contain complete per-window metrics and unchanged acceptance blocks.','',
        '## Limitations and next action','',
        'These windows have been used in prior research; multiple comparisons limit inferential confidence. No future blind holdout is available in this study. Do not use inspected 2026 results for tuning. The existing candle/aggregate-option information has not shown a dependable directional edge. The next justified information-source study requires causally timestamped futures order flow or constituent breadth, with an untouched later period. Do not repeat these weighting/calibration experiments hoping for favorable outcomes.','',
        'No UI, README or default training/inference behavior was modified. The new isolated research scripts and regression tests preserve reproducibility. Detailed commands, audit receipts and final test outcomes are recorded in entry_ai_progress.md and audit outputs.']
    (STUDY/'report.md').write_text('\n'.join(lines)+'\n',encoding='utf-8')
    print('Research summary complete: '+str(STUDY/'report.md'))


if __name__=='__main__':main()
