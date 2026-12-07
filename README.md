# Profitability Decision Support App

An interactive Streamlit app for management. Upload an e-commerce order export (CSV) to see what drives contribution profit, test what-if scenarios and find the change needed to hit a profit or margin target.

The app does not depend on any particular file. It works with any CSV in the same column format, whatever the filename or date range.

## Features
- **Upload and validation**: shows a clear error for missing columns or bad files, and reports data-quality fixes (city-name variants, invalid rows, duplicates).
- **Overview**: KPIs, a waterfall from gross sales to contribution profit, and the daily trend.
- **Profit drivers**: profit and margin by discount band, category, product, city, channel and campaign, plus return reasons and late vs on-time delivery.
- **Management Insights**: findings generated from the selected data.
- **What-if analysis**: discount cap (optionally by campaign, with assumed volume loss), returns prevented, and delivery and product cost cuts. It compares the scenario with historical results and breaks the change down by lever, including their interaction.
- **Goal seek**: the smallest change in one lever that reaches a target profit or margin. It says whether a target is unattainable within the limit or simply wasn't found.
- **Filters**: date range, category, product, city, channel and campaign. Every page updates.

## Required columns
`Order_ID, Order_Date, City, Category, Product, Sales_Channel, Campaign, Units, Discount_Pct, Gross_Sales_INR, Net_Sales_INR, Unit_Cost_INR, Delivery_Cost_INR, Return_Handling_Cost_INR, Returned`

Optional: `Order_Hour, List_Price_INR, Delivery_Distance_km, Promised_Delivery_Hours, Actual_Delivery_Hours, Return_Reason, Customer_Rating, Contribution_Profit_INR`

## Profit definitions
- Realised revenue = net sales of orders that were not returned
- Contribution profit = realised revenue − product cost − delivery cost − return-handling cost. Returned goods are treated as written off, matching the source system's `Contribution_Profit_INR`.
- Profit margin = contribution profit ÷ realised revenue

## Run locally
Requires Python 3.11–3.13.

```bash
python3 -m venv .venv
.venv/bin/python -m pip install -r requirements.txt      # Windows: .venv\Scripts\python.exe -m pip install -r requirements.txt
.venv/bin/python -m streamlit run app.py
```
Then open http://localhost:8501 and upload a CSV.

On macOS you can instead double-click `run_app.command`. It finds Python 3.11–3.13, creates `.venv`, installs the requirements and opens the app.

## Deploy (Streamlit Community Cloud)
1. Push this repository to GitHub. The dataset is excluded by `.gitignore`.
2. Go to https://share.streamlit.io → **Create app** → choose the repository and the `main` branch, and set the main file to `app.py`.
3. Under **Advanced settings**, choose Python 3.13 (or the version used locally).
4. Click **Deploy**. Changes pushed to `main` redeploy automatically.

## Privacy
Uploaded files are processed in server memory for the user's session only. They are not written to disk, logged, cached across sessions or sent anywhere. Do not upload confidential or personal data to the public deployment.
