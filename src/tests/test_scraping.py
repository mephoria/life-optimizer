import pytest
import sys
import os
import csv
import json
from pathlib import Path

import undetected_chromedriver as uc


SRC_ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(SRC_ROOT))

# pytest imports `src/tests` from the repository root, while source modules use `inputs.*`.
from inputs.load_configs import load_config, resolve_config_path
from models.food import parse_foods
from scripts.scraping.auto_scrape import (
    initialize_failed_csv,
    read_url_list,
    remove_url_from_list,
    url_to_json_with_retry,
)
from scripts.scraping import parse_nutritionv2


@pytest.mark.skip(reason="This test requires a live browser and internet connection. It is skipped by default.")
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


def test_url_list_helpers_remove_only_the_processed_url(tmp_path):
    url_list_path = tmp_path / "nofrills_urls.txt"
    url_list_path.write_text(
        "https://www.nofrills.ca/en/first/p/100\n"
        "https://www.nofrills.ca/en/second/p/200\n"
        "https://www.nofrills.ca/en/first/p/100\n",
        encoding="utf-8",
    )

    assert read_url_list(url_list_path) == [
        "https://www.nofrills.ca/en/first/p/100",
        "https://www.nofrills.ca/en/second/p/200",
        "https://www.nofrills.ca/en/first/p/100",
    ]

    remove_url_from_list(url_list_path, "https://www.nofrills.ca/en/first/p/100")

    assert read_url_list(url_list_path) == [
        "https://www.nofrills.ca/en/second/p/200",
        "https://www.nofrills.ca/en/first/p/100",
    ]


def test_body_to_json_does_not_append_an_existing_product(tmp_path, monkeypatch):
    product = {
        "name": "Red Delicious Apples",
        "product_number": "20073899001_KG",
        "breadcrumb": ["Home"],
    }
    monkeypatch.setattr(
        parse_nutritionv2,
        "build_product_record",
        lambda _html: product,
    )
    json_path = tmp_path / "products.json"
    json_path.write_text(
        json.dumps({"home": {
            "label": "Home",
            "subcategories": {},
            "products": [product],
        }}),
        encoding="utf-8",
    )

    assert parse_nutritionv2.body_to_json("<body></body>", json_path) is False

    new_product = {
        **product,
        "name": "Granny Smith Apples",
        "product_number": "20073899002_KG",
    }
    monkeypatch.setattr(
        parse_nutritionv2,
        "build_product_record",
        lambda _html: new_product,
    )
    assert parse_nutritionv2.body_to_json("<body></body>", json_path) is True

    catalog = json.loads(json_path.read_text(encoding="utf-8"))
    assert len(catalog["home"]["products"]) == 2


def test_url_to_json_with_retry_records_failure(tmp_path, monkeypatch):
    from scripts.scraping import auto_scrape

    class FailingDriver:
        def get(self, _url):
            raise RuntimeError("network failure")

    monkeypatch.setattr(auto_scrape.time, "sleep", lambda _seconds: None)
    monkeypatch.setattr(auto_scrape.random, "randint", lambda _low, _high: 0)
    failed_csv_path = tmp_path / "failed_urls.csv"
    initialize_failed_csv(failed_csv_path)

    success = url_to_json_with_retry(
        url="https://www.nofrills.ca/en/item/p/123",
        driver=FailingDriver(),
        page_number="URL list",
        count=1,
        json_path=tmp_path / "products.json",
        failed_csv_path=failed_csv_path,
        scraper_config={
            "retry_attempts": 1,
            "retry_base_timeout_seconds": 1,
            "retry_timeout_jitter_min_seconds": 0,
            "retry_timeout_jitter_max_seconds": 0,
            "retry_delay_seconds": 0,
        },
    )

    assert success is False
    with failed_csv_path.open(encoding="utf-8") as failed_file:
        rows = list(csv.reader(failed_file))
    assert rows[-1] == [
        "URL list",
        "1",
        "https://www.nofrills.ca/en/item/p/123",
    ]
    