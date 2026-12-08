"""Forecast one year of café product demand and hourly staffing coverage."""

import argparse
import csv
from collections import Counter, defaultdict
from datetime import date, timedelta
from math import ceil, isfinite
from pathlib import Path

from forecast import DAY, write_csv


def read_sales(path):
    daily = defaultdict(Counter)
    with path.open(newline="", encoding="utf-8-sig") as file:
        reader = csv.DictReader(file)
        if not {"Date", "hour_of_day", "coffee_name"}.issubset(reader.fieldnames or []):
            raise ValueError("Expected Date, hour_of_day and coffee_name columns")
        for row in reader:
            try:
                day = date.fromisoformat(row["Date"].strip()[:10])
                hour = int(row["hour_of_day"])
                product = row["coffee_name"].strip()
                if not product or not 0 <= hour < 24:
                    raise ValueError
            except (ValueError, AttributeError, TypeError) as error:
                raise ValueError(f"Invalid sale on CSV line {reader.line_num}") from error
            daily[day][hour, product] += 1
    if not daily or (max(daily) - min(daily)).days < 83:
        raise ValueError("Provide at least 12 weeks of dated sales")
    first, last = min(daily), max(daily)
    dates = (first + offset * DAY for offset in range((last - first).days + 1))
    return [(day, daily[day]) for day in dates]


def fit(history, seasonal):
    weekday_sales = defaultdict(Counter)
    month_sales = defaultdict(Counter)
    weekday_days = Counter()
    month_days = Counter()
    products = Counter()
    for day, sales in history:
        weekday = day.weekday()
        weekday_days[weekday] += 1
        month_days[day.month] += 1
        weekday_sales[weekday].update(sales)
        for (_, product), count in sales.items():
            month_sales[day.month][product] += count
            products[product] += count

    def predict(day):
        weekday = day.weekday()
        for (hour, product), count in weekday_sales[weekday].items():
            factor = 1.0
            if seasonal:
                overall = products[product] / len(history)
                # Shrink sparse month averages toward the overall product rate.
                adjusted = (month_sales[day.month][product] + 28 * overall) / (month_days[day.month] + 28)
                factor = adjusted / overall
            yield hour, product, count / weekday_days[weekday] * factor

    return predict


def backtest(history):
    errors = {False: 0.0, True: 0.0}
    first = max(56, len(history) - 56)
    weeks = 0
    for cutoff in range(first, len(history) - 6, 7):
        actual = Counter()
        dates = history[cutoff : cutoff + 7]
        for _, sales in dates:
            for (_, product), count in sales.items():
                actual[product] += count
        for seasonal in errors:
            predict = fit(history[:cutoff], seasonal)
            expected = Counter()
            for day, _ in dates:
                for _, product, units in predict(day):
                    expected[product] += units
            errors[seasonal] += sum(abs(actual[p] - expected[p]) for p in actual.keys() | expected.keys())
        weeks += 1
    return weeks, {seasonal: error / weeks for seasonal, error in errors.items()}


def produce_plan(history, start, output, capacity, minimum, buffer):
    weeks, errors = backtest(history)
    seasonal = errors[True] < errors[False]
    predict = fit(history, seasonal)
    end = start.replace(year=start.year + 1, day=28 if (start.month, start.day) == (2, 29) else start.day)
    weekly = defaultdict(Counter)
    monthly = defaultdict(lambda: {"volume": 0.0, "hours": 0, "peak_staff": 0, "peak": 0.0, "days": 0})
    hourly_rows = []
    product_rows = []
    observed_hours = sorted({hour for _, sales in history for hour, _ in sales})
    for offset in range((end - start).days):
        day = start + offset * DAY
        week = start + (offset // 7) * timedelta(days=7)
        hourly = Counter()
        for hour, product, units in predict(day):
            weekly[week][product] += units
            hourly[hour] += units
            product_rows.append((day, f"{hour:02}:00", product, round(units, 3)))
        month = monthly[day.strftime("%Y-%m")]
        month["days"] += 1
        peak_hour = max(observed_hours, key=lambda hour: hourly[hour])
        for hour in observed_hours:
            volume = hourly[hour]
            staff = max(minimum, ceil(volume / capacity))
            month["volume"] += volume
            month["hours"] += staff
            month["peak_staff"] = max(month["peak_staff"], staff)
            if volume > month["peak"]:
                month.update(peak=volume, peak_day=day, peak_hour=f"{hour:02}:00")
            hourly_rows.append((day, day.strftime("%A"), f"{hour:02}:00", round(volume, 2), staff, hour == peak_hour))

    output.mkdir(parents=True, exist_ok=True)
    write_csv(output / "weekly_products.csv", ("week_start", "week_end", "product", "forecast_units", "stock_target_units"), (
        (week, min(week + 6 * DAY, end - DAY), product, round(units, 2), ceil(units * (1 + buffer)))
        for week, products in weekly.items() for product, units in products.most_common()))
    busiest = sorted(monthly, key=lambda month: -monthly[month]["volume"] / monthly[month]["days"])
    write_csv(output / "monthly_staffing.csv", ("month", "days_covered", "forecast_drinks", "drinks_per_day", "staff_hours", "staff_hours_per_day", "peak_staff_on_duty", "peak_date", "peak_hour", "peak_drinks_per_hour", "demand_rank"), (
        (label, m["days"], round(m["volume"], 1), round(m["volume"] / m["days"], 2), m["hours"], round(m["hours"] / m["days"], 2), m["peak_staff"], m.get("peak_day", ""), m.get("peak_hour", ""), round(m["peak"], 2), busiest.index(label) + 1)
        for label, m in monthly.items()))
    write_csv(output / "hourly_staffing.csv", ("date", "weekday", "hour_start", "forecast_drinks", "staff_on_duty", "daily_peak"), hourly_rows)
    write_csv(output / "hourly_products.csv", ("date", "hour_start", "product", "forecast_units"), product_rows)
    summary = (
        f"Training: {history[0][0]} to {history[-1][0]}\n"
        f"Forecast: {start} to {end - DAY}\n"
        f"Selected model: {'weekday with monthly adjustment' if seasonal else 'weekday average'}\n"
        f"Backtest: {weeks} weeks, mean weekly absolute error summed across products\n"
        f"Weekday average: {errors[False]:.2f} units; monthly adjustment: {errors[True]:.2f} units\n"
        f"Staffing: {capacity:g} drinks per staff-hour, minimum {minimum} on duty\n"
        f"Stock buffer: {buffer:.0%}\n"
        f"Busiest forecast month by drinks per day: {busiest[0]}\n"
    )
    (output / "summary.txt").write_text(summary, encoding="utf-8")
    print(summary, end="")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("input", type=Path)
    parser.add_argument("output", type=Path)
    parser.add_argument("--start", type=date.fromisoformat, help="First forecast date (default: day after the last sale date)")
    parser.add_argument("--drinks-per-staff-hour", type=float, default=2)
    parser.add_argument("--minimum-staff", type=int, default=1)
    parser.add_argument("--stock-buffer", type=float, default=0.10)
    args = parser.parse_args()
    if (not isfinite(args.drinks_per_staff_hour) or args.drinks_per_staff_hour <= 0
            or not isfinite(args.stock_buffer) or args.stock_buffer < 0 or args.minimum_staff < 0):
        parser.error("Use positive staff capacity and nonnegative minimum staffing and stock buffer")
    try:
        history = read_sales(args.input)
        start = args.start or history[-1][0] + DAY
        if start <= history[-1][0]:
            raise ValueError("Forecast start must be after the last sale date")
        produce_plan(history, start, args.output, args.drinks_per_staff_hour, args.minimum_staff, args.stock_buffer)
    except (OSError, ValueError, OverflowError, csv.Error) as error:
        parser.error(str(error))


if __name__ == "__main__":
    main()
