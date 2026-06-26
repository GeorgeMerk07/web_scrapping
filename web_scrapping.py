import random
import asyncio
import pandas as pd
from playwright.async_api import async_playwright

zones = {
    "Nikaia": "https://www.spitogatos.gr/enoikiaseis-katoikies/nikaia-proastia-peiraia",
    "Koridallos": "https://www.spitogatos.gr/en/to_rent-homes/koridallos",
    "Aigalaio": "https://www.spitogatos.gr/en/to_rent-homes/aigaleo",
    "Kerameikos": "https://www.spitogatos.gr/en/to_rent-homes/kerameikos-gazi-metaxourgio-votanikos"
}

async def apply_stealth(page):
    await page.add_init_script("""
        Object.defineProperty(navigator, 'webdriver', { get: () => undefined });
        Object.defineProperty(navigator, 'plugins', { get: () => [1, 2, 3, 4, 5] });
        Object.defineProperty(navigator, 'languages', { get: () => ['el-GR', 'el', 'en-US', 'en'] });
        window.chrome = { runtime: {} };
        const originalQuery = window.navigator.permissions.query;
        window.navigator.permissions.query = (parameters) => (
            parameters.name === 'notifications' ?
            Promise.resolve({ state: Notification.permission }) :
            originalQuery(parameters)
        );
    """)

async def scrape_area(page, area, url):
    await page.goto(url, wait_until="domcontentloaded", timeout=60000)

    # Wait until at least one title is visible before scraping
    try:
        await page.wait_for_selector(".tile__title", timeout=15000)
    except:
        print(f"  Timeout waiting for listings in {area}")
        return []

    # Scroll down slowly to trigger lazy loading of all cards
    for i in range(5):
        await page.evaluate("window.scrollBy(0, 800)")
        await page.wait_for_timeout(800)

    await page.wait_for_timeout(2000)  # final wait after scrolling

    listings = []
    cards = await page.query_selector_all("article.ordered-element")

    for card in cards:
        try:
            title_el    = await card.query_selector(".tile__title")
            price_el    = await card.query_selector(".price__text")
            link_el     = await card.query_selector("a.tile__link")

            title_text  = await title_el.inner_text() if title_el else ""
            price_text  = await price_el.inner_text() if price_el else ""
            href        = await link_el.get_attribute("href") if link_el else ""

            # Debug — remove once working
            print(f"    RAW title='{title_text}' price='{price_text}'")

            # title_text is like "Studio, 30m²" — split to get size
            # Extract size from title e.g. "30m²" → 30
            import re
            size_match = re.search(r'(\d+)\s*m', title_text)
            size = int(size_match.group(1)) if size_match else None

            # Extract title without size
            title_clean = title_text.split(",")[0].strip() if "," in title_text else title_text.strip()

            # Extract price — e.g. "€650 / month" → 650
            price_match = re.search(r'(\d+[\.,]?\d*)', price_text.replace(".", "").replace(",", ""))
            price = int(price_match.group(1)) if price_match else None

            price_per_sqm = round(price / size, 2) if price and size else None

            listings.append({
                "area": area,
                "title": title_clean,
                "price_eur": price,
                "size_sqm": size,
                "price_per_sqm": price_per_sqm,
                "url": "https://www.spitogatos.gr" + href if href else ""
            })

        except Exception as e:
            print(f"  Skipped a card in {area}: {e}")

    await page.wait_for_timeout(random.randint(3000, 7000))
    return listings


async def main():
    all_listings = []

    async with async_playwright() as p:
        browser = await p.chromium.launch(
            headless=False,
            args=["--disable-blink-features=AutomationControlled"]
        )
        context = await browser.new_context(
            user_agent=(
                "Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15_7) "
                "AppleWebKit/537.36 (KHTML, like Gecko) "
                "Chrome/124.0.0.0 Safari/537.36"
            ),
            viewport={"width": 1280, "height": 800},
            locale="el-GR",
        )

        page = await context.new_page()
        await apply_stealth(page)

        for area, url in zones.items():
            print(f"Scraping {area}...")
            listings = await scrape_area(page, area, url)
            print(f"  Found {len(listings)} listings")
            all_listings.extend(listings)
            await page.wait_for_timeout(random.randint(8000, 15000))

        await browser.close()

    df = pd.DataFrame(all_listings)

    if df.empty or "price_per_sqm" not in df.columns:
        print("\nNo listings found — CSS selectors need fixing.")
    else:
        df = df.dropna(subset=["price_per_sqm"])
        df["value_score"] = df["price_per_sqm"].rank(ascending=True)
        df_sorted = df.sort_values("value_score")

        print("\nTop 20 best value listings:")
        print(df_sorted[["area", "title", "price_eur", "size_sqm", "price_per_sqm", "url"]].head(20))
        df_sorted.to_csv("spitogatos_value.csv", index=False)
        print("\nSaved to spitogatos_value.csv")


asyncio.run(main())