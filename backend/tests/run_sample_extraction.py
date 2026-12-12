import json
import sys
from pathlib import Path

backend_dir = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(backend_dir))

from app.services.pdf_service import pdf_service

def main():
    sample_path = backend_dir / "tests" / "samples" / "mrpl_sample_sop.pdf"
    print(f"Loading sample PDF from: {sample_path}")

    res = pdf_service.extract_text_from_file(sample_path)

    print("\n--- EXTRACTION SUMMARY ---")
    print(f"Filename:         {res.filename}")
    print(f"Total Pages:      {res.total_pages}")
    print(f"Total Characters: {res.total_characters}")
    print(f"Total Words:      {res.total_words}")
    print(f"Status:           {res.status}")
    print(f"Metadata:         {res.metadata}")

    print("\n--- PAGE-BY-PAGE CITATIONS ---")
    for page in res.pages:
        print(f"\n[PAGE {page.page_number}] ({page.char_count} chars, {page.word_count} words):")
        print(page.text)

if __name__ == "__main__":
    main()
