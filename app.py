import streamlit as st
import requests
import pandas as pd
from io import StringIO
import time
from datetime import datetime, timedelta
import matplotlib.pyplot as plt


# ================= DATE RANGE =================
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
        raise ValueError("Invalid period")

    return start.strftime("%d-%m-%Y"), today.strftime("%d-%m-%Y")


# ================= FETCH DATA =================
@st.cache_data
def get_bulk_deals(period):
    from_date, to_date = get_date_range(period)

    url = f"https://www.nseindia.com/api/historicalOR/bulk-block-short-deals?optionType=bulk_deals&from={from_date}&to={to_date}&csv=true"

    session = requests.Session()
    headers = {
        "User-Agent": "Mozilla/5.0",
        "Referer": "https://www.nseindia.com/"
    }

    session.get("https://www.nseindia.com", headers=headers)
    time.sleep(1)

    response = session.get(url, headers=headers)

    # ❗ Safety check (NSE sometimes blocks)
    if "Date" not in response.text:
        raise Exception("NSE blocked request or returned invalid data")

    # ✅ Better CSV parsing
    df = pd.read_csv(StringIO(response.text), sep=None, engine="python")

    # ✅ Clean + normalize column names
    # 🔥 Clean column names properly (handles BOM + quotes + spaces)
    df.columns = (
        df.columns
        .str.replace('ï»¿', '', regex=False)  # remove BOM
        .str.replace('"', '', regex=False)  # remove quotes
        .str.strip()
        .str.lower()
    )

    # ✅ Rename safely (case-insensitive)
    df.rename(columns={
        "date": "Date",
        "symbol": "Symbol",
        "quantity traded": "Quantity",
        "trade price / wght. avg. price": "Price",
        "buy / sell": "BuySell"
    }, inplace=True)

    # ❗ Debug (optional – remove later)
    # st.write(df.columns.tolist())

    # ✅ Ensure required columns exist
    required_cols = ["Date", "Symbol", "Quantity", "Price", "BuySell"]
    for col in required_cols:
        if col not in df.columns:
            raise Exception(f"Missing column: {col} | Found: {df.columns.tolist()}")

    # ✅ Clean numbers (remove commas)
    df["Quantity"] = df["Quantity"].astype(str).str.replace(",", "")
    df["Price"] = df["Price"].astype(str).str.replace(",", "")

    df["Quantity"] = pd.to_numeric(df["Quantity"], errors="coerce")
    df["Price"] = pd.to_numeric(df["Price"], errors="coerce")

    # ✅ Robust date parsing (no fixed format)
    df["Date"] = pd.to_datetime(df["Date"], errors="coerce")

    return df


# ================= CALCULATIONS =================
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

    grouped["Value (Crores)"] = (grouped["SignedValue"] / 1e7).round(2)
    grouped["Avg Price"] = grouped["Avg Price"].round(2)

    grouped = grouped.sort_values("Value (Crores)", ascending=False)

    return grouped


# ================= TREND =================
def get_stock_trend(df, symbol):
    temp = df[df["Symbol"] == symbol].copy()

    temp["SignedValue"] = temp["Quantity"] * temp["Price"]
    temp.loc[temp["BuySell"] == "SELL", "SignedValue"] *= -1

    trend = temp.groupby("Date")["SignedValue"].sum().cumsum() / 1e7  # cumulative crores

    return trend


# ================= UI =================

st.title("📊 Bulk Deal Smart Dashboard")

period = st.selectbox("Select Period", ["1w", "1m", "3m", "1y"])

df = get_bulk_deals(period)

result = calculate_net_stats(df)

st.subheader("📈 Net Bulk Deal Flow")
# st.dataframe(result)

# ================= STOCK SELECT =================
stock_list = result.index.tolist()

# selected_stock = st.selectbox("Select Stock", stock_list)
event = st.dataframe(
    result,
    use_container_width=True,
    on_select="rerun",
    selection_mode="single-row"
)

selected_stock = None

if event.selection.rows:
    selected_stock = result.index[event.selection.rows[0]]

# ================= CHART =================
if selected_stock:
    trend = get_stock_trend(df, selected_stock)

    st.subheader(f"📉 Trend for {selected_stock}")

    fig, ax = plt.subplots()
    ax.plot(trend.index, trend.values)
    ax.set_xlabel("Date")
    ax.set_ylabel("Cumulative Flow (Crores)")
    ax.set_title(f"{selected_stock} Money Flow Trend")

    st.pyplot(fig)