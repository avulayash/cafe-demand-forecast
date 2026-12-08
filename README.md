# Café usage forecast

## Power BI dashboard

Open `powerbi/Cafe Demand Forecast.pbip` in Power BI Desktop. Keep its report and semantic model folders together. The project embeds the forecast data, so it can open from a different folder or machine without a CSV path change. If visuals ask for data, select **Home → Refresh**.

- **Annual outlook** shows total forecast drinks, busiest month, planned staff-hours, and peak concurrent staff, with a monthly breakdown.
- **Weekly stock** filters the product forecast and buffered stock targets by week and drink.
- **Hourly staffing** compares busy hours by weekday and lists predicted demand and staffing by date and hour.

After regenerating the forecast CSVs, close the report and run `python build_powerbi.py` to update the embedded forecast before reopening and refreshing.

## Annual product and staffing plan

The generated `annual-plan/` covers **14 December 2026 through 13 December 2027**, starting on the next Monday after the project was run. December is partial at both ends. Source transactions cover **1 March 2024 through 23 March 2025**. The historical data comes from a vending machine and covers eight drinks. It contains no worker schedules, recipes, inventory balances, food sales, or evidence of current traffic. Treat the output as a public-data planning example. The project treats each row as one drink and dates with no recorded sales as zero-sales dates.

Data source: [Kaggle Coffee Sales by Yaroslav Isaienkov](https://www.kaggle.com/datasets/ihelon/coffee-sales), [CSV mirror](https://github.com/vinhabibi/E-COMMERCE-COFFEE-SALES-ANALYSIS/blob/main/Coffe_sales.csv).

| File | How to use it |
| --- | --- |
| `monthly_staffing.csv` | Compare monthly demand by drinks per day, staff-hours per day, peak simultaneous staff, and busiest date and hour. |
| `weekly_products.csv` | Check each drink’s expected units and buffered stock target. Weeks begin on Monday in the example. The last week is partial. |
| `hourly_staffing.csv` | Check daily peak times and coverage by hour. Times follow the source clock. |
| `hourly_products.csv` | Check forecast demand by date, hour and drink. Absent combinations have zero estimated demand. |
| `summary.txt` | Check coverage dates, staffing assumptions and the rolling weekly backtest. |

Generate the annual plan from this folder:

```powershell
python plan.py kaggle-coffee-sales.csv annual-plan --start 2026-12-14 --drinks-per-staff-hour 2 --minimum-staff 1 --stock-buffer 0.10
```

The forecast compares hourly weekday averages with a version that adjusts sales by product and month. The monthly adjustments are smoothed toward each product’s overall average. The model with less weekly product error in the chronological backtest is used for all reports. The source provides about one annual cycle, so month effects have limited historical support.

The demo assumes capacity of two drinks per staff-hour and one person minimum during the historical sales hours. Replace these example assumptions with measured throughput, opening hours and coverage rules before making a roster. `peak_staff_on_duty` is the highest hourly coverage in a month. It cannot determine total employees to hire, which also depends on shift lengths and availability. The stock target is a drink-unit estimate with a 10% buffer. Use recipes, serving sizes, current stock and supplier pack sizes to translate it into ingredient orders.

To forecast your own café, export one row per sold drink with `Date` in `YYYY-MM-DD` format, `hour_of_day` as an integer from 0 to 23, and `coffee_name` as the product label. Supply at least 12 weeks of history, ideally multiple years for the annual plan. Set `--start` to the first date you want to forecast, or omit it to start the day after the last recorded sale.

## Daily visit forecast

Predict daily customer visits for the next 1–14 days. The project runs on Python 3.10+ using the standard library.

## Run with sample data

From this folder, generate 140 days of synthetic café traffic and forecast the next seven days.

```powershell
python forecast.py sample sample_visits.csv
python forecast.py forecast sample_visits.csv predictions.csv --days 7
```

The output CSV contains `date` and `predicted_visits`. Forecast dates start the day after the last observation. The console prints each method’s mean absolute error in visits per day. Sample results demonstrate the workflow using simulated traffic.

## Forecast your café’s visits

Export one row per calendar day with these columns. Include at least 35 consecutive days and enter `0` for confirmed closures. Resolve missing counts before running the forecast.

```csv
date,visits
2026-11-01,138
2026-11-02,76
```

```powershell
python forecast.py forecast actual_visits.csv predictions.csv --days 14
```

Use customer or door counts as `visits`. If you use daily transaction counts, the forecast estimates transactions.

## How it works

The program compares two methods. The weekday average uses up to eight weeks of recent history. The baseline repeats the counts from the last observed week. A chronological backtest covers up to the last 28 observed days, using only records available before each forecast window. The program uses the method with lower error to produce the next forecast and favors the baseline on ties.

The backtest scores guide model selection. Measure performance on newly observed dates to assess how the selected method works in practice. Holiday closures, promotions, weather and one-off events are outside the model’s inputs.
