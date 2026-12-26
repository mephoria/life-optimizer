import csv
import time
import random
import sys
from pathlib import Path

SOURCE_ROOT = Path(__file__).resolve().parents[2]
if str(SOURCE_ROOT) not in sys.path:
    sys.path.insert(0, str(SOURCE_ROOT))

import undetected_chromedriver as uc
import logging

from selenium.webdriver.common.by import By
from selenium.webdriver.support.ui import WebDriverWait
from selenium.webdriver.support import expected_conditions as EC
from bs4 import BeautifulSoup

from inputs.load_configs import load_config, resolve_config_path
from scripts.scraping.parse_nutritionv2 import body_to_json


def initialize_failed_csv(failed_csv_path):
    failed_csv_path = Path(failed_csv_path)
    failed_csv_path.parent.mkdir(parents=True, exist_ok=True)
    if not failed_csv_path.exists() or failed_csv_path.stat().st_size == 0:
        with failed_csv_path.open("w", newline="", encoding="utf-8") as f:
            writer = csv.writer(f)
            writer.writerow(["page number", "count", "url"])


def record_failed_url(page_number, count, url, failed_csv_path):
    with Path(failed_csv_path).open("a", newline="", encoding="utf-8") as f:
        writer = csv.writer(f)
        writer.writerow([page_number, count, url])


def read_url_list(url_list_path):
    url_list_path = Path(url_list_path)
    if not url_list_path.is_file():
        raise FileNotFoundError(f"URL list not found: {url_list_path}")

    with url_list_path.open("r", encoding="utf-8-sig") as file:
        return [line.strip() for line in file if line.strip()]


def remove_url_from_list(url_list_path, url):
    url_list_path = Path(url_list_path)
    with url_list_path.open("r", encoding="utf-8-sig") as file:
        lines = file.readlines()

    for index, line in enumerate(lines):
        if line.strip() == url:
            del lines[index]
            break
    else:
        raise ValueError(f"URL not found in list while removing it: {url}")

    with url_list_path.open("w", encoding="utf-8") as file:
        file.writelines(lines)


def extract_product_links(html, base_url):
    soup = BeautifulSoup(html, "html.parser")
    links = set()

    for a in soup.find_all("a", href=True):
        href = a["href"]

        if "/p/" in href:
            full_url = href if href.startswith("http") else base_url + href
            links.add(full_url)

    return sorted(links)


def url_to_json_with_retry(
    url,
    driver,
    page_number,
    count,
    json_path,
    failed_csv_path,
    scraper_config,
):
    attempts = scraper_config["retry_attempts"]
    for attempt in range(1, attempts + 1):
        timeout = (
            scraper_config["retry_base_timeout_seconds"] * attempt
            + random.randint(
                scraper_config["retry_timeout_jitter_min_seconds"],
                scraper_config["retry_timeout_jitter_max_seconds"],
            )
        )

        try:
            driver.get(url)

            WebDriverWait(driver, timeout).until(
                EC.presence_of_element_located(
                    (By.CLASS_NAME, scraper_config["product_detail_selector"])
                )
            )

            time.sleep(
                random.randint(
                    scraper_config["product_wait_min_seconds"],
                    scraper_config["product_wait_max_seconds"],
                )
            )

            body_html = driver.find_element(
                By.TAG_NAME,
                "body"
            ).get_attribute("innerHTML")

            body_to_json(body_html, json_path)

            return True

        except Exception as e:
            print(
                f"Attempt {attempt}/{attempts} failed for {url} "
                f"({timeout}s): {type(e).__name__}"
            )
            time.sleep(scraper_config["retry_delay_seconds"])

    record_failed_url(page_number, count, url, failed_csv_path)
    return False


def wait_for_products_stable(
    driver,
    selector,
    timeout,
    stable_checks,
    poll,
):
    end_time = time.time() + timeout
    last_count = -1
    stable_count = 0

    while time.time() < end_time:
        count = len(driver.find_elements(By.CSS_SELECTOR, selector))

        if count > 0 and count == last_count:
            stable_count += 1

            if stable_count >= stable_checks:
                return count
        else:
            stable_count = 0

        last_count = count
        time.sleep(poll)

    return last_count


def get_links(page_url, driver, scraper_config):
    driver.get(page_url)

    wait_for_products_stable(
        driver,
        scraper_config["product_list_selector"],
        scraper_config["product_list_timeout_seconds"],
        scraper_config["stable_checks"],
        scraper_config["poll_interval_seconds"],
    )

    body_html = driver.find_element(
        By.TAG_NAME,
        "body"
    ).get_attribute("innerHTML")

    return extract_product_links(body_html, scraper_config["base_url"])


if __name__ == "__main__":
    config = load_config()
    scraper_config = config["scraper"]
    paths = config["paths"]
    json_path = resolve_config_path(paths["products_json"])
    url_list_path = resolve_config_path(paths["nofrills_urls_txt"])
    failed_csv_path = resolve_config_path(paths["failed_urls_csv"])
    log_path = resolve_config_path(paths["scraper_log"])

    driver = None
    success = 0

    log_path.parent.mkdir(parents=True, exist_ok=True)
    logging.basicConfig(
        filename=str(log_path),
        level=logging.INFO,
        format="%(asctime)s [%(levelname)s] %(message)s"
    )

    try:
        initialize_failed_csv(failed_csv_path)
        urls = read_url_list(url_list_path)
        total = len(urls)

        for count, url in enumerate(urls, start=1):
            if (
                driver is None
                or (count - 1) % scraper_config["browser_restart_interval"] == 0
            ):
                if driver is not None:
                    driver.quit()
                driver = uc.Chrome(
                    headless=scraper_config["headless"]
                )

            result = url_to_json_with_retry(
                url=url,
                driver=driver,
                page_number="URL list",
                count=count,
                json_path=json_path,
                failed_csv_path=failed_csv_path,
                scraper_config=scraper_config,
            )

            if result:
                success += 1

            remove_url_from_list(url_list_path, url)
            status = "completed" if result else "failed (recorded in CSV)"
            detail = f"[URL {count}/{total}] {status}: {url}"
            logging.info(detail)
            print(detail)

    finally:
        if driver is not None:
            driver.quit()

        print(f"Successful counts: {success}")