import sys
import os
from pathlib import Path

import undetected_chromedriver as uc


SRC_ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(SRC_ROOT))

# pytest imports `src/tests` from the repository root, while source modules use `inputs.*`.
from inputs.load_configs import load_config, resolve_config_path
from models.food import parse_foods
from scripts.scraping.auto_scrape import url_to_json_with_retry


def test_scraping_functionality():
    config = load_config()
    scraper_config = config["scraper"]
    paths = config["paths"]
    test_dir = Path(__file__).resolve().parent
    json_path = test_dir / "test_scraping_output.json"
    failed_csv_path = resolve_config_path(paths["failed_urls_csv"])

    driver = uc.Chrome(headless=scraper_config["headless"])

    url = (
        "https://www.nofrills.ca/en/red-delicious-apples/p/"
        "20073899001_KG?source=nspt&search-bar=Honeycrisp+Apples"
        "&storeId=3640&cartId=b4d42054-50c7-4f26-bf39-9a15844f5a3a"
    )

    
    success = url_to_json_with_retry(
        url=url,
        driver=driver,
        page_number=1,
        count=1,
        json_path=json_path,
        failed_csv_path=failed_csv_path,
        scraper_config=scraper_config,
    )
    assert success, "The product page could not be scraped."

    scraped_food = parse_foods(path=json_path)
    hardcoded_food = parse_foods(
        path=test_dir / "test_scraping_hardcoded.json"
    )

    os.remove(json_path)  # Clean up the generated JSON file after the test

    assert scraped_food == hardcoded_food
    