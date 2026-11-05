"""Summarize sealed comparisons without changing policies or choosing thresholds."""
from collections import Counter
from pathlib import Path
import numpy as np
import pandas as pd
from tqdm.auto import tqdm

from entry_ai.artifacts import ROOT, digest
from entry_ai.raw_events.common import read, atomic_json, check_hashes
from entry_ai.raw_events.metrics import signal_metrics, binary_report
from research.directional_recovery_20261029.summarize import daily_counts, weekly_paired_interval

PARENT=ROOT/'research/directional_recovery_20261029'
YEARS=(2023,2024,2025)


def report(study, variants, directories):
    tables={};results={};days={};windows=[];pooled={}
    for variant in tqdm(variants,desc='Summarizing chronological results',unit='variant'):
        for year in YEARS:
            directory=directories(year,variant)
            check_hashes(directory,read(directory/'complete.json')['hashes'])
            table=pd.read_csv(directory/'predictions.csv',float_precision='round_trip')
            result=read(directory/'results.json');a,f,o=result['actionable'],result['frequency'],result['opportunities']
            tables[year,variant]=table;results[year,variant]=result;days[year,variant]=daily_counts(table,result)
            windows.append(dict(year=year,variant=variant,raw_bars=f['raw_qualified_prediction_bars'],
                events=a['signal_count'],calls=a['signal_counts']['CALL'],puts=a['signal_counts']['PUT'],
                events_per_session=f['mean_events_per_session'],strict=a['strict_directional_precision'],
                resolved=a['resolved_directional_precision'],direction_auc=result['stage2_native']['roc_auc'],
                captured=o['captured'],opportunities=o['opportunity_count'],capture_rate=o['capture_rate'],
                full_classification=result['stage2_native'],full_signal_metrics=a,full_frequency=f,
                missed_gate_counts=o['first_failed_gate_counts'],acceptance=result['active_moves_acceptance'],
                results_file=str(directory/'results.json'),results_sha256=digest(directory/'results.json')))
        table=pd.concat([tables[y,variant] for y in YEARS],ignore_index=True)
        daily=pd.concat([days[y,variant] for y in YEARS]);known=table.label>=0
        native=known&table.native_candidate;moves=native&(table.label!=2)
        times=pd.to_datetime(table.timestamp,utc=True)
        counts=daily.frequency.to_numpy(int);events=int(daily.events.sum());correct=int(daily.correct.sum())
        opportunities=int(daily.opportunities.sum());captured=int(daily.captured.sum())
        signal=signal_metrics(table.label[known].to_numpy(),table.actionable_event[known].to_numpy(),
                             times[known].dt.tz_convert('Asia/Kolkata').dt.date)
        failures=Counter()
        for y in YEARS:failures.update(results[y,variant]['opportunities']['first_failed_gate_counts'])
        pooled[variant]=dict(actionable=signal,stage2=binary_report((table.label[moves]==0).astype(int),table.call_score[moves]),
            events=events,correct=correct,sessions=len(daily),events_per_session=float(counts.mean()),
            median_events=float(np.median(counts)),distribution={str(k):int(v) for k,v in Counter(counts).items()},
            session_percentages=dict(zero=float(np.mean(counts==0)*100),one=float(np.mean(counts==1)*100),
                two_to_three=float(np.mean((counts>=2)&(counts<=3))*100),more_than_three=float(np.mean(counts>3)*100)),
            raw_prediction_bars=sum(results[y,variant]['frequency']['raw_qualified_prediction_bars'] for y in YEARS),
            opportunities=opportunities,captured=captured,missed=opportunities-captured,capture_rate=captured/opportunities,
            missed_gate_counts=dict(failures))
    intervals={}
    for variant in variants[1:]:
        intervals[variant]={}
        for scope,years in [('2023',[2023]),('2024',[2024]),('2025',[2025]),('pooled',list(YEARS))]:
            intervals[variant][scope]=weekly_paired_interval(pd.concat([days[y,variants[0]] for y in years]),
                                                            pd.concat([days[y,variant] for y in years]))
    payload=dict(windows=windows,pooled=pooled,paired_weekly_bootstrap_95=intervals,
        uncertainty='3000 paired calendar-week blocks stratified by year. Retrospective/exploratory and not multiplicity-adjusted.',
        period_protocol='For Y: fit through Y-2; Q1 Y-1 calibrate, Q2 audit, H2 policy; freeze before Y. Thirty-minute boundary purge.',
        prediction_labels='Unchanged primary24min first-close-passage; rows=actual,columns=predicted CALL/PUT/NO_TRADE. Classifier binary matrix order PUT/CALL.',
        opportunity_definition='Fixed30min max(0.15%,3ATR) move, one-to-one matching, prehit signal with>=50%targetremaining; not all visually appealing chart swings.',
        test_2026_used=False,production_promoted=False)
    atomic_json(study/'comparison.json',payload)
    lines=['# Verified chronological comparison','',
        'All periods are pre-2026 retrospective development. Acceptance thresholds were unchanged. A genuine future holdout is still required.','',
        '| Year | Variant | Events | Per session | Strict precision | Resolved precision | Direction AUC | Capture |',
        '|---|---|---:|---:|---:|---:|---:|---:|']
    for w in sorted(windows,key=lambda x:(x['year'],variants.index(x['variant']))):
        lines.append(f"|{w['year']}|{w['variant']}|{w['events']}|{w['events_per_session']:.3f}|{w['strict']:.2%}|{w['resolved']:.2%}|{w['direction_auc']:.4f}|{w['captured']}/{w['opportunities']}|")
    lines += ['','| Variant | Signals | CALL / PUT | Per session | Strict | Resolved | Capture |',
              '|---|---:|---:|---:|---:|---:|---:|']
    for variant,p in pooled.items():
        a=p['actionable'];s=a['signal_counts']
        lines.append(f"|{variant}|{a['signal_count']}|{s['CALL']} / {s['PUT']}|{p['events_per_session']:.3f}|{a['strict_directional_precision']:.2%}|{a['resolved_directional_precision']:.2%}|{p['captured']}/{p['opportunities']}|")
    lines += ['','## Uncertainty and interpretation','']
    for variant in variants[1:]:
        ci=intervals[variant]['pooled']['strict_precision_delta']
        lines.append(f"{variant}: paired weekly 95% interval for pooled strict-precision change [{ci[0]*100:.2f}, {ci[1]*100:.2f}] percentage points. This does not account for all repeated research or establish future confirmation.")
    lines += ['','comparison.json retains each window and pooled per-class precision/recall, confusion matrices, abstention, daily frequency distribution, zero/one/2–3/>3 session percentages, raw bars versus events, opportunity capture and missed-gate attribution. Full results.json files retain every unchanged acceptance result.','',
        'No claim of trading profitability follows from directional correctness. Historical IV delivery latency and the late2025 underlying-volume regime remain unverified source-data limitations.','']
    (study/'comparison_report.md').write_text('\n'.join(lines),encoding='utf-8')
    return payload


def main():
    print('November comparison reporting started.')
    iv=ROOT/'research/option_surface_20261104'
    report(iv,('matched_core','surface_lag1','surface_lag3'),lambda year,variant:iv/f'fold_{year}'/variant)
    clean=ROOT/'research/candle_quality_20261104/comparison'
    report(clean,('baseline','corrected_inputs'),lambda year,variant:
           PARENT/f'fold_{year}'/'baseline' if variant=='baseline' else clean/f'fold_{year}')
    print('November comparison reports complete.')


if __name__=='__main__':main()
