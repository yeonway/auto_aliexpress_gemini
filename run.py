# run.py
import os, re, json
from pathlib import Path
from dotenv import load_dotenv
from playwright.sync_api import sync_playwright
from google import genai

OUTPUT_DIR = Path("output")
OUTPUT_DIR.mkdir(exist_ok=True)

def scrape(url):
    with sync_playwright() as p:
        b = p.chromium.launch(headless=True)
        page = b.new_page()
        page.goto(url, wait_until="domcontentloaded", timeout=60000)
        page.wait_for_timeout(2000)
        title = page.inner_text("h1") if page.query_selector("h1") else ""
        body = page.inner_text("body")
        b.close()
    return {"url": url, "title": title.strip(), "raw_text": body.strip()}

def main():
    load_dotenv()
    client = genai.Client(api_key=os.environ["GEMINI_API_KEY"])
    system = Path("prompt_system.txt").read_text(encoding="utf-8")
    disclaimer = Path("disclaimer.txt").read_text(encoding="utf-8")
    urls = [
    u.strip()
    for u in Path("urls.txt").read_text(encoding="utf-8").splitlines()
    if u.strip() and not u.startswith("#")
]

    for i, url in enumerate(urls, 1):
        data = scrape(url)
        prompt = f"""[상품 링크]\n{data['url']}\n
[상품 제목]\n{data['title']}\n
[원문 텍스트]\n{data['raw_text']}\n
[disclaimer]\n{disclaimer}
"""
        res = client.models.generate_content(
            model="models/gemini-2.5-flash",
            contents=prompt,
            config={"system_instruction": system, "temperature": 0.2},
        )
        fname = re.sub(r'[\\/:*?"<>|]+', '_', data['title'])[:80] or f"product_{i}"
        Path(f"output/{fname}.txt").write_text(res.text or "", encoding="utf-8")

if __name__ == "__main__":
    main()
