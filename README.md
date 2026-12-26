# Life Optimizer

Life Optimizer is a personal food, weight, and workout tracker. Its Jupyter
notebook demonstrates how to load the food catalog, record daily activity,
inspect nutrition, manage meals in a virtual fridge, and add or update product
data.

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
