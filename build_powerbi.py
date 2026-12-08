"""Build the portable Power BI report from the annual forecast CSVs."""

import base64
import csv
from hashlib import sha256
import json
from pathlib import Path
import zlib

ROOT = Path(__file__).resolve().parent
NAME = "Cafe Demand Forecast"
OUTPUT = ROOT / "powerbi"
REPORT = OUTPUT / f"{NAME}.Report"
MODEL = OUTPUT / f"{NAME}.SemanticModel"
FABRIC = "https://developer.microsoft.com/json-schemas/fabric"
DEFINITION = FABRIC + "/item/report/definition"


def save(path, schema=None, **content):
    path.parent.mkdir(parents=True, exist_ok=True)
    if schema:
        content = {"$schema": schema + "/schema.json", **content}
    path.write_text(json.dumps(content, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")


def table(name, filename, fields, measures):
    with (ROOT / "annual-plan" / filename).open(newline="", encoding="utf-8") as file:
        rows = [[row[source] for source, _, _ in fields] for row in csv.DictReader(file)]
    labels = ", ".join(json.dumps(label) for _, label, _ in fields)
    compressor = zlib.compressobj(wbits=-15)
    data = compressor.compress(json.dumps(rows, ensure_ascii=False).encode()) + compressor.flush()
    encoded = base64.b64encode(data).decode()
    m_types = {"string": "type text", "double": "type number", "int64": "Int64.Type"}
    m_columns = ", ".join(f'{{"{label}", {m_types[kind]}}}' for _, label, kind in fields)
    return {
        "name": name,
        "columns": [
            {"name": label, "sourceColumn": label, "dataType": kind, "summarizeBy": "none"}
            for _, label, kind in fields
        ],
        "measures": [
            {"name": label, "expression": expression, "formatString": fmt}
            for label, expression, fmt in measures
        ],
        "partitions": [{
            "name": name, "mode": "import", "source": {"type": "m", "expression": [
                "let",
                f'    Data = Binary.Decompress(Binary.FromText("{encoded}", BinaryEncoding.Base64), Compression.Deflate),',
                f'    Rows = Table.FromRows(Json.Document(Data), {{{labels}}}),',
                f'    Typed = Table.TransformColumnTypes(Rows, {{{m_columns}}}, "en-US")',
                "in",
                "    Typed",
            ]},
        }],
    }


def write_model():
    monthly = table("Monthly", "monthly_staffing.csv", [
        ("month", "Month", "string"),
        ("forecast_drinks", "Forecast drinks", "double"),
        ("days_covered", "Days covered", "int64"),
        ("staff_hours", "Staff hours", "int64"),
        ("peak_staff_on_duty", "Peak simultaneous staff", "int64"),
        ("peak_date", "Peak date", "string"),
        ("peak_hour", "Peak hour", "string"),
    ], [
        ("Drinks forecast", "SUM(Monthly[Forecast drinks])", "#,0"),
        ("Planned staff-hours", "SUM(Monthly[Staff hours])", "#,0"),
        ("Drinks per day", "DIVIDE([Drinks forecast], SUM(Monthly[Days covered]))", "0.0"),
        ("Peak staff on duty", "MAX(Monthly[Peak simultaneous staff])", "0"),
        ("Busiest month", """VAR Months = ADDCOLUMNS(VALUES(Monthly[Month]), "Rate", [Drinks per day])
RETURN MAXX(TOPN(1, Months, [Rate], DESC, Monthly[Month], ASC), Monthly[Month])""", ""),
    ])
    weekly = table("Weekly", "weekly_products.csv", [
        ("week_start", "Week starts", "string"),
        ("week_end", "Week ends", "string"),
        ("product", "Drink", "string"),
        ("forecast_units", "Forecast units", "double"),
        ("stock_target_units", "Stock target units", "int64"),
    ], [
        ("Expected units", "SUM(Weekly[Forecast units])", "#,0.0"),
        ("Buffered stock target", "SUM(Weekly[Stock target units])", "#,0"),
    ])
    hourly = table("Hourly", "hourly_staffing.csv", [
        ("date", "Date", "string"),
        ("weekday", "Weekday", "string"),
        ("hour_start", "Hour", "string"),
        ("forecast_drinks", "Forecast drinks", "double"),
        ("staff_on_duty", "Staff on duty", "int64"),
    ], [
        ("Average drinks per hour", "AVERAGE(Hourly[Forecast drinks])", "0.00"),
        ("Peak staff per hour", "MAX(Hourly[Staff on duty])", "0"),
    ])
    save(MODEL / "definition.pbism", FABRIC + "/item/semanticModel/definitionProperties/1.0.0",
         version="4.0", settings={})
    save(MODEL / "model.bim", name=NAME, compatibilityLevel=1600, model={
        "culture": "en-AU", "defaultPowerBIDataSourceVersion": "powerBI_V3",
        "tables": [monthly, weekly, hourly],
    })


def report_file(path, schema, schema_version, **content):
    save(REPORT / "definition" / path, f"{DEFINITION}/{schema}/{schema_version}", **content)


def ref(entity, prop, kind="Column"):
    return {kind: {"Expression": {"SourceRef": {"Entity": entity}}, "Property": prop}}


def literal(value):
    return {"expr": {"Literal": {"Value": value}}}


def visual(page, title, kind, bounds, roles=None, sort=None, objects=None):
    name = sha256(title.encode()).hexdigest()[:20]
    x, y, width, height = bounds
    definition = {"visualType": kind}
    if roles:
        definition["query"] = {"queryState": {
            role: {"projections": [
                {"field": ref(*field), "queryRef": f"{field[0]}.{field[1]}",
                 "nativeQueryRef": field[1], "active": True}
                for field in fields
            ]}
            for role, fields in roles.items()
        }}
        definition["visualContainerObjects"] = {"title": [{"properties": {
            "show": literal("true"), "text": literal(f"'{title}'"),
        }}]}
    if sort:
        field, direction = sort
        definition["query"]["sortDefinition"] = {"sort": [{"field": ref(*field), "direction": direction}]}
    if objects:
        definition["objects"] = objects
    report_file(f"pages/{page}/visuals/{name}/visual.json", "visualContainer", "2.7.0",
                name=name, position=dict(x=x, y=y, width=width, height=height, z=y, tabOrder=y),
                visual=definition)


def heading(page, title, subtitle):
    paragraphs = [
        {"textRuns": [{"value": title, "textStyle": {"fontSize": "24pt", "fontWeight": "bold", "color": "#143F36"}}]},
        {"textRuns": [{"value": subtitle, "textStyle": {"fontSize": "11pt", "color": "#415A54"}}]},
    ]
    visual(page, title, "textbox", (24, 12, 1232, 80),
           objects={"general": [{"properties": {"paragraphs": paragraphs}}]})


def write_report():
    save(OUTPUT / f"{NAME}.pbip", FABRIC + "/pbip/pbipProperties/1.0.0", version="1.0",
         artifacts=[{"report": {"path": REPORT.name}}], settings={"enableAutoRecovery": True})
    save(REPORT / "definition.pbir", FABRIC + "/item/report/definitionProperties/2.0.0",
         version="4.0", datasetReference={"byPath": {"path": f"../{MODEL.name}"}})
    report_file("version.json", "versionMetadata", "1.0.0", version="2.0.0")
    theme = "CY26SU02"
    report_file("report.json", "report", "3.2.0",
                themeCollection={"baseTheme": {"name": theme, "type": "SharedResources",
                    "reportVersionAtImport": {"visual": "2.7.0", "report": "3.2.0", "page": "2.1.0"}}},
                resourcePackages=[{"name": "SharedResources", "type": "SharedResources", "items": [
                    {"name": theme, "path": f"BaseThemes/{theme}.json", "type": "BaseTheme"}]}])
    pages = {sha256(label.encode()).hexdigest()[:20]: label for label in
             ("Annual outlook", "Weekly stock", "Hourly staffing")}
    annual, stock, hourly = pages
    report_file("pages/pages.json", "pagesMetadata", "1.0.0", pageOrder=list(pages), activePageName=annual)
    for key, label in pages.items():
        report_file(f"pages/{key}/page.json", "page", "2.1.0", name=key, displayName=label,
                    displayOption="FitToPage", width=1280, height=720)

    heading(annual, "Café demand forecast",
            "Annual plan from Kaggle vending-machine sales. Staffing reflects the demo capacity assumption.")
    for i, metric in enumerate(("Drinks forecast", "Busiest month", "Planned staff-hours", "Peak staff on duty")):
        visual(annual, metric, "cardVisual", (24 + i * 312, 102, 296, 108),
               {"Data": [("Monthly", metric, "Measure")]})
    month = ("Monthly", "Month")
    drinks = ("Monthly", "Drinks per day", "Measure")
    visual(annual, "Average daily demand by month", "columnChart", (24, 224, 1232, 240),
           {"Category": [month], "Y": [drinks]}, (month, "Ascending"))
    visual(annual, "Monthly staffing and busiest time", "tableEx", (24, 478, 1232, 218), {"Values": [
        month, drinks, ("Monthly", "Planned staff-hours", "Measure"), ("Monthly", "Peak staff on duty", "Measure"),
        ("Monthly", "Peak date"), ("Monthly", "Peak hour"),
    ]}, (month, "Ascending"))

    heading(stock, "Weekly product requirements", "Select a week to see expected demand and stock targets with a 10% buffer.")
    week, product = ("Weekly", "Week starts"), ("Weekly", "Drink")
    units, target = ("Weekly", "Expected units", "Measure"), ("Weekly", "Buffered stock target", "Measure")
    visual(stock, "Week starts", "slicer", (24, 102, 260, 280), {"Values": [week]}, (week, "Ascending"))
    visual(stock, "Drink", "slicer", (24, 396, 260, 300), {"Values": [product]})
    visual(stock, "Expected demand and stock target by drink", "clusteredBarChart", (300, 102, 956, 298),
           {"Category": [product], "Y": [units, target]}, (target, "Descending"))
    visual(stock, "Weekly stock list", "tableEx", (300, 414, 956, 282),
           {"Values": [week, ("Weekly", "Week ends"), product, units, target]}, (week, "Ascending"))

    heading(hourly, "Hourly demand and staffing",
            "Filter by date or weekday. Staff coverage assumes two drinks per staff-hour and one person minimum.")
    day, weekday, hour = ("Hourly", "Date"), ("Hourly", "Weekday"), ("Hourly", "Hour")
    demand, staff = ("Hourly", "Average drinks per hour", "Measure"), ("Hourly", "Peak staff per hour", "Measure")
    visual(hourly, "Forecast date", "slicer", (24, 102, 260, 280), {"Values": [day]}, (day, "Ascending"))
    visual(hourly, "Day of week", "slicer", (24, 396, 260, 300), {"Values": [weekday]})
    visual(hourly, "Busy hours by weekday", "lineChart", (300, 102, 956, 298),
           {"Category": [hour], "Series": [weekday], "Y": [demand]}, (hour, "Ascending"))
    visual(hourly, "Hourly coverage", "tableEx", (300, 414, 956, 282),
           {"Values": [day, weekday, hour, demand, staff]}, (day, "Ascending"))


if __name__ == "__main__":
    write_model()
    write_report()
    print(OUTPUT / f"{NAME}.pbip")
