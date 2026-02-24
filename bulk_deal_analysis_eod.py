import requests
import pandas as pd
from io import StringIO
import time


def get_bulk_deals():
    url = "https://nsearchives.nseindia.com/content/equities/bulk.csv"
    base_url = "https://www.nseindia.com"

    session = requests.Session()

    headers = {
        "User-Agent": "Mozilla/5.0",
        "Referer": "https://www.nseindia.com/"
    }

    # Step 1: Get cookies
    session.get(base_url, headers=headers, timeout=5)

    # Step 2: Delay (important)
    time.sleep(1)

    # Step 3: Fetch CSV
    response = session.get(url, headers=headers, timeout=10)

    if response.status_code != 200:
        raise Exception("Failed to fetch data")

    # Step 4: Read CSV (auto-detect separator)
    df = pd.read_csv(StringIO(response.text), sep=None, engine="python")

    # Step 5: Clean column names
    df.columns = df.columns.str.strip()

    print("Columns:", df.columns.tolist())  # debug (optional)

    # Step 6: Auto-detect required columns
    quantity_col = [col for col in df.columns if "Quantity" in col][0]
    price_col = [col for col in df.columns if "Price" in col][0]

    df.rename(columns={
        quantity_col: "Quantity",
        price_col: "Price"
    }, inplace=True)

    # Step 7: Convert types
    df["Quantity"] = pd.to_numeric(df["Quantity"], errors="coerce")
    df["Price"] = pd.to_numeric(df["Price"], errors="coerce")

    return df


def calculate_net_stats(df):
    # Signed Quantity
    df["SignedQty"] = df["Quantity"]
    df.loc[df["Buy/Sell"] == "SELL", "SignedQty"] *= -1

    # Signed Value
    df["SignedValue"] = df["Quantity"] * df["Price"]
    df.loc[df["Buy/Sell"] == "SELL", "SignedValue"] *= -1

    # Group by Symbol
    grouped = df.groupby("Symbol").agg({
        "SignedQty": "sum",
        "SignedValue": "sum"
    })

    # Calculate Avg Price (weighted)
    grouped["Avg Price"] = grouped["SignedValue"] / grouped["SignedQty"]

    # Rename column
    grouped.rename(columns={"SignedQty": "Net Quantity"}, inplace=True)

    # Sort
    grouped = grouped.sort_values("Net Quantity", ascending=False)

    return grouped


# ================= RUN =================

try:
    df = get_bulk_deals()

    result = calculate_net_stats(df)

    # Convert to crores + rounding
    result["Value (Crores)"] = (result["SignedValue"] / 1e7).round(2)
    result["Avg Price"] = result["Avg Price"].round(2)

    # Sort by money flow (better than quantity)
    result = result.sort_values("Value (Crores)", ascending=False)

    # Keep only required columns
    result = result[["Net Quantity", "Avg Price", "Value (Crores)"]]

    print("\nFinal Result:")
    print(result)

    # Save
    result.to_csv("bulk_deal_analysis.csv")

    print("\nSaved to bulk_deal_analysis.csv")

except Exception as e:
    print("Error:", e)
