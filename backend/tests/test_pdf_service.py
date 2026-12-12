import io
import sys
import unittest
from pathlib import Path

# Ensure backend root is on sys.path
backend_dir = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(backend_dir))

from fastapi.testclient import TestClient

from app.main import app
from app.models.document import PDFExtractionResponse, PageExtraction
from app.services.pdf_service import InvalidPDFError, pdf_service


class TestPDFServiceAndUpload(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.client = TestClient(app)
        cls.sample_pdf_path = backend_dir / "tests" / "samples" / "mrpl_sample_sop.pdf"
        if not cls.sample_pdf_path.exists():
            from tests.create_sample_pdf import create_sample_mrpl_pdf
            create_sample_mrpl_pdf(cls.sample_pdf_path)

        cls.sample_pdf_bytes = cls.sample_pdf_path.read_bytes()

    def test_extract_text_from_file(self):
        """Test extraction directly from a local PDF file path."""
        result = pdf_service.extract_text_from_file(self.sample_pdf_path)

        self.assertIsInstance(result, PDFExtractionResponse)
        self.assertEqual(result.filename, "mrpl_sample_sop.pdf")
        self.assertEqual(result.total_pages, 3)
        self.assertEqual(result.status, "success")
        self.assertGreater(result.total_characters, 100)
        self.assertGreater(result.total_words, 20)

        # Verify page 1 citations and text
        page1 = result.pages[0]
        self.assertEqual(page1.page_number, 1)
        self.assertIn("Process Safety & Toxic Gas Protocols", page1.text)
        self.assertIn("Hydrogen Sulfide H2S", page1.text)
        self.assertIn("10 ppm", page1.text)
        self.assertGreater(page1.char_count, 0)
        self.assertGreater(page1.word_count, 0)

        # Verify page 2 citations and text
        page2 = result.pages[1]
        self.assertEqual(page2.page_number, 2)
        self.assertIn("Centrifugal Feed Pump P-101", page2.text)
        self.assertIn("142 bar", page2.text)
        self.assertIn("SKF 7314", page2.text)

        # Verify page 3 citations and text
        page3 = result.pages[2]
        self.assertEqual(page3.page_number, 3)
        self.assertIn("Emergency Shutdown & Isolation Matrix", page3.text)
        self.assertIn("XV-101 and XV-102", page3.text)
        self.assertIn("Flare Stack FS-201", page3.text)

        # Verify metadata
        self.assertEqual(result.metadata.get("Title"), "MRPL Hydrocracker Unit SOP")
        self.assertEqual(result.metadata.get("Author"), "MRPL Process Safety Team")

    def test_extract_text_from_bytes(self):
        """Test extraction from raw bytes."""
        result = pdf_service.extract_text_from_bytes(
            self.sample_pdf_bytes, filename="in_memory_doc.pdf"
        )
        self.assertEqual(result.filename, "in_memory_doc.pdf")
        self.assertEqual(result.total_pages, 3)
        self.assertIn("Process Safety", result.full_text)
        self.assertIn("Emergency Shutdown", result.full_text)

    def test_empty_bytes_raises_invalid_pdf_error(self):
        """Test that empty bytes trigger an InvalidPDFError."""
        with self.assertRaises(InvalidPDFError) as ctx:
            pdf_service.extract_text_from_bytes(b"", filename="empty.pdf")
        self.assertIn("is empty", str(ctx.exception))

    def test_non_pdf_bytes_raises_invalid_pdf_error(self):
        """Test that non-PDF content (plain text or binary) triggers InvalidPDFError."""
        non_pdf_data = b"This is a plain text file pretending to be a PDF."
        with self.assertRaises(InvalidPDFError) as ctx:
            pdf_service.extract_text_from_bytes(non_pdf_data, filename="fake.pdf")
        self.assertIn("not a valid PDF", str(ctx.exception))

    def test_fastapi_upload_endpoint_valid(self):
        """Test POST /api/v1/documents/upload with valid multi-page PDF."""
        files = {
            "file": ("mrpl_sample_sop.pdf", io.BytesIO(self.sample_pdf_bytes), "application/pdf")
        }
        response = self.client.post("/api/v1/documents/upload", files=files)

        self.assertEqual(response.status_code, 200)
        data = response.json()

        self.assertEqual(data["filename"], "mrpl_sample_sop.pdf")
        self.assertEqual(data["total_pages"], 3)
        self.assertEqual(data["status"], "success")
        self.assertEqual(len(data["pages"]), 3)

        # Verify page numbers are preserved
        self.assertEqual(data["pages"][0]["page_number"], 1)
        self.assertEqual(data["pages"][1]["page_number"], 2)
        self.assertEqual(data["pages"][2]["page_number"], 3)

        # Verify citation grounding text
        self.assertIn("Hydrogen Sulfide", data["pages"][0]["text"])
        self.assertIn("SKF 7314", data["pages"][1]["text"])
        self.assertIn("Flare Stack", data["pages"][2]["text"])

        # Verify saved file path
        self.assertIsNotNone(data.get("file_path"))
        self.assertTrue(Path(data["file_path"]).exists())

    def test_fastapi_upload_endpoint_invalid_file(self):
        """Test POST /api/v1/documents/upload with non-PDF content returns HTTP 400."""
        files = {
            "file": ("corrupted.pdf", io.BytesIO(b"NOT A REAL PDF CONTENT"), "application/pdf")
        }
        response = self.client.post("/api/v1/documents/upload", files=files)

        self.assertEqual(response.status_code, 400)
        data = response.json()
        self.assertIn("detail", data)
        self.assertEqual(data["detail"]["error"], "INVALID_PDF")

    def test_fastapi_upload_endpoint_wrong_extension(self):
        """Test POST /api/v1/documents/upload with non-PDF extension returns HTTP 400."""
        files = {
            "file": ("sample.docx", io.BytesIO(b"some docx content"), "application/octet-stream")
        }
        response = self.client.post("/api/v1/documents/upload", files=files)

        self.assertEqual(response.status_code, 400)
        data = response.json()
        self.assertEqual(data["detail"]["error"], "INVALID_PDF")

    def test_both_route_prefixes_work(self):
        """Test both /api/v1/documents/upload and /api/documents/upload endpoints."""
        files1 = {
            "file": ("sop.pdf", io.BytesIO(self.sample_pdf_bytes), "application/pdf")
        }
        files2 = {
            "file": ("sop.pdf", io.BytesIO(self.sample_pdf_bytes), "application/pdf")
        }

        res_v1 = self.client.post("/api/v1/documents/upload", files=files1)
        res_compat = self.client.post("/api/documents/upload", files=files2)

        self.assertEqual(res_v1.status_code, 200)
        self.assertEqual(res_compat.status_code, 200)
        self.assertEqual(res_v1.json()["total_pages"], res_compat.json()["total_pages"])

    def test_root_endpoint_preserved(self):
        """Test that root endpoint is preserved and operational."""
        response = self.client.get("/")
        self.assertEqual(response.status_code, 200)
        self.assertEqual(
            response.json(),
            {"message": "MRPL Backend is running", "status": "online"}
        )


if __name__ == "__main__":
    unittest.main()
