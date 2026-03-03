import requests
import pandas as pd
from datetime import datetime, timedelta
from io import StringIO
import os
import time
import random
from glob import glob
import numpy as np
from concurrent.futures import ThreadPoolExecutor, as_completed

# ================= CONFIG =================
DAILY_FOLDER = "daily_data"
STOCK_FOLDER = "stock_data"
RANKING_FILE = "stock_accumulation_ranking.csv"

BASE_URL_TEMPLATE = (
    "https://www.nseindia.com/api/reports?"
    "archives=%5B%7B%22name%22%3A%22Full%20Bhavcopy%20and%20Security%20Deliverable%20data%22%2C"
    "%22type%22%3A%22daily-reports%22%2C%22category%22%3A%22capital-market%22%2C"
    "%22section%22%3A%22equities%22%7D%5D"
    "&date={}&type=equities&mode=single"
)

HEADERS = {
    "User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64)",
    "Accept": "text/csv,*/*;q=0.9",
    "Referer": "https://www.nseindia.com/",
    "Connection": "keep-alive"
}
# ===========================================

os.makedirs(DAILY_FOLDER, exist_ok=True)
os.makedirs(STOCK_FOLDER, exist_ok=True)

def clean_dataframe(df):
    """Apply basic cleaning to any dataframe"""
    # Strip column names
    df.columns = df.columns.str.strip()
    
    # Strip string columns
    for col in df.select_dtypes(include=['object']).columns:
        df[col] = df[col].astype(str).str.strip()
    
    # Handle DATE1 column - FIXED FOR ISO FORMAT
    if 'DATE1' in df.columns:
        # Check the format of the first non-null date
        sample_date = df['DATE1'].dropna().iloc[0] if not df['DATE1'].isna().all() else None
        
        if sample_date and '-' in str(sample_date):
            if str(sample_date)[4] == '-':  # Looks like YYYY-MM-DD (ISO format)
                df['DATE1'] = pd.to_datetime(df['DATE1'], format='%Y-%m-%d', errors='coerce')
            else:  # Try DD-MMM-YYYY format
                df['DATE1'] = pd.to_datetime(df['DATE1'], format='%d-%b-%Y', errors='coerce')
        else:
            # Let pandas infer
            df['DATE1'] = pd.to_datetime(df['DATE1'], errors='coerce')
    
    # Convert numeric columns
    numeric_cols = ['OPEN_PRICE', 'HIGH_PRICE', 'LOW_PRICE', 'CLOSE_PRICE', 'DELIV_PER']
    for col in numeric_cols:
        if col in df.columns:
            df[col] = pd.to_numeric(df[col], errors='coerce')
    
    return df

# ---------- NSE Session ----------
def create_session():
    session = requests.Session()
    session.headers.update(HEADERS)
    session.get("https://www.nseindia.com", timeout=10)
    return session

# ---------- Download One Date ----------
def download_bhavcopy(session, date_str):
    url = BASE_URL_TEMPLATE.format(date_str)
    for attempt in range(3):
        try:
            response = session.get(url, timeout=15)
            if response.status_code == 200 and "SYMBOL" in response.text:
                df = pd.read_csv(StringIO(response.text))
                return df
            elif response.status_code in [403, 429]:
                print(f"⚠ Block detected on {date_str}. Cooling down...")
                time.sleep(20)
            else:
                return None
        except Exception:
            time.sleep(5)
    return None

# ---------- Step 1: Download 1-year daily files ----------
def download_last_year(max_days=365):
    session = create_session()
    today = datetime.today()
    for i in range(max_days):
        date = today - timedelta(days=i)
        if date.weekday() >= 5:
            continue
        formatted_date = date.strftime("%d-%b-%Y")
        file_path = os.path.join(DAILY_FOLDER, f"{formatted_date}.csv")
        if os.path.exists(file_path):
            continue
        print(f"Downloading: {formatted_date}")
        df = download_bhavcopy(session, formatted_date)
        if df is not None:
            df = clean_dataframe(df)
            df.to_csv(file_path, index=False)
            print(f"✅ Saved: {formatted_date}")
        else:
            print(f"✖ No data: {formatted_date}")
        time.sleep(random.uniform(1.5, 3.5))

# ---------- Step 2: Create Stock-wise CSVs (FIXED) ----------
def create_stock_files():
    files = glob(os.path.join(DAILY_FOLDER, "*.csv"))
    print(f"\nProcessing {len(files)} daily files...")
    
    all_data = []
    
    for file_idx, file in enumerate(files):
        try:
            df = pd.read_csv(file)
            df = clean_dataframe(df)
            
            # Filter for EQ series
            if 'SERIES' in df.columns:
                df_eq = df[df['SERIES'] == 'EQ'].copy()
                
                if not df_eq.empty:
                    all_data.append(df_eq)
            
        except Exception as e:
            print(f"Error processing {file}: {e}")
            continue
    
    if not all_data:
        print("❌ No EQ data found!")
        return
    
    # Combine all data
    combined_df = pd.concat(all_data, ignore_index=True)
    print(f"Total EQ rows: {len(combined_df)}")
    
    # Check date parsing
    print(f"\nDate range: {combined_df['DATE1'].min()} to {combined_df['DATE1'].max()}")
    
    # Sort by symbol and date
    combined_df = combined_df.sort_values(['SYMBOL', 'DATE1'])
    
    # Remove duplicates
    before_dedup = len(combined_df)
    combined_df = combined_df.drop_duplicates(subset=['SYMBOL', 'DATE1'], keep='last')
    print(f"After removing duplicates: {len(combined_df)} rows (removed {before_dedup - len(combined_df)})")
    
    # Group by symbol and save
    symbols = combined_df['SYMBOL'].unique()
    print(f"\nCreating files for {len(symbols)} stocks...")
    
    stocks_created = 0
    for i, symbol in enumerate(symbols):
        try:
            stock_data = combined_df[combined_df['SYMBOL'] == symbol].copy()
            
            if len(stock_data) > 0:
                # Convert date back to string for saving (keep ISO format for consistency)
                stock_data['DATE1'] = stock_data['DATE1'].dt.strftime('%Y-%m-%d')
                
                stock_file = os.path.join(STOCK_FOLDER, f"{symbol}.csv")
                stock_data.to_csv(stock_file, index=False)
                stocks_created += 1
            
            if (i + 1) % 100 == 0:
                print(f"  Processed {i + 1}/{len(symbols)} symbols")
                
        except Exception as e:
            print(f"Error saving {symbol}: {e}")
            continue
    
    print(f"✅ Created {stocks_created} stock files")
    
    # Show sample with date ranges
    if stocks_created > 0:
        print("\n📋 Sample stock files (first 5):")
        sample_files = glob(os.path.join(STOCK_FOLDER, "*.csv"))[:5]
        for f in sample_files:
            df = pd.read_csv(f)
            date_min = df['DATE1'].min() if 'DATE1' in df.columns else 'N/A'
            date_max = df['DATE1'].max() if 'DATE1' in df.columns else 'N/A'
            print(f"  {os.path.basename(f)}: {len(df)} rows (from {date_min} to {date_max})")

# ---------- Step 3: Analyze and Rank ----------
def analyze_and_rank():
    print("\nChoose time period for analysis:")
    print("1. 1 week")
    print("2. 1 month")
    print("3. 3 months")
    print("4. 6 months")
    print("5. 9 months")
    print("6. 1 year")
    option = input("Enter option (1-6): ").strip()
    
    today = datetime.today()
    days_map = {"1": 7, "2": 30, "3": 90, "4": 180, "5": 270, "6": 365}
    start_date = today - timedelta(days=days_map.get(option, 365))
    
    print(f"\nAnalyzing from {start_date.strftime('%Y-%m-%d')} to {today.strftime('%Y-%m-%d')}")
    
    files = glob(os.path.join(STOCK_FOLDER, "*.csv"))
    
    if not files:
        print("❌ No stock files found to analyze!")
        return
    
    print(f"Analyzing {len(files)} stocks...")
    
    ranking_list = []
    
    for i, file in enumerate(files):
        try:
            df = pd.read_csv(file)
            
            # Parse dates (they are in ISO format now)
            df['DATE1'] = pd.to_datetime(df['DATE1'])
            
            # Filter by date
            df_period = df[df['DATE1'] >= start_date].copy()
            
            if len(df_period) < 2:  # Need at least 2 days for analysis
                continue
            
            # Calculate metrics
            df_period['RANGE'] = df_period['HIGH_PRICE'] - df_period['LOW_PRICE']
            df_period['S'] = np.where(
                df_period['RANGE'] != 0,
                (df_period['CLOSE_PRICE'] - df_period['LOW_PRICE']) / df_period['RANGE'],
                0.5
            )
            
            # Score based on delivery % and position in range
            df_period['ACC_SCORE'] = 0
            condition = df_period['DELIV_PER'] > 60
            df_period.loc[condition & (df_period['S'] > 0.7), 'ACC_SCORE'] = 1
            df_period.loc[condition & (df_period['S'] < 0.3), 'ACC_SCORE'] = -1
            
            df_period['CUM_ACC_SCORE'] = df_period['ACC_SCORE'].cumsum()
            
            latest = df_period.iloc[-1]
            
            # Determine signal
            if latest['DELIV_PER'] > 60:
                if latest['S'] > 0.7:
                    signal = "Strong Accumulation"
                elif latest['S'] < 0.3:
                    signal = "Strong Distribution"
                else:
                    signal = "Neutral (High Delivery)"
            else:
                signal = "Ignore"
            
            ranking_list.append({
                'SYMBOL': latest['SYMBOL'],
                'LATEST_DATE': latest['DATE1'].strftime('%Y-%m-%d'),
                'CUM_ACC_SCORE': latest['CUM_ACC_SCORE'],
                'ACC_DIST_SIGNAL': signal,
                'TOTAL_DAYS': len(df_period)
            })
            
            if (i + 1) % 500 == 0:
                print(f"  Analyzed {i + 1}/{len(files)} stocks")
                
        except Exception as e:
            continue
    
    if not ranking_list:
        print("No stocks with sufficient data found")
        return
    
    # Create ranking
    ranking_df = pd.DataFrame(ranking_list)
    ranking_df = ranking_df.sort_values('CUM_ACC_SCORE', ascending=False).reset_index(drop=True)
    ranking_df['RANK'] = ranking_df.index + 1
    ranking_df.to_csv(RANKING_FILE, index=False)
    
    print(f"\n✅ Ranking saved to {RANKING_FILE}")
    print("\n" + "="*80)
    print("TOP 20 STOCKS BY ACCUMULATION SCORE")
    print("="*80)
    print(ranking_df[['RANK', 'SYMBOL', 'CUM_ACC_SCORE', 'ACC_DIST_SIGNAL', 'TOTAL_DAYS']].head(20).to_string(index=False))

# ================= MAIN =================
if __name__ == "__main__":
    start_time = time.time()
    
    print("\n" + "="*80)
    print("🚀 STOCK ACCUMULATION ANALYSIS ENGINE")
    print("="*80)
    
    # Step 1: Download
    if not os.listdir(DAILY_FOLDER):
        print("\n📥 Step 1: Downloading data...")
        download_last_year()
    else:
        print("\n✅ Step 1: Data exists, skipping download")
    
    # Step 2: Create stock files
    print("\n📊 Step 2: Creating stock-wise files...")
    create_stock_files()
    
    # Step 3: Analyze and rank
    print("\n📈 Step 3: Analyzing and ranking...")
    analyze_and_rank()
    
    elapsed = time.time() - start_time
    print(f"\n🎉 All done in {elapsed:.2f} seconds!")
    
    # Summary
    stock_files = glob(os.path.join(STOCK_FOLDER, "*.csv"))
    print(f"\n📁 Summary:")
    print(f"  - Daily files: {len(glob(os.path.join(DAILY_FOLDER, '*.csv')))}")
    print(f"  - Stock files: {len(stock_files)}")
    print(f"  - Ranking file: {RANKING_FILE}")