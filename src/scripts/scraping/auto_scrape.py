import csv
import time
import random
from pathlib import Path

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

        for page_number in range(
            scraper_config["page_start"],
            scraper_config["page_end"],
        ):

            driver = uc.Chrome(
                headless=scraper_config["headless"],
                use_subprocess=scraper_config["use_subprocess"],
                version_main=scraper_config["browser_version_main"],
            )

            links = get_links(scraper_config["search_url"], driver, scraper_config)

            detail = f"Read Page {page_number} with {len(links)} items."
            logging.info(detail)
            print(detail)

            count = 0

            for url in links:
                if count % scraper_config["browser_restart_interval"] == 0:
                    if driver is not None:
                        driver.quit()

                    driver = uc.Chrome(
                        headless=scraper_config["headless"],
                        use_subprocess=scraper_config["use_subprocess"],
                        version_main=scraper_config["browser_version_main"],
                    )

                count += 1

                result = url_to_json_with_retry(
                    url=url,
                    driver=driver,
                    page_number=page_number,
                    count=count,
                    json_path=json_path,
                    failed_csv_path=failed_csv_path,
                    scraper_config=scraper_config,
                )

                if result:
                    success += 1

                detail = f"[PAGE #{page_number}] [Item: {count}/{len(links)}]"
                logging.info(detail)
                print(detail)

            driver.quit()

    finally:
        if driver is not None:
            driver.quit()

        print(f"Successful counts: {success}")