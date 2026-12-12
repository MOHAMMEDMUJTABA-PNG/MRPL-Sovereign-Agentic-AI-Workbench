import io
import math
import sys
import unittest
from pathlib import Path

# Ensure backend root is on sys.path
backend_dir = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(backend_dir))

from fastapi.testclient import TestClient

from app.main import app
from app.models.chunk import DocumentChunk, EmbeddedChunk, EmbeddingResult
from app.rag.embeddings import EmbeddingService, embedding_service
from app.rag.ingestion import document_chunker


class TestEmbeddingPipeline(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.client = TestClient(app)
        cls.sample_pdf_path = backend_dir / "tests" / "samples" / "mrpl_sample_sop.pdf"
        if not cls.sample_pdf_path.exists():
            from tests.create_sample_pdf import create_sample_mrpl_pdf
            create_sample_mrpl_pdf(cls.sample_pdf_path)

        cls.sample_pdf_bytes = cls.sample_pdf_path.read_bytes()

    def test_embed_query_dimension_and_normalization(self):
        """Verify that single query embedding generates a 384-dimensional normalized vector."""
        vec = embedding_service.embed_query("MRPL Hydrocracker Unit P-101 vibration")

        self.assertIsInstance(vec, list)
        self.assertEqual(len(vec), 384)

        # Check all elements are valid floats
        for val in vec:
            self.assertIsInstance(val, float)
            self.assertFalse(math.isnan(val))
            self.assertFalse(math.isinf(val))

        # Check vector is normalized (unit length, sum of squares approx 1.0)
        magnitude = math.sqrt(sum(x * x for x in vec))
        self.assertAlmostEqual(magnitude, 1.0, places=3)

    def test_embed_empty_query(self):
        """Verify that empty or whitespace-only query safely returns zero vector."""
        vec = embedding_service.embed_query("   ")
        self.assertEqual(len(vec), 384)
        self.assertEqual(sum(vec), 0.0)

    def test_embed_chunks_preserves_metadata(self):
        """Verify that chunk metadata (filename, page number, chunk index, text, citations) is preserved."""
        chunking_res = document_chunker.chunk_pdf_file(self.sample_pdf_path, chunk_size=500, chunk_overlap=50)
        self.assertGreater(len(chunking_res.chunks), 0)

        embedded_chunks = embedding_service.embed_chunks(chunking_res.chunks)

        self.assertEqual(len(embedded_chunks), len(chunking_res.chunks))

        for idx, ec in enumerate(embedded_chunks):
            self.assertIsInstance(ec, EmbeddedChunk)
            self.assertEqual(ec.chunk_index, idx)
            self.assertEqual(ec.filename, "mrpl_sample_sop.pdf")
            self.assertIn(ec.page_number, [1, 2, 3])
            self.assertEqual(ec.vector_dim, 384)
            self.assertEqual(len(ec.embedding), 384)
            self.assertEqual(ec.model_name, "sentence-transformers/all-MiniLM-L6-v2")
            self.assertTrue(len(ec.text) > 0)
            self.assertIn("citation", ec.metadata)
            self.assertIn(f"Page {ec.page_number}", ec.metadata["citation"])

    def test_embed_chunking_result(self):
        """Verify end-to-end chunking result embedding."""
        chunking_res = document_chunker.chunk_pdf_file(self.sample_pdf_path)
        res = embedding_service.embed_chunking_result(chunking_res)

        self.assertIsInstance(res, EmbeddingResult)
        self.assertEqual(res.filename, "mrpl_sample_sop.pdf")
        self.assertEqual(res.vector_dim, 384)
        self.assertEqual(res.model_name, "sentence-transformers/all-MiniLM-L6-v2")
        self.assertEqual(res.status, "success")
        self.assertEqual(res.total_chunks, len(res.chunks))

    def test_fastapi_embed_endpoint_valid(self):
        """Test POST /api/v1/documents/embed with valid PDF file."""
        files = {
            "file": ("mrpl_sample_sop.pdf", io.BytesIO(self.sample_pdf_bytes), "application/pdf")
        }
        params = {"chunk_size": 400, "chunk_overlap": 40}

        response = self.client.post("/api/v1/documents/embed", files=files, params=params)

        self.assertEqual(response.status_code, 200)
        data = response.json()

        self.assertEqual(data["filename"], "mrpl_sample_sop.pdf")
        self.assertEqual(data["vector_dim"], 384)
        self.assertEqual(data["model_name"], "sentence-transformers/all-MiniLM-L6-v2")
        self.assertEqual(data["status"], "success")
        self.assertGreaterEqual(data["total_chunks"], 3)

        first_chunk = data["chunks"][0]
        self.assertIn("embedding", first_chunk)
        self.assertEqual(len(first_chunk["embedding"]), 384)
        self.assertEqual(first_chunk["page_number"], 1)
        self.assertEqual(first_chunk["filename"], "mrpl_sample_sop.pdf")

    def test_fastapi_embed_endpoint_invalid_file(self):
        """Test POST /api/v1/documents/embed with corrupted file returns HTTP 400."""
        files = {
            "file": ("corrupted.pdf", io.BytesIO(b"NOT A VALID PDF FILE"), "application/pdf")
        }
        response = self.client.post("/api/v1/documents/embed", files=files)

        self.assertEqual(response.status_code, 400)
        data = response.json()
        self.assertEqual(data["detail"]["error"], "INVALID_PDF")


if __name__ == "__main__":
    unittest.main()
