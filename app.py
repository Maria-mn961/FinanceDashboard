
import json
import os
import tempfile
from pathlib import Path
from datetime import date, datetime
from decimal import Decimal, InvalidOperation
from uuid import uuid4
# from import_dashboard import render_import_dashboard
import pandas as pd
import plotly.express as px
import streamlit as st


DB_FILE = Path(__file__).with_name("finance_database.json")


# ---------- DATABASE ----------

def load_database():
    if not DB_FILE.exists():
        raise FileNotFoundError(
            "Липсва finance_database.json"
        )

    with open(DB_FILE, "r", encoding="utf-8") as f:
        db = json.load(f)

    if not isinstance(db, dict):
        raise ValueError("Невалидна база данни")

    if not isinstance(db.get("transactions"), list):
        raise ValueError("Липсва списък transactions")

    if not isinstance(db.get("categories"), list):
        raise ValueError("Липсва списък categories")

    return db


def save_database(db):
    temp_name = None

    try:
        with tempfile.NamedTemporaryFile(
            "w",
            encoding="utf-8",
            dir=DB_FILE.parent,
            suffix=".tmp",
            delete=False
        ) as f:
            temp_name = f.name
            json.dump(db, f, ensure_ascii=False, indent=4)

        os.replace(temp_name, DB_FILE)

    finally:
        if temp_name and os.path.exists(temp_name):
            os.unlink(temp_name)


# ---------- FINANCIAL SUMMARY AND SAVINGS ----------

def initialize_finances(db):
    """
    Creates the summary only once.
    Existing transactions are counted during migration.
    """

    if "financial_summary" in db:
        return

    income = 0
    expenses = 0

    for transaction in db.get("transactions", []):
        if not isinstance(transaction, dict):
            continue

        amount = transaction.get("amount_cents")

        if type(amount) is not int or amount <= 0:
            continue

        if transaction.get("type") == "income":
            income += amount

        elif transaction.get("type") == "expense":
            expenses += amount

    db["financial_summary"] = {
        "income_cents": income,
        "expense_cents": expenses,
        "savings_cents": 0,
        "balance_cents": income - expenses
    }

    db.setdefault("savings_history", [])
    save_database(db)


def update_summary(db, transaction, reverse=False):
    """
    Updates summary when a transaction
    is added or deleted.
    """

    summary = db["financial_summary"]

    amount = transaction["amount_cents"]

    if type(amount) is not int or amount <= 0:
        raise ValueError("Invalid transaction amount")

    multiplier = -1 if reverse else 1

    if transaction["type"] == "income":
        summary["income_cents"] += amount * multiplier
        summary["balance_cents"] += amount * multiplier

    elif transaction["type"] == "expense":
        summary["expense_cents"] += amount * multiplier
        summary["balance_cents"] -= amount * multiplier

    else:
        raise ValueError("Invalid transaction type")



def add_transaction_record(db, transaction):
    """
    Adds a transaction and updates
    the financial summary.
    """

    if is_duplicate(transaction, db["transactions"]):
        raise ValueError("Възможна дублирана транзакция")

    update_summary(db, transaction)

    db["transactions"].append(transaction)

    save_database(db)



def delete_transaction_record(db, transaction_id):
    """
    Deletes a transaction and reverses its
    effect on the financial summary.
    """

    transaction = next(
        (
            t for t in db["transactions"]
            if str(t.get("id")) == str(transaction_id)
        ),
        None
    )

    if transaction is None:
        raise ValueError("Транзакцията не е намерена")

    update_summary(db, transaction, reverse=True)

    db["transactions"].remove(transaction)
    save_database(db)


def move_savings(db, amount, operation):
    """
    deposit: balance -> savings
    withdraw: savings -> balance
    """

    amount_cents = clean_amount(amount)
    summary = db["financial_summary"]

    if operation == "deposit":
        if amount_cents > summary["balance_cents"]:
            raise ValueError("Недостатъчен наличен баланс")

        summary["balance_cents"] -= amount_cents
        summary["savings_cents"] += amount_cents

    elif operation == "withdraw":
        if amount_cents > summary["savings_cents"]:
            raise ValueError("Недостатъчни спестявания")

        summary["savings_cents"] -= amount_cents
        summary["balance_cents"] += amount_cents

    else:
        raise ValueError("Невалидна операция")

    db.setdefault("savings_history", []).append({
        "id": str(uuid4()),
        "type": operation,
        "amount_cents": amount_cents,
        "date": datetime.now().isoformat()
    })

    save_database(db)


# ---------- INCOME AND EXPENSE ENTRIES ----------

def get_entries(db, transaction_type):
    """Return entries for income or expense."""

    entries = db.get("merchants", [])

    filtered = [
        entry
        for entry in entries
        if entry.get("type", "expense") == transaction_type
    ]

    return sorted(
        filtered,
        key=lambda entry: entry.get("name", "").casefold()
    )


def add_entry(db, name, transaction_type, category_id):
    """Add a new income source or expense merchant."""

    name = " ".join(name.strip().split())

    if not name:
        raise ValueError("Въведи име")

    if transaction_type not in ("income", "expense"):
        raise ValueError("Невалиден тип транзакция")

    # Check category
    category = next(
        (
            c for c in db.get("categories", [])
            if str(c.get("id")) == str(category_id)
            and c.get("type") == transaction_type
        ),
        None
    )

    if category is None:
        raise ValueError("Невалидна категория")

    # Check duplicates
    for entry in db.get("merchants", []):
        if (
            entry.get("name", "").casefold() == name.casefold()
            and entry.get("type", "expense") == transaction_type
        ):
            raise ValueError("Този запис вече съществува")

    # Generate ID
    existing_ids = [
        entry["id"]
        for entry in db.get("merchants", [])
        if type(entry.get("id")) is int
    ]

    new_id = max(existing_ids, default=0) + 1

    new_entry = {
        "id": new_id,
        "name": name,
        "type": transaction_type,
        "default_category_id": category["id"]
    }

    db.setdefault("merchants", []).append(new_entry)

    save_database(db)

    return new_entry


# ---------- CLEANING PIPELINE ----------

def clean_amount(value):
    if isinstance(value, bool):
        raise ValueError("Невалидна сума")

    text = str(value).strip().replace(" ", "")

    if "," in text and "." in text:
        raise ValueError(
            "Използвай само една десетична запетая или точка"
        )

    text = text.replace(",", ".")

    try:
        amount = Decimal(text)
    except InvalidOperation:
        raise ValueError("Въведи правилна сума")

    if not amount.is_finite() or amount <= 0:
        raise ValueError("Сумата трябва да е положителна")

    cents = amount * 100

    if cents != cents.to_integral_value():
        raise ValueError("Максимум 2 цифри след запетаята")

    return int(cents)



def categorize_merchant(name, db, transaction_type):
    categories = db.get("categories", [])
    merchants = db.get("merchants", [])
    rules = db.get("merchant_category_rules", [])

    def find_category(category_id, expected_type):
        for category in categories:
            if (
                str(category.get("id")) == str(category_id)
                and category.get("type") == expected_type
            ):
                return category.get("id")
        return None

    def default_category(category_name, expected_type):
        for category in categories:
            if (
                category.get("name") == category_name
                and category.get("type") == expected_type
            ):
                return category.get("id")
        return None

    if transaction_type == "income":
        return default_category("Други приходи", "income")

    normalized_name = " ".join(name.casefold().split())

    # 1. Search known merchants
    for merchant in merchants:
        merchant_name = merchant.get("name", "")

        if not isinstance(merchant_name, str):
            continue

        normalized_merchant = " ".join(
            merchant_name.casefold().split()
        )

        if normalized_name == normalized_merchant:
            category_id = find_category(
                merchant.get("default_category_id"),
                "expense"
            )

            if category_id is not None:
                return category_id

    # 2. Search keyword rules
    for rule in rules:
        keyword = rule.get("keyword", "")

        if not isinstance(keyword, str):
            continue

        keyword = keyword.casefold().strip()

        if keyword and keyword in normalized_name:
            category_id = find_category(
                rule.get("category_id"),
                "expense"
            )

            if category_id is not None:
                return category_id

    # 3. Unknown merchant
    return default_category("Други разходи", "expense")



def clean_and_categorize(raw, db):
    merchant = raw.get("merchant_name", "")

    if not isinstance(merchant, str):
        raise ValueError("Невалидно име")

    merchant = " ".join(merchant.split())

    if not merchant:
        raise ValueError("Въведи търговец или източник")

    transaction_type = raw.get("type")

    if transaction_type not in ("income", "expense"):
        raise ValueError("Невалиден тип транзакция")

    amount_cents = clean_amount(raw.get("amount"))

    transaction_date = raw.get("transaction_date")

    if isinstance(transaction_date, date):
        transaction_date = transaction_date.isoformat()

    if not isinstance(transaction_date, str):
        raise ValueError("Невалидна дата")

    try:
        transaction_date = date.fromisoformat(
            transaction_date
        ).isoformat()
    except ValueError:
        raise ValueError("Невалидна дата")

    category_id = categorize_merchant(
        merchant, db, transaction_type
    )

    return {
        "id": str(uuid4()),
        "merchant_name": merchant,
        "type": transaction_type,
        "amount_cents": amount_cents,
        "category_id": category_id,
        "transaction_date": transaction_date,
        "description": str(raw.get("description") or "").strip(),
        "created_at": datetime.now().isoformat()
    }


def is_duplicate(new, transactions):
    for old in transactions:
        if not isinstance(old, dict):
            continue

        try:
            same_amount = (
                int(old.get("amount_cents"))
                == new["amount_cents"]
            )
        except (TypeError, ValueError):
            same_amount = False

        if (
            str(old.get("merchant_name", "")).casefold().strip()
            == new["merchant_name"].casefold()
            and same_amount
            and old.get("type") == new["type"]
            and old.get("transaction_date")
            == new["transaction_date"]
        ):
            return True

    return False


# ---------- STATISTICS ----------

def get_dataframe(db):
    category_names = {
        str(c["id"]): c["name"]
        for c in db["categories"]
    }

    records = []

    for t in db["transactions"]:
        if not isinstance(t, dict):
            continue

        try:
            cents = t["amount_cents"]

            if isinstance(cents, bool):
                continue

            cents = int(cents)

            if cents <= 0:
                continue

            transaction_date = pd.to_datetime(
                t["transaction_date"],
                format="%Y-%m-%d",
                errors="raise"
            )

            if t.get("type") not in ("income", "expense"):
                continue

            records.append({
                "ID": t.get("id"),
                "Дата": transaction_date,
                "Търговец": t.get("merchant_name", ""),
                "Тип": t["type"],
                "Сума": cents / 100,
                "Категория": category_names.get(
                    str(t.get("category_id")),
                    "Други"
                )
            })

        except (ValueError, TypeError, KeyError):
            continue

    return pd.DataFrame(
        records,
        columns=[
            "ID", "Дата", "Търговец",
            "Тип", "Сума", "Категория"
        ]
    )


# ---------- STREAMLIT UI ----------

st.set_page_config(
    page_title="Finance Dashboard",
    page_icon="💰",
    layout="wide"
)

st.title("💰 Моят финансов Dashboard")
st.caption("Управление на приходи, разходи и статистика")

try:
    db = load_database()
    initialize_finances(db)
except (OSError, ValueError, json.JSONDecodeError) as error:
    st.error(str(error))
    st.stop()


# ---------- MERCHANT MANAGEMENT ----------

def add_merchant(db, name, category_id):
    name = " ".join(name.strip().split())

    if not name:
        raise ValueError("Въведи име на търговец")

    # Check duplicate merchants
    for merchant in db.get("merchants", []):
        if merchant.get("name", "").casefold() == name.casefold():
            raise ValueError("Този търговец вече съществува")

    # Validate category
    valid_category = any(
        str(c.get("id")) == str(category_id)
        and c.get("type") == "expense"
        for c in db["categories"]
    )

    if not valid_category:
        raise ValueError("Невалидна категория")

    # Generate merchant ID
    existing_ids = [
        m["id"]
        for m in db.get("merchants", [])
        if isinstance(m.get("id"), int)
    ]

    new_id = max(existing_ids, default=0) + 1

    new_merchant = {
        "id": new_id,
        "name": name,
        "default_category_id": category_id
    }

    db.setdefault("merchants", []).append(new_merchant)

    save_database(db)

    return new_merchant



# ---------- ADD TRANSACTION ----------

st.subheader("Добавяне на транзакция")

transaction_type = st.radio(
    "Тип транзакция",
    ["expense", "income"],
    format_func=lambda x: (
        "Разход" if x == "expense" else "Приход"
    ),
    horizontal=True
)

entries = get_entries(db, transaction_type)

with st.expander(" Добави нов източник / получател"):
    categories = [
        c for c in db["categories"]
        if c["type"] == transaction_type
    ]

    with st.form("new_entry_form"):
        new_name = st.text_input("Име")

        category_ids = [c["id"] for c in categories]

        chosen_category_id = st.selectbox(
            "Категория",
            category_ids,
            format_func=lambda cid: next(
                c["name"] for c in categories
                if c["id"] == cid
            )
        ) if category_ids else None

        create = st.form_submit_button("Добави")

    if create:
        try:
            add_entry(
                db,
                new_name,
                transaction_type,
                chosen_category_id
            )
            st.rerun()
        except ValueError as error:
            st.error(str(error))


# Refresh the available entries
entries = get_entries(db, transaction_type)

entry_ids = [m["id"] for m in entries]
entry_map = {str(m["id"]): m for m in entries}

with st.form("transaction_form"):
    chosen_id = st.selectbox(
        "Източник / Получател",
        options=[str(i) for i in entry_ids],
        format_func=lambda value: entry_map[value]["name"],
        index=None,
        placeholder="Избери запис"
    )

    amount = st.text_input("Сума (€)")
    transaction_date = st.date_input(
        "Дата", value=date.today()
    )
    description = st.text_area("Описание")

    submit = st.form_submit_button(
        "Запази транзакция",
        type="primary"
    )

if submit:
    try:
        if chosen_id is None:
            raise ValueError("Избери източник или получател")

        entry = entry_map[chosen_id]

        raw = {
            "merchant_name": entry["name"],
            "type": transaction_type,
            "amount": amount,
            "transaction_date": transaction_date,
            "description": description
        }

        transaction = clean_and_categorize(raw, db)

        transaction["merchant_id"] = entry["id"]
        transaction["category_id"] = (
            entry["default_category_id"]
        )

        if is_duplicate(transaction, db["transactions"]):
            st.warning("Възможна дублирана транзакция")
        else:
            add_transaction_record(db, transaction)
            st.rerun()

    except ValueError as error:
        st.error(str(error))


# ---------- DASHBOARD ----------

df = get_dataframe(db)

# ---------- SIDEBAR FILTERS ----------

with st.sidebar:
    st.header("Филтри")

    if not df.empty:

        # Date range filter
        min_date = df["Дата"].min().date()
        max_date = df["Дата"].max().date()

        date_range = st.date_input(
            "Избери период",
            value=(min_date, max_date),
            min_value=min_date,
            max_value=max_date
        )

        # Category filter
        categories = sorted(
            df["Категория"].dropna().unique().tolist()
        )

        selected_categories = st.multiselect(
            "Избери категории",
            options=categories,
            default=categories
        )

        # Apply category filter
        df = df[
            df["Категория"].isin(selected_categories)
        ]

        # Apply date filter
        if len(date_range) == 2:
            start_date, end_date = date_range

            df = df[
                df["Дата"].dt.date.between(
                    start_date, end_date
                )
            ]

if df.empty:
    st.info(
        "Все още няма транзакции. "
        "Добави първата си транзакция от формата."
    )
    
#-----------------------------------------

# ---------- FINANCIAL OVERVIEW ----------

st.divider()
st.subheader("Финансов преглед")

summary = db["financial_summary"]

income = summary["income_cents"] / 100
expenses = summary["expense_cents"] / 100
balance = summary["balance_cents"] / 100
savings = summary["savings_cents"] / 100

col1, col2, col3, col4 = st.columns(4)

col1.metric(
    "Приходи",
    f"{income:,.2f} €"
)

col2.metric(
    "Разходи",
    f"{expenses:,.2f} €"
)

col3.metric(
    "Баланс",
    f"{balance:,.2f} €"
)

col4.metric(
    "Спестявания",
    f"{savings:,.2f} €"
)

st.caption(
    f"Общо средства: {balance + savings:,.2f} €"
)


# ---------- SAVINGS MANAGEMENT ----------

st.subheader("Управление на спестявания")

with st.form("savings_form", clear_on_submit=True):

    operation = st.radio(
        "Операция",
        ["deposit", "withdraw"],
        format_func=lambda x: (
            "Добави към спестявания"
            if x == "deposit"
            else "Изтегли от спестявания"
        ),
        horizontal=True
    )

    amount = st.text_input(
        "Сума (€)",
        placeholder="Например 50.00"
    )

    submitted_savings = st.form_submit_button(
        "Потвърди операцията",
        type="primary"
    )

if submitted_savings:
    try:
        move_savings(db, amount, operation)

        st.success("Операцията е успешна!")
        st.rerun()

    except ValueError as error:
        st.error(str(error))


# ---------- SAVINGS HISTORY ----------

with st.expander("История на спестяванията"):

    history = db.get("savings_history", [])

    if history:
        rows = []

        for record in reversed(history):
            rows.append({
                "Дата": record["date"][:10],
                "Операция": (
                    "Добавяне"
                    if record["type"] == "deposit"
                    else "Теглене"
                ),
                "Сума (€)": record["amount_cents"] / 100
            })

        st.dataframe(
            pd.DataFrame(rows),
            hide_index=True,
            width="stretch"
        )

    else:
        st.info("Все още няма операции със спестявания.")

# with st.expander("📂 Качване и анализ на JSON файл"):
#     render_import_dashboard(db)

# ---------- CHARTS ----------

expenses_df = df[df["Тип"] == "expense"].copy()

if not expenses_df.empty:

    st.divider()
    st.subheader("Статистика на разходите")

    category_totals = (
        expenses_df.groupby(
            "Категория", as_index=False
        )["Сума"].sum()
    )

    # 1. BAR CHART
    fig_bar = px.bar(
        category_totals,
        x="Категория",
        y="Сума",
        color="Категория",
        title="Разходи по категории"
    )


    left, right = st.columns(2)

    with left:
        st.plotly_chart(
            fig_bar,
            use_container_width=True
        )

    # 3. MONTHLY LINE CHART
    expenses_df["Месец"] = (
        expenses_df["Дата"].dt.to_period("M")
    )

    monthly = (
        expenses_df.groupby("Месец")["Сума"]
        .sum()
        .sort_index()
    )

    all_months = pd.period_range(
        monthly.index.min(),
        monthly.index.max(),
        freq="M"
    )

    monthly = monthly.reindex(
        all_months, fill_value=0
    )

    monthly_df = monthly.reset_index()
    monthly_df.columns = ["Месец", "Сума"]

    monthly_df["Месец"] = (
        monthly_df["Месец"].dt.to_timestamp()
    )

    fig_line = px.line(
        monthly_df,
        x="Месец",
        y="Сума",
        markers=True,
        title="Разходи по месеци"
    )

    fig_line.update_xaxes(tickformat="%m/%Y")

    st.plotly_chart(
        fig_line,
        use_container_width=True
    )


# ---------- TRANSACTION HISTORY ----------

st.divider()
st.subheader("История на транзакциите")

display_df = df.copy()
display_df["Дата"] = (
    display_df["Дата"].dt.strftime("%Y-%m-%d")
)

st.dataframe(
    display_df[
        ["Дата", "Търговец", "Тип", "Сума", "Категория"]
    ].sort_values("Дата", ascending=False),
    use_container_width=True,
    hide_index=True
)


# ---------- DELETE TRANSACTION ----------

st.subheader("Изтриване на транзакция")

options = {
    str(row["ID"]): (
        f"{row['Дата']} | {row['Търговец']} "
        f"| {row['Сума']:.2f} €"
    )
    for _, row in display_df.iterrows()
    if row["ID"] is not None
}

if options:
    selected_id = st.selectbox(
        "Избери транзакция",
        list(options),
        format_func=lambda x: options[x]
    )

    confirm = st.checkbox(
        "Потвърждавам изтриването"
    )

    if st.button(
        "🗑️ Изтрий",
        disabled=not confirm
    ):
        try:
            delete_transaction_record(db, selected_id)
            st.rerun()
        except ValueError as error:
            st.error(str(error))


def get_entries(db, transaction_type):
    return sorted(
        [
            m for m in db.get("merchants", [])
            if m.get("type", "expense") == transaction_type
        ],
        key=lambda m: m["name"].casefold()
    )


def add_entry(db, name, transaction_type, category_id):
    name = " ".join(name.strip().split())

    if not name:
        raise ValueError("Въведи име")

    if transaction_type not in ("income", "expense"):
        raise ValueError("Невалиден тип")

    category = next(
        (
            c for c in db["categories"]
            if str(c["id"]) == str(category_id)
            and c["type"] == transaction_type
        ),
        None
    )

    if category is None:
        raise ValueError("Невалидна категория")

    for entry in db.get("merchants", []):
        if (
            entry.get("name", "").casefold() == name.casefold()
            and entry.get("type", "expense") == transaction_type
        ):
            raise ValueError("Този запис вече съществува")

    existing_ids = [
        m["id"] for m in db.get("merchants", [])
        if type(m.get("id")) is int
    ]

    new_entry = {
        "id": max(existing_ids, default=0) + 1,
        "name": name,
        "type": transaction_type,
        "default_category_id": category["id"]
    }

    db.setdefault("merchants", []).append(new_entry)
    save_database(db)

    return new_entry
