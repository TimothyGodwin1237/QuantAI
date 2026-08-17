import os
import sys
import argparse
import pandas as pd
import numpy as np

# Ensure path works
sys.path.append(os.path.abspath(os.path.join(os.path.dirname(__file__), '..')))

from db.connection import get_engine
from entry_ai.features import generate_features
from entry_ai.session_utils import assign_session_id
from entry_ai.labeling.label_generator import generate_entry_labels

def main():
    parser = argparse.ArgumentParser(description="Analyze Entry AI Labels")
    parser.add_argument("--method", choices=["fixed", "triple_barrier", "both"], default="both", help="Labeling method to analyze")
    args = parser.parse_args()

    print("Loading NIFTY underlying data...")
    engine = get_engine()
    # Load data for analysis
    query = """
    SELECT * FROM raw_underlying_candles 
    WHERE symbol = 'NIFTY' 
    ORDER BY timestamp ASC
    """
    df = pd.read_sql(query, engine)
    
    if df.empty:
        print("No NIFTY data found.")
        return
        
    print(f"Loaded {len(df)} candles.")
    
    print("Assigning session IDs...")
    sessions = assign_session_id(df)
    
    print("Generating Features...")
    df_features = generate_features(df, sessions)
    
    volatility = df_features['realized_volatility_10']
    
    def analyze_df(df_labels, name):
        print(f"\n================ {name.upper()} ==================")
        total_rows = len(df_labels)
        valid_labels = df_labels['label'].notna().sum()
        invalid_labels = total_rows - valid_labels
        
        print(f"Total Evaluated Signals: {total_rows}")
        print(f"Total Valid Labels: {valid_labels}")
        print(f"Total Invalid Labels (NaN): {invalid_labels}")
        
        if valid_labels > 0:
            counts = df_labels.loc[df_labels['label'].notna(), 'label_name'].value_counts()
            print("\nCounts:")
            print(counts)
            print("\nPercentages:")
            print((counts / valid_labels * 100).round(2).astype(str) + "%")
            
            valid_df = df_labels[df_labels['label'].notna()]
            
            # --- Consistency Validation ---
            violations = 0
            for idx, row in valid_df.iterrows():
                lbl = row['label_name']
                ev_type = row['event_type']
                if lbl in ['CALL', 'PUT']:
                    if ev_type != "TARGET_HIT":
                        print(f"VIOLATION at {idx}: label={lbl} but event_type={ev_type}")
                        violations += 1
                elif lbl == 'NO_TRADE':
                    if ev_type not in ["STOPPED", "TIMEOUT", "AMBIGUOUS"]:
                        print(f"VIOLATION at {idx}: label={lbl} but event_type={ev_type}")
                        violations += 1
            if violations == 0:
                print("\n[OK] Label/Event Consistency Verified: 0 Violations.")
            else:
                print(f"\n[FAIL] Found {violations} Label/Event Consistency Violations!")

            if 'event_offset' in valid_df.columns:
                print("\n--- Event Statistics ---")
                
                print("Event Types:")
                print(valid_df['event_type'].value_counts())
                
                print("\nEvent Offset (Candles):")
                offset_desc = valid_df['event_offset'].describe(percentiles=[0.5, 0.95])
                print(f"Average: {offset_desc['mean']:.2f}")
                print(f"Median: {offset_desc['50%']:.2f}")
                print(f"P95: {offset_desc['95%']:.2f}")
                
                # Compute approximate minute duration for backward compatibility output
                if 'event_timestamp' in valid_df.columns and 'entry_timestamp' in valid_df.columns:
                    duration = (valid_df['event_timestamp'] - valid_df['entry_timestamp']).dt.total_seconds() / 60.0
                    print("\nHolding Duration (Minutes):")
                    print(duration.describe())
            
            if name == "V2 TRIPLE BARRIER":
                print("\n--- V2 Volatility Statistics ---")
                valid_vol = valid_df['volatility_at_signal']
                if len(valid_vol) > 0:
                    print(f"Min: {valid_vol.min():.6f}")
                    print(f"Max: {valid_vol.max():.6f}")
                    print(f"Mean: {valid_vol.mean():.6f}")
                    print(f"Median: {valid_vol.median():.6f}")
                
                print("\n--- V2 Dynamic Target Distances ---")
                call_dist_pct = (valid_df['target_price_call'] / valid_df['entry_price']) - 1.0
                print("CALL Target Distance (%):")
                print((call_dist_pct * 100).describe())
                
                stop_dist_pct = 1.0 - (valid_df['stop_price_call'] / valid_df['entry_price'])
                print("CALL Stop Distance (%):")
                print((stop_dist_pct * 100).describe())
            
            print("\n--- Outcomes ---")
            print("CALL Outcomes Percentage:")
            print((valid_df['call_outcome'].value_counts(normalize=True)*100).round(2).astype(str) + "%")
            print("\nPUT Outcomes Percentage:")
            print((valid_df['put_outcome'].value_counts(normalize=True)*100).round(2).astype(str) + "%")

    if args.method in ["fixed", "both"]:
        print("\nGenerating V1 Fixed-Barrier Labels...")
        df_v1 = generate_entry_labels(df, sessions, volatility_series=volatility, labeling_method="fixed")
        analyze_df(df_v1, "V1 FIXED BARRIER")
        
    if args.method in ["triple_barrier", "both"]:
        print("\nGenerating V2 Triple-Barrier Labels...")
        df_v2 = generate_entry_labels(df, sessions, volatility_series=volatility, labeling_method="triple_barrier")
        analyze_df(df_v2, "V2 TRIPLE BARRIER")

if __name__ == "__main__":
    main()
