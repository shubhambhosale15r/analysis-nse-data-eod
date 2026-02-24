import requests
import pandas as pd
from io import StringIO
import time
from datetime import datetime, timedelta


def get_date_range(period):
    today = datetime.today()

    if period == "1w":
        start = today - timedelta(weeks=1)
    elif period == "1m":
        start = today - timedelta(days=30)
    elif period == "3m":
        start = today - timedelta(days=90)
    elif period == "1y":
        start = today - timedelta(days=365)
    else:
        raise ValueError("Invalid period. Use: 1w, 1m, 3m, 1y")

    return start.strftime("%d-%m-%Y"), today.strftime("%d-%m-%Y")


def get_bulk_deals(period="1m"):
    from_date, to_date = get_date_range(period)

    url = f"https://www.nseindia.com/api/historicalOR/bulk-block-short-deals?optionType=bulk_deals&from={from_date}&to={to_date}&csv=true"

    base_url = "https://www.nseindia.com"

    session = requests.Session()

    headers = {
        "User-Agent": "Mozilla/5.0",
        "Referer": "https://www.nseindia.com/"
    }

    # Step 1: Get cookies
    session.get(base_url, headers=headers, timeout=5)

    time.sleep(1)

    # Step 2: Fetch CSV
    response = session.get(url, headers=headers, timeout=10)

    if response.status_code != 200:
        raise Exception("Failed to fetch data")

    # Step 3: Read CSV
    df = pd.read_csv(StringIO(response.text))

    # Step 4: Clean column names
    df.columns = df.columns.str.strip()

    # Step 5: Rename columns
    df.rename(columns={
        "Quantity Traded": "Quantity",
        "Trade Price / Wght. Avg. Price": "Price",
        "Buy / Sell": "BuySell"
    }, inplace=True)

    # Step 6: Remove commas & convert
    df["Quantity"] = df["Quantity"].astype(str).str.replace(",", "")
    df["Price"] = df["Price"].astype(str).str.replace(",", "")

    df["Quantity"] = pd.to_numeric(df["Quantity"], errors="coerce")
    df["Price"] = pd.to_numeric(df["Price"], errors="coerce")

    return df


def calculate_net_stats(df):
    df["SignedQty"] = df["Quantity"]
    df.loc[df["BuySell"] == "SELL", "SignedQty"] *= -1

    df["SignedValue"] = df["Quantity"] * df["Price"]
    df.loc[df["BuySell"] == "SELL", "SignedValue"] *= -1

    grouped = df.groupby("Symbol").agg({
        "SignedQty": "sum",
        "SignedValue": "sum"
    })

    grouped["Avg Price"] = grouped["SignedValue"] / grouped["SignedQty"]
    grouped.rename(columns={"SignedQty": "Net Quantity"}, inplace=True)

    return grouped


# ================= RUN =================

if __name__ == "__main__":
    period = input("Choose period (1w / 1m / 3m / 1y): ").strip()

    try:
        df = get_bulk_deals(period)

        result = calculate_net_stats(df)

        # Convert to crores
        result["Value (Crores)"] = (result["SignedValue"] / 1e7).round(2)
        result["Avg Price"] = result["Avg Price"].round(2)

        # Sort by money flow
        result = result.sort_values("Value (Crores)", ascending=False)

        # Final columns
        result = result[["Net Quantity", "Avg Price", "Value (Crores)"]]

        print("\nFinal Result:")
        print(result)

        file_name = f"bulk_deal_analysis_{period}.csv"
        result.to_csv(file_name)

        print(f"\nSaved to {file_name}")

    except Exception as e:
        print("Error:", e)