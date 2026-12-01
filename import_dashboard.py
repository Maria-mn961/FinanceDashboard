
# import json
# from datetime import date
# from decimal import Decimal, InvalidOperation

# import pandas as pd
# import plotly.express as px
# import streamlit as st


# # ---------- CLEAN AMOUNT ----------

# def clean_amount(transaction):
#     # Existing database format: amount_cents
#     if "amount_cents" in transaction:
#         value = transaction["amount_cents"]

#         if type(value) is int and value > 0:
#             return value

#         if (
#             isinstance(value, str)
#             and value.strip().isdigit()
#             and int(value.strip()) > 0
#         ):
#             return int(value.strip())

#         return None

#     # Imported format: amount
#     value = transaction.get("amount")

#     if isinstance(value, bool) or value is None:
#         return None

#     text = str(value).strip().replace(" ", "")

#     if "," in text and "." in text:
#         if text.rfind(",") > text.rfind("."):
#             text = text.replace(".", "").replace(",", ".")
#         else:
#             text = text.replace(",", "")
#     else:
#         text = text.replace(",", ".")

#     try:
#         amount = Decimal(text)
#     except InvalidOperation:
#         return None

#     cents = amount * 100

#     if (
#         not amount.is_finite()
#         or amount <= 0
#         or cents != cents.to_integral_value()
#     ):
#         return None

#     return int(cents)


# # ---------- CATEGORIZE ----------

# def categorize_transaction(transaction, db):
#     categories = {
#         str(c["id"]): c["name"]
#         for c in db.get("categories", [])
#         if isinstance(c, dict)
#         and "id" in c
#         and "name" in c
#         and c.get("type") == "expense"
#     }

#     # Existing category ID takes priority
#     category_id = str(transaction.get("category_id"))

#     if category_id in categories:
#         return categories[category_id]

#     name = transaction.get(
#         "merchant_name",
#         transaction.get("merchant", "")
#     )

#     if not isinstance(name, str):
#         return "Други разходи"

#     name = " ".join(name.casefold().split())

#     # Known merchants
#     for merchant in db.get("merchants", []):
#         if not isinstance(merchant, dict):
#             continue

#         merchant_name = merchant.get("name", "")

#         if not isinstance(merchant_name, str):
#             continue

#         if (
#             merchant.get("type", "expense") == "expense"
#             and " ".join(merchant_name.casefold().split()) == name
#         ):
#             cid = str(merchant.get("default_category_id"))

#             if cid in categories:
#                 return categories[cid]

#     # Merchant keyword rules
#     for rule in db.get("merchant_category_rules", []):
#         if not isinstance(rule, dict):
#             continue

#         keyword = rule.get("keyword", "")

#         if not isinstance(keyword, str):
#             continue

#         cid = str(rule.get("category_id"))

#         if keyword.strip().casefold() in name and keyword.strip():
#             if cid in categories:
#                 return categories[cid]

#     return "Други разходи"


# # ---------- CLEAN AND CATEGORIZE PIPELINE ----------

# def clean_and_categorize_json(data, db):
#     # Accept a full database or a transaction array
#     if isinstance(data, dict):
#         transactions = data.get("transactions")
#     elif isinstance(data, list):
#         transactions = data
#     else:
#         raise ValueError("Невалиден JSON формат")

#     if not isinstance(transactions, list):
#         raise ValueError("Липсва списък transactions")

#     cleaned = []
#     rejected = []
#     seen = set()
#     skipped_income = 0

#     for index, transaction in enumerate(transactions):
#         if not isinstance(transaction, dict):
#             rejected.append((index + 1, "Невалиден запис"))
#             continue

#         transaction_type = transaction.get("type", "expense")

#         if transaction_type == "income":
#             skipped_income += 1
#             continue

#         if transaction_type != "expense":
#             rejected.append((index + 1, "Невалиден тип"))
#             continue

#         merchant = transaction.get(
#             "merchant_name",
#             transaction.get("merchant", "")
#         )

#         if not isinstance(merchant, str):
#             merchant = ""

#         merchant = " ".join(merchant.split())

#         amount_cents = clean_amount(transaction)

#         raw_date = transaction.get(
#             "transaction_date",
#             transaction.get("date")
#         )

#         try:
#             if not isinstance(raw_date, str):
#                 raise ValueError()

#             parsed_date = date.fromisoformat(raw_date.strip())
#         except ValueError:
#             parsed_date = None

#         if not merchant or amount_cents is None or parsed_date is None:
#             rejected.append(
#                 (index + 1, "Липсващи или невалидни данни")
#             )
#             continue

#         transaction_id = transaction.get("id")

#         if isinstance(transaction_id, (str, int)) and str(transaction_id).strip():
#             duplicate_key = ("id", str(transaction_id))
#         else:
#             duplicate_key = (
#                 "content",
#                 merchant.casefold(),
#                 amount_cents,
#                 parsed_date,
#                 "expense"
#             )

#         if duplicate_key in seen:
#             rejected.append(
#                 (index + 1, "Възможен дубликат")
#             )
#             continue

#         seen.add(duplicate_key)

#         cleaned.append({
#             "Дата": parsed_date,
#             "Търговец": merchant,
#             "Категория": categorize_transaction(
#                 transaction, db
#             ),
#             "Сума": amount_cents / 100
#         })

#     df = pd.DataFrame(
#         cleaned,
#         columns=["Дата", "Търговец", "Категория", "Сума"]
#     )

#     return df, rejected, skipped_income


# # ---------- STREAMLIT DASHBOARD ----------

# def render_json_dashboard(db):
#     st.header("📊 Анализ на JSON транзакции")

#     uploaded_file = st.file_uploader(
#         "Качи JSON файл с транзакции",
#         type=["json"],
#         key="json_transactions_upload"
#     )

#     if uploaded_file is None:
#         st.info("Избери JSON файл за анализ.")
#         return

#     try:
#         data = json.load(uploaded_file)

#         df, rejected, skipped_income = (
#             clean_and_categorize_json(data, db)
#         )

#     except (ValueError, json.JSONDecodeError, UnicodeError) as error:
#         st.error(f"Грешка при обработката: {error}")
#         return

#     st.caption(
#         f"Валидни разходи: {len(df)} | "
#         f"Отхвърлени: {len(rejected)} | "
#         f"Пропуснати приходи: {skipped_income}"
#     )

#     if rejected:
#         with st.expander("Отхвърлени записи"):
#             st.dataframe(
#                 pd.DataFrame(
#                     rejected,
#                     columns=["Запис №", "Причина"]
#                 ),
#                 hide_index=True
#             )

#     if df.empty:
#         st.warning("Няма валидни разходи за визуализация.")
#         return

#     # ---------- SIDEBAR FILTERS ----------

#     with st.sidebar:
#         st.subheader("Филтри на JSON анализа")

#         date_range = st.date_input(
#             "Избери период",
#             value=(df["Дата"].min(), df["Дата"].max()),
#             min_value=df["Дата"].min(),
#             max_value=df["Дата"].max(),
#             key="json_date_filter"
#         )

#         all_categories = sorted(
#             df["Категория"].unique().tolist()
#         )

#         selected_categories = st.multiselect(
#             "Избери категории",
#             options=all_categories,
#             default=all_categories,
#             key="json_category_filter"
#         )

#     filtered = df[
#         df["Категория"].isin(selected_categories)
#     ].copy()

#     if isinstance(date_range, (tuple, list)) and len(date_range) == 2:
#         start_date, end_date = date_range
#         filtered = filtered[
#             filtered["Дата"].between(start_date, end_date)
#         ]

#     if filtered.empty:
#         st.warning("Няма разходи за избраните филтри.")
#         return

#     # ---------- KPI CARDS ----------

#     total_spent = filtered["Сума"].sum()

#     category_totals = (
#         filtered.groupby("Категория")["Сума"]
#         .sum()
#         .sort_values(ascending=False)
#     )

#     biggest_category = category_totals.index[0]
#     transaction_count = len(filtered)

#     col1, col2, col3 = st.columns(3)

#     col1.metric("Общо разходи", f"{total_spent:,.2f} €")
#     col2.metric("Най-голяма категория", biggest_category)
#     col3.metric("Брой транзакции", transaction_count)

#     # ---------- BAR AND PIE CHARTS ----------

#     category_df = category_totals.reset_index()
#     category_df.columns = ["Категория", "Сума"]

#     fig_bar = px.bar(
#         category_df,
#         x="Категория",
#         y="Сума",
#         color="Категория",
#         title="Разходи по категории"
#     )

#     fig_pie = px.pie(
#         category_df,
#         names="Категория",
#         values="Сума",
#         title="Разпределение на разходите",
#         hole=0.35
#     )

#     left, right = st.columns(2)

#     with left:
#         st.plotly_chart(fig_bar, use_container_width=True)

#     with right:
#         st.plotly_chart(fig_pie, use_container_width=True)

#     # ---------- LINE CHART ----------

#     monthly = filtered.copy()
#     monthly["Месец"] = (
#         pd.to_datetime(monthly["Дата"]).dt.to_period("M")
#     )

#     monthly_totals = (
#         monthly.groupby("Месец")["Сума"]
#         .sum()
#         .sort_index()
#     )

#     months = pd.period_range(
#         monthly_totals.index.min(),
#         monthly_totals.index.max(),
#         freq="M"
#     )

#     monthly_totals = monthly_totals.reindex(
#         months,
#         fill_value=0
#     )

#     monthly_df = monthly_totals.reset_index()
#     monthly_df.columns = ["Месец", "Сума"]
#     monthly_df["Месец"] = (
#         monthly_df["Месец"].dt.to_timestamp()
#     )

#     fig_line = px.line(
#         monthly_df,
#         x="Месец",
#         y="Сума",
#         markers=True,
#         title="Разходи по месеци"
#     )

#     fig_line.update_xaxes(tickformat="%m/%Y")

#     st.plotly_chart(fig_line, use_container_width=True)

#     # ---------- TRANSACTION TABLE ----------

#     with st.expander("Виж обработените транзакции"):
#         st.dataframe(
#             filtered.sort_values("Дата", ascending=False),
#             hide_index=True,
#             use_container_width=True
#         )
