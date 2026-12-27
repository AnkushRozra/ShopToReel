"""Quick check of the scraper:  .venv\\Scripts\\python.exe -m scripts.test_scrape <url> [<url> ...]"""
import sys
import time

from app.scrape import read_product

for url in sys.argv[1:]:
    t0 = time.time()
    try:
        p = read_product(url)
        print(f"OK {time.time() - t0:.1f}s  {p['name'][:60]}  price={p['price']}  images={len(p['images'])}  {p['images'][:1]}")
    except Exception as e:
        print(f"FAIL {time.time() - t0:.1f}s  {url}: {e}")
