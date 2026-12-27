# Life Optimizer v2

Life Optimizer is a personal food, weight, and workout tracker. Its Jupyter
notebook demonstrates how to load the food catalog, record daily activity,
inspect nutrition, manage meals in a virtual fridge, and add or update product
data.

## What's new?
- Batch inputs
- Concentrated universe
- Centralized config for hardcoded controls
- Linear Program bound construction refactor

## What's coming next?
- Smarter constraints
- Functionality to plan around what had already been consumed
- Further analysis into the universe of food

## Setup

The project dependencies are listed in [`requirements.txt`](./requirements.txt).
For example, on Windows PowerShell:

```powershell
python -m venv .venv
.\.venv\Scripts\python.exe -m pip install -r requirements.txt
```

Open [`src/notebook.ipynb`](./src/notebook.ipynb) in VS Code and select the
project's `.venv` Python environment as the notebook kernel. Set the notebook
working directory to `src/` so imports such as `models.food` resolve. If the
environment is not available as a notebook kernel, install `ipykernel` into
`.venv`.

The notebook's first code cell loads the project models and the configured food
catalog. Run it before the other cells; later cells use variables it creates.
Catalog and data paths are configured in
[`src/inputs/config.toml`](./src/inputs/config.toml).

## Browser interface

Log, plan and manage everything below without the notebook. You need Python 3.10
or newer, and Chrome if you want to scrape products.

Install the requirements once, from the repository root:

```sh
# Mac/Linux
python3 -m venv .venv
.venv/bin/python -m pip install -r requirements.txt setuptools
```

```powershell
# Windows
py -m venv .venv
.venv\Scripts\python.exe -m pip install -r requirements.txt setuptools
```

Start the server each time you want to use it:

```sh
# Mac/Linux
.venv/bin/python src/scripts/meal_ui.py
```

```powershell
# Windows
.venv\Scripts\python.exe src\scripts\meal_ui.py
```

Then open <http://127.0.0.1:8765/>. Keep the terminal open while you use it, and
press Ctrl+C to stop. If the port is busy, add `--port 8766` and open that port.
Entries are saved to the files in `src/data/`. See [`src/meal_ui/README.md`](./src/meal_ui/README.md).

## Daily batch logging

Run the batch importer from the repository root:

```powershell
.\.venv\Scripts\python.exe .\src\scripts\daily_log.py --dry-run
.\.venv\Scripts\python.exe .\src\scripts\daily_log.py
```

The first run creates three CSV input sheets under the configured
`daily_batch_dir` (`src/inputs/` by default):

- `weight.csv`: `date,weight,unit`
- `workouts.csv`: `date,exercise,load,unit,reps,sets`
- `food.csv`: `date,item,amount,unit`

Example data rows (the header row is created automatically):

- `weight.csv`: `2026-12-25,88.5,kg`
- `workouts.csv`: `2026-12-25,Overhead Press,40,lb,8,3`
- `food.csv`: `2026-12-25,Honeycrisp Apples,140,g`

Add rows whenever convenient using a text editor or spreadsheet, then preview
and import the entire batch with the commands above. Dates may be blank (they
default to the import date); blank weight/workout units use the configured
weight unit. Food names must exactly match the catalog, and the amount unit
must match that food's serving unit. A workout row with `sets=3` creates three
workout records.

On a successful import, entries are appended to the configured data CSVs. The
filled input sheets are moved into a timestamped `processed/` subfolder, and
fresh empty sheets are created for the next batch. Invalid rows are reported
with their CSV row numbers, and the batch is not written or archived.

## Notebook workflows

- **Record weight and workouts:** Create a `WeightRecord` or `WorkoutRecord`
  and write it to the corresponding CSV under `src/data/`.
- **Log food consumption:** `ConsumptionRecord.construct_consumption(...)`
  finds a food in the loaded catalog and calculates its nutrients and price.
  Review the resulting record before saving it to the food-intake CSV.
- **Create meals and track leftovers:** Add consumption records together, save
  the meal in a `Fridge`, then load it later and use `FridgeItem.eat(amount)`
  to record an eaten portion while keeping the remainder.
- **Inspect foods and daily totals:** Use `get_details(...)` to inspect a
  catalog item and `day_stats(date)` to summarize a day's logged intake.
- **Maintain the catalog:** `add_food(...)` adds a product;
  `update_comparison_units(...)` previews changes by default. Saving changes
  requires `dry_run=False`; the update helper makes a `.json.bak` backup.
- **Scrape a product:** The notebook includes a browser-based example using
  `url_to_json_with_retry(...)`. It requires internet access and Chrome, and
  opens a visible browser in the example.

## Before running notebook examples

The cells are interactive examples, not an idempotent batch. Weight and food
records append to CSV files, so rerunning a logging cell creates another
record. Catalog updates modify the product JSON when saving is enabled. Review
the product name, amount, date, file paths, and update match count before
running a cell that writes data.

The scraping example uses explicit output paths and a sample product URL.
Change those paths to the intended output files before running it, and close
the browser driver when finished.
