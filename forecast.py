"""Forecast daily café visits from a complete daily history."""

import argparse
import csv
from datetime import date, timedelta
from pathlib import Path
from random import Random
from statistics import mean

DAY = timedelta(days=1)
HISTORY_DAYS = 56
MIN_TRAIN_DAYS = 28


def read_history(path):
    history = {}
    with path.open(newline="", encoding="utf-8-sig") as file:
        reader = csv.DictReader(file)
        if not {"date", "visits"}.issubset(reader.fieldnames or []):
            raise ValueError("CSV requires date and visits columns")
        for row in reader:
            try:
                day = date.fromisoformat(row["date"])
                visits = int(row["visits"])
            except (ValueError, TypeError) as error:
                raise ValueError(f"Invalid date or visit count on line {reader.line_num}") from error
            if visits < 0 or day in history:
                raise ValueError(f"Negative visit count or duplicate date for {day}")
            history[day] = visits

    records = sorted(history.items())
    if len(records) < MIN_TRAIN_DAYS + 7:
        raise ValueError("Provide at least 35 consecutive daily records")
    for previous, current in zip(records, records[1:]):
        if current[0] - previous[0] != DAY:
            raise ValueError(f"Missing daily records after {previous[0]}")
    return records


def write_csv(path, header, rows):
    with path.open("w", newline="", encoding="utf-8") as file:
        writer = csv.writer(file)
        writer.writerow(header)
        writer.writerows(rows)


def generate_sample(path):
    random = Random(42)
    start = date(2026, 1, 5)
    weekday_visits = [75, 80, 85, 90, 110, 155, 135]
    rows = []
    for offset in range(140):
        day = start + offset * DAY
        visits = weekday_visits[day.weekday()] + offset // 10 + random.randint(-15, 15)
        rows.append((day, visits))
    write_csv(path, ("date", "visits"), rows)


def predict(records, days, *, last_week=False):
    window = records[-7:] if last_week else records[-HISTORY_DAYS:]
    by_weekday = [[] for _ in range(7)]
    for day, visits in window:
        by_weekday[day.weekday()].append(visits)
    typical_visits = [round(mean(counts)) for counts in by_weekday]

    start = records[-1][0] + DAY
    forecast = []
    for offset in range(days):
        day = start + offset * DAY
        forecast.append((day, typical_visits[day.weekday()]))
    return forecast


def backtest(records, horizon):
    validation_days = min(28, len(records) - MIN_TRAIN_DAYS)
    first_cutoff = len(records) - validation_days
    model_errors = []
    baseline_errors = []
    for cutoff in range(first_cutoff, len(records), horizon):
        actual = records[cutoff : cutoff + horizon]
        train = records[:cutoff]
        model = predict(train, len(actual))
        baseline = predict(train, len(actual), last_week=True)
        for (_, visits), (_, model_count), (_, baseline_count) in zip(actual, model, baseline):
            model_errors.append(abs(visits - model_count))
            baseline_errors.append(abs(visits - baseline_count))
    return validation_days, mean(model_errors), mean(baseline_errors)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    commands = parser.add_subparsers(dest="command", required=True)
    sample = commands.add_parser("sample", help="Generate reproducible synthetic visits")
    sample.add_argument("output", type=Path)
    forecast = commands.add_parser("forecast", help="Evaluate and forecast daily visits")
    forecast.add_argument("input", type=Path)
    forecast.add_argument("output", type=Path)
    forecast.add_argument("--days", type=int, choices=range(1, 15), default=7, metavar="1-14")
    args = parser.parse_args()

    try:
        if args.command == "sample":
            generate_sample(args.output)
            print(f"Wrote synthetic history to {args.output}")
            return
        if args.input.resolve() == args.output.resolve():
            raise ValueError("Choose a separate output path to preserve the history file")
        records = read_history(args.input)
        validation_days, model_mae, baseline_mae = backtest(records, args.days)
        use_baseline = baseline_mae <= model_mae
        predictions = predict(records, args.days, last_week=use_baseline)
        write_csv(args.output, ("date", "predicted_visits"), predictions)
    except (OSError, ValueError, csv.Error) as error:
        parser.error(str(error))

    print(f"Backtest over {validation_days} days (mean absolute error in visits/day)")
    print(f"Recent weekday average: {model_mae:.1f}")
    print(f"Repeat last week: {baseline_mae:.1f}")
    print("Selected: " + ("repeat last week" if use_baseline else "recent weekday average"))
    print(f"Wrote {args.days} daily forecasts to {args.output}")


if __name__ == "__main__":
    main()
