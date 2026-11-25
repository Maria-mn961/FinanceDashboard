
import json
import webbrowser
from pathlib import Path

import pandas as pd
import plotly.express as px
import plotly.io as pio


BASE_DIR = Path(__file__).resolve().parent
DATABASE_FILE = BASE_DIR / "finance_database.json"
OUTPUT_FILE = BASE_DIR / "finance_dashboard.html"


def load_data():
    with open(DATABASE_FILE, "r", encoding="utf-8") as file:
        database = json.load(file)

    transactions = database.get("transactions", [])
    categories = database.get("categories", [])

    category_names = {
        str(category["id"]): category["name"]
        for category in categories
    }

    records = []

    for transaction in transactions:
        if not isinstance(transaction, dict):
            continue

        if transaction.get("type") != "expense":
            continue

        try:
            amount_cents = transaction["amount_cents"]

            if isinstance(amount_cents, bool):
                continue

            amount_cents = int(amount_cents)

            if amount_cents <= 0:
                continue

            transaction_date = pd.to_datetime(
                transaction["transaction_date"],
                format="%Y-%m-%d",
                errors="raise"
            )

        except (ValueError, TypeError, KeyError):
            continue

        category_name = category_names.get(
            str(transaction.get("category_id")),
            "Други разходи"
        )

        records.append({
            "Category": category_name,
            "Amount": amount_cents / 100,
            "Date": transaction_date
        })

    return pd.DataFrame(
        records,
        columns=["Category", "Amount", "Date"]
    )


# 2. SPENDING BY CATEGORY - BAR CHART
def create_bar_chart(df):
    category_totals = (
        df.groupby("Category", as_index=False)["Amount"]
        .sum()
        .sort_values("Amount", ascending=False)
    )

    fig = px.bar(
        category_totals,
        x="Category",
        y="Amount",
        color="Category",
        title="Разходи по категории",
        labels={
            "Category": "Категория",
            "Amount": "Разходи (€)"
        },
        text_auto=".2f"
    )

    fig.update_layout(
        template="plotly_white",
        showlegend=False
    )

    return fig


# 3. SPENDING OVER TIME - LINE CHART
def create_line_chart(df):
    monthly = df.copy()

    monthly["Month"] = (
        monthly["Date"].dt.to_period("M")
    )

    monthly_totals = (
        monthly.groupby("Month")["Amount"]
        .sum()
        .sort_index()
    )

    # Include months without expenses
    all_months = pd.period_range(
        start=monthly_totals.index.min(),
        end=monthly_totals.index.max(),
        freq="M"
    )

    monthly_totals = monthly_totals.reindex(
        all_months,
        fill_value=0
    )

    monthly_df = monthly_totals.reset_index()
    monthly_df.columns = ["Month", "Amount"]

    monthly_df["Month"] = (
        monthly_df["Month"].dt.to_timestamp()
    )

    fig = px.line(
        monthly_df,
        x="Month",
        y="Amount",
        markers=True,
        title="Месечни разходи",
        labels={
            "Month": "Месец",
            "Amount": "Разходи (€)"
        }
    )

    fig.update_layout(
        template="plotly_white",
        xaxis=dict(tickformat="%m/%Y")
    )

    return fig


# 4. SPENDING DISTRIBUTION - PIE CHART
def create_pie_chart(df):
    category_totals = (
        df.groupby("Category", as_index=False)["Amount"]
        .sum()
    )

    fig = px.pie(
        category_totals,
        names="Category",
        values="Amount",
        title="Разпределение на разходите",
        hole=0.35
    )

    fig.update_traces(
        textinfo="percent+label"
    )

    fig.update_layout(template="plotly_white")

    return fig


# 5. CREATE DASHBOARD
def create_dashboard():
    df = load_data()

    if df.empty:
        print("Няма въведени разходи за този потребител.")
        return

    bar_chart = create_bar_chart(df)
    line_chart = create_line_chart(df)
    pie_chart = create_pie_chart(df)

    # Convert charts to HTML
    figures = [
        bar_chart,
        line_chart,
        pie_chart
    ]

    chart_html = []

    for index, fig in enumerate(figures):
        chart_html.append(
            pio.to_html(
                fig,
                full_html=False,
                include_plotlyjs=(
                    True if index == 0 else False
                )
            )
        )

    total_spending = df["Amount"].sum()

    html = f"""
    <!DOCTYPE html>
    <html lang="bg">
    <head>
        <meta charset="UTF-8">
        <title>Finance Dashboard</title>
        <style>
            body {{
                font-family: Arial, sans-serif;
                background: #f4f6fa;
                margin: 0;
                padding: 30px;
                color: #1e293b;
            }}

            .container {{
                max-width: 1100px;
                margin: auto;
            }}

            .card {{
                background: white;
                padding: 20px;
                margin-bottom: 25px;
                border-radius: 12px;
                box-shadow: 0 3px 12px #00000010;
            }}

            h1 {{
                margin-bottom: 10px;
            }}

            .total {{
                font-size: 28px;
                font-weight: bold;
                color: #0f766e;
            }}
        </style>
    </head>
    <body>
        <div class="container">
            <h1>Моите финанси</h1>

            <div class="card">
                <p>Общо разходи за отчетения период</p>
                <div class="total">
                    {total_spending:,.2f} €
                </div>
            </div>

            <div class="card">
                {chart_html[0]}
            </div>

            <div class="card">
                {chart_html[1]}
            </div>

            <div class="card">
                {chart_html[2]}
            </div>
        </div>
    </body>
    </html>
    """

    OUTPUT_FILE.write_text(html, encoding="utf-8")

    print("Dashboard created successfully!")
    print("Saved to:", OUTPUT_FILE)

    webbrowser.open(OUTPUT_FILE.as_uri())


# 6. RUN PROGRAM
if __name__ == "__main__":
    user_id = input("Въведи ID на потребителя: ").strip()

    if not user_id.isdigit() or int(user_id) <= 0:
        print("Невалиден потребителски ID.")
    else:
        create_dashboard(int(user_id))

if __name__ == "__main__":
    create_dashboard()