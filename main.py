from selenium import webdriver
from selenium.webdriver.common.by import By
from selenium.webdriver.chrome.options import Options
from selenium.webdriver.support.ui import WebDriverWait
from selenium.webdriver.support import expected_conditions as EC
 
import json
import time
import os
import re
from datetime import datetime


CATEGORIES = [
    "security",
    "politics",
    "science",
    "big-story",
    "reviews",
]

OUTPUT_PATH = "data/articles.json"
TARGET_PER_CATEGORY = 10


def get_driver():
    options = Options()
    options.add_argument("--headless")
    options.add_argument("--no-sandbox")
    options.add_argument("--disable-dev-shm-usage")
    options.add_argument("--disable-gpu")
    options.add_argument("--window-size=1920,1080")
    driver = webdriver.Chrome(options=options)
    return driver


def clean_author(raw_author):
    """Hapus prefix 'By', 'by', 'BY' dari nama author."""
    if not raw_author:
        return "Unknown"
    cleaned = re.sub(r'^[Bb][Yy]\s*', '', raw_author.strip())
    return cleaned if cleaned else "Unknown"


def scrape_category_urls(driver, category, max_scroll=8):
    """Ambil URL artikel dari halaman kategori Wired.com."""
    url = f"https://www.wired.com/category/{category}/"
    print(f"\n[Category: {category}] Membuka {url}")
    driver.get(url)

    wait = WebDriverWait(driver, 10)
    try:
        wait.until(EC.presence_of_element_located((By.TAG_NAME, "article")))
    except Exception:
        pass

    urls = set()

    for i in range(max_scroll):
        driver.execute_script("window.scrollTo(0, document.body.scrollHeight);")
        time.sleep(2)

        selectors = [
            "a.SummaryItemHedLink-cgBlXu",
            "a[class*='SummaryItemHedLink']",
            "a[class*='summary-item']",
            "article a[href*='/story/']",
            "a[href*='wired.com/story/']",
        ]

        for selector in selectors:
            elements = driver.find_elements(By.CSS_SELECTOR, selector)
            for el in elements:
                href = el.get_attribute("href")
                if href and "/story/" in href:
                    urls.add(href)

        print(f"  Scroll {i + 1}: {len(urls)} URL terkumpul")

        if len(urls) >= 30:
            break

    return list(urls)


def scrape_article_detail(driver, url, category):
    """Scrape detail satu artikel."""
    try:
        driver.get(url)
        wait = WebDriverWait(driver, 8)

        # Judul
        try:
            title = wait.until(
                EC.presence_of_element_located((By.CSS_SELECTOR, "h1"))
            ).text.strip()
        except Exception:
            return None

        # Author
        author_raw = "Unknown"
        author_selectors = [
            "a[class*='BaseWrap-sc'][href*='/author/']",
            "[class*='BylineName'] a",
            "[class*='byline'] a",
            "a[rel='author']",
            "[data-testid='AuthorName']",
        ]
        for sel in author_selectors:
            try:
                el = driver.find_element(By.CSS_SELECTOR, sel)
                if el.text.strip():
                    author_raw = el.text.strip()
                    break
            except Exception:
                continue

        # Description/Summary
        description = ""
        desc_selectors = [
            "[class*='Dek']",
            "[class*='dek']",
            "[class*='summary']",
            "h2",
        ]
        for sel in desc_selectors:
            try:
                el = driver.find_element(By.CSS_SELECTOR, sel)
                if el.text.strip():
                    description = el.text.strip()
                    break
            except Exception:
                continue

        return {
            "title": title,
            "url": url,
            "description": description,
            "author": clean_author(author_raw),
            "category": category,
            "scraped_at": datetime.utcnow().isoformat(),
            "source": "Wired.com",
        }

    except Exception as e:
        print(f"  Error scrape {url}: {e}")
        return None


def scrape_wired_by_category(categories=CATEGORIES, target_per_category=TARGET_PER_CATEGORY):
    """Scrape artikel dari setiap kategori."""
    driver = get_driver()
    all_articles = []
    seen_urls = set()

    try:
        for category in categories:
            print(f"\n{'=' * 50}")
            print(f"Memproses kategori: {category.upper()}")
            print(f"{'=' * 50}")

            urls = scrape_category_urls(driver, category, max_scroll=8)
            print(f"Total URL ditemukan di [{category}]: {len(urls)}")

            category_articles = []

            for idx, url in enumerate(urls):
                if len(category_articles) >= target_per_category:
                    break

                if url in seen_urls:
                    print(f"  [SKIP duplikat] {url[:60]}")
                    continue

                print(f"  [{idx + 1}/{len(urls)}] Scraping: {url[:60]}...")
                data = scrape_article_detail(driver, url, category)

                if data:
                    category_articles.append(data)
                    seen_urls.add(url)
                    print(f"    ✓ {data['title'][:50]} | Author: {data['author']}")
                else:
                    print(f"    ✗ Dilewati")

                time.sleep(1)

            print(f"  → {len(category_articles)} artikel berhasil dari [{category}]")
            all_articles.extend(category_articles)

    finally:
        driver.quit()

    print(f"\n{'=' * 50}")
    print(f"TOTAL KESELURUHAN: {len(all_articles)} artikel dari {len(categories)} kategori")
    return all_articles


def save_to_json(articles, filepath=OUTPUT_PATH):
    """Simpan sebagai flat list of articles."""
    os.makedirs(os.path.dirname(filepath), exist_ok=True)
    with open(filepath, "w", encoding="utf-8") as f:
        json.dump(articles, f, ensure_ascii=False, indent=2)
    print(f"Tersimpan {len(articles)} artikel → {filepath}")


if __name__ == "__main__":
    data = scrape_wired_by_category(
        categories=CATEGORIES,
        target_per_category=TARGET_PER_CATEGORY,
    )
    save_to_json(data)