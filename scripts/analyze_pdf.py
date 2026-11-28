import sys

import pdfplumber
from pdfplumber.page import Page

pdf_path = sys.argv[1] if len(sys.argv) > 1 else "tages_news.pdf"

with pdfplumber.open(pdf_path) as pdf:
    page: Page = pdf.pages[0]
    text: str = page.extract_text()
    print("--- TEXT ---")
    print(text)
    print("--- TABLES ---")
    for table in page.extract_tables():
        print(table)
