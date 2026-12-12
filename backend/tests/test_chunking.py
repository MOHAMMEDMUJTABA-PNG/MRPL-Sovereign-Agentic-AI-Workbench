import io
import sys
import unittest
from pathlib import Path

# Ensure backend directory is in sys.path
backend_dir = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(backend_dir))

from fastapi.testclient import TestClient

from app.main import app
from app.models.chunk import ChunkingResult, DocumentChunk
from app.models.document import PDFExtractionResponse, PageExtraction
from app.rag.ingestion import DocumentChunker, document_chunker


class TestDocumentChunking(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.client = TestClient(app)
        cls.sample_pdf_path = backend_dir / "tests" / "samples" / "mrpl_sample_sop.pdf"
        if not cls.sample_pdf_path.exists():
            from tests.create_sample_pdf import create_sample_mrpl_pdf
            create_sample_mrpl_pdf(cls.sample_pdf_path)

        cls.sample_pdf_bytes = cls.sample_pdf_path.read_bytes()

    def test_chunk_sample_pdf_file(self):
        """Verify chunking a real 3-page PDF file on disk."""
        result = document_chunker.chunk_pdf_file(self.sample_pdf_path, chunk_size=500, chunk_overlap=50)

        self.assertIsInstance(result, ChunkingResult)
        self.assertEqual(result.filename, "mrpl_sample_sop.pdf")
        self.assertEqual(result.total_pages, 3)
        self.assertGreaterEqual(result.total_chunks, 3)
        self.assertEqual(result.status, "success")
        self.assertEqual(result.chunk_size, 500)
        self.assertEqual(result.chunk_overlap, 50)

        # Verify all chunks have required structured fields
        for idx, chunk in enumerate(result.chunks):
            self.assertIsInstance(chunk, DocumentChunk)
            self.assertEqual(chunk.chunk_index, idx)
            self.assertEqual(chunk.filename, "mrpl_sample_sop.pdf")
            self.assertIn(chunk.page_number, [1, 2, 3])
            self.assertGreater(chunk.char_count, 0)
            self.assertGreater(chunk.word_count, 0)
            self.assertTrue(len(chunk.text) > 0)
            self.assertIn("citation", chunk.metadata)
            self.assertIn(f"Page {chunk.page_number}", chunk.metadata["citation"])
            self.assertEqual(chunk.metadata.get("Title"), "MRPL Hydrocracker Unit SOP")

    def test_chunk_page_citations_accuracy(self):
        """Verify that chunks accurately map to their respective page numbers."""
        result = document_chunker.chunk_pdf_file(self.sample_pdf_path)

        # Group chunks by page number
        page_chunks = {}
        for chunk in result.chunks:
            page_chunks.setdefault(chunk.page_number, []).append(chunk)

        self.assertIn(1, page_chunks)
        self.assertIn(2, page_chunks)
        self.assertIn(3, page_chunks)

        # Page 1 must contain H2S safety protocols
        p1_combined = " ".join(c.text for c in page_chunks[1])
        self.assertIn("Hydrogen Sulfide H2S", p1_combined)
        self.assertIn("10 ppm", p1_combined)

        # Page 2 must contain Centrifugal Pump P-101 specs
        p2_combined = " ".join(c.text for c in page_chunks[2])
        self.assertIn("Centrifugal Feed Pump P-101", p2_combined)
        self.assertIn("142 bar", p2_combined)

        # Page 3 must contain ESD and Flare Stack info
        p3_combined = " ".join(c.text for c in page_chunks[3])
        self.assertIn("Emergency Shutdown", p3_combined)
        self.assertIn("Flare Stack FS-201", p3_combined)

    def test_handle_empty_page_safely(self):
        """Verify that empty pages do not crash the chunker and produce no empty chunks."""
        mock_extraction = PDFExtractionResponse(
            filename="test_empty_pages.pdf",
            total_pages=3,
            total_characters=100,
            total_words=15,
            pages=[
                PageExtraction(page_number=1, text="   ", char_count=0, word_count=0),
                PageExtraction(
                    page_number=2,
                    text="MRPL Unit 4 Boiler Feed Water Pump Baseline Telemetry.",
                    char_count=54,
                    word_count=8,
                ),
                PageExtraction(page_number=3, text="", char_count=0, word_count=0),
            ],
            full_text="MRPL Unit 4 Boiler Feed Water Pump Baseline Telemetry.",
            metadata={"Author": "Diagnostics Team"},
        )

        result = document_chunker.chunk_extraction_result(mock_extraction)

        self.assertEqual(result.total_chunks, 1)
        self.assertEqual(result.chunks[0].page_number, 2)
        self.assertEqual(result.chunks[0].chunk_index, 0)
        self.assertIn("Boiler Feed Water Pump", result.chunks[0].text)

    def test_handle_short_page_safely(self):
        """Verify that very short pages are preserved as atomic chunks and not discarded."""
        mock_extraction = PDFExtractionResponse(
            filename="short_page_doc.pdf",
            total_pages=1,
            total_characters=25,
            total_words=4,
            pages=[
                PageExtraction(
                    page_number=1,
                    text="DCS Alert: Valve XV-09 closed.",
                    char_count=30,
                    word_count=5,
                )
            ],
            full_text="DCS Alert: Valve XV-09 closed.",
            metadata={},
        )

        result = document_chunker.chunk_extraction_result(mock_extraction, chunk_size=500)

        self.assertEqual(result.total_chunks, 1)
        self.assertEqual(result.chunks[0].text, "DCS Alert: Valve XV-09 closed.")
        self.assertEqual(result.chunks[0].page_number, 1)
        self.assertEqual(result.chunks[0].chunk_index, 0)

    def test_long_page_splitting_with_overlap(self):
        """Verify that long page content is split into multiple chunks with overlap preserving page number."""
        long_paragraph = (
            "Mangalore Refinery and Petrochemicals Limited operating standard ISO 10816-3. "
            "Continuous vibration velocity rms monitoring for class IV rotating machinery. "
            "Alarm threshold is set at 4.5 mm/s and trip threshold is set at 7.1 mm/s. "
        ) * 10  # ~1600 characters

        mock_extraction = PDFExtractionResponse(
            filename="long_manual.pdf",
            total_pages=1,
            total_characters=len(long_paragraph),
            total_words=len(long_paragraph.split()),
            pages=[
                PageExtraction(
                    page_number=42,
                    text=long_paragraph,
                    char_count=len(long_paragraph),
                    word_count=len(long_paragraph.split()),
                )
            ],
            full_text=long_paragraph,
            metadata={"Title": "Vibration Standard"},
        )

        result = document_chunker.chunk_extraction_result(
            mock_extraction, chunk_size=300, chunk_overlap=50
        )

        self.assertGreater(result.total_chunks, 3)
        for idx, chunk in enumerate(result.chunks):
            self.assertEqual(chunk.page_number, 42)
            self.assertEqual(chunk.chunk_index, idx)
            self.assertEqual(chunk.page_chunk_index, idx)
            self.assertIn("ISO 10816", chunk.text)

    def test_fastapi_chunk_endpoint(self):
        """Test POST /api/v1/documents/chunk endpoint with valid PDF upload."""
        files = {
            "file": ("mrpl_sample_sop.pdf", io.BytesIO(self.sample_pdf_bytes), "application/pdf")
        }
        params = {"chunk_size": 400, "chunk_overlap": 40}

        response = self.client.post("/api/v1/documents/chunk", files=files, params=params)

        self.assertEqual(response.status_code, 200)
        data = response.json()

        self.assertEqual(data["filename"], "mrpl_sample_sop.pdf")
        self.assertEqual(data["status"], "success")
        self.assertEqual(data["chunk_size"], 400)
        self.assertEqual(data["chunk_overlap"], 40)
        self.assertGreaterEqual(data["total_chunks"], 3)

        # Check chunk structure
        first_chunk = data["chunks"][0]
        self.assertIn("chunk_id", first_chunk)
        self.assertIn("chunk_index", first_chunk)
        self.assertIn("page_number", first_chunk)
        self.assertIn("filename", first_chunk)
        self.assertIn("text", first_chunk)
        self.assertIn("metadata", first_chunk)
        self.assertEqual(first_chunk["page_number"], 1)

    def test_fastapi_chunk_endpoint_invalid_file(self):
        """Test POST /api/v1/documents/chunk with invalid file returns HTTP 400."""
        files = {
            "file": ("corrupted.pdf", io.BytesIO(b"NOT A VALID PDF FILE"), "application/pdf")
        }
        response = self.client.post("/api/v1/documents/chunk", files=files)

        self.assertEqual(response.status_code, 400)
        data = response.json()
        self.assertEqual(data["detail"]["error"], "INVALID_PDF")


if __name__ == "__main__":
    unittest.main()
