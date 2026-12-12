import io
import json
import sys
import unittest
from pathlib import Path
from unittest.mock import MagicMock, patch

# Ensure backend root is on sys.path
backend_dir = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(backend_dir))

from app.core.config import Settings, settings
from app.models.chunk import DocumentChunk, EmbeddedChunk
from app.rag.embeddings import embedding_service
from app.rag.vector_store import VectorStoreService, vector_store_service


class TestVectorStore(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        # Generate a real test chunk and embedding using the existing pipeline
        cls.sample_chunk = DocumentChunk(
            chunk_id="mrpl_sample_sop_pdf_p1_c0",
            chunk_index=0,
            page_chunk_index=0,
            filename="mrpl_sample_sop.pdf",
            page_number=1,
            text="Hydrogen Sulfide H2S continuous monitoring is active at Column D-104. PEL is 10 ppm.",
            char_count=87,
            word_count=14,
            metadata={
                "Title": "MRPL Hydrocracker Unit SOP",
                "Author": "MRPL Process Safety Team",
                "citation": "mrpl_sample_sop.pdf (Page 1)",
            },
        )
        embedded_list = embedding_service.embed_chunks([cls.sample_chunk])
        cls.embedded_chunk = embedded_list[0]

    def test_settings_and_environment_config(self):
        """Verify database settings load properly from environment without hardcoded secrets."""
        self.assertIsNotNone(settings.POSTGRES_HOST)
        self.assertIsNotNone(settings.POSTGRES_PORT)
        self.assertIsNotNone(settings.POSTGRES_DB)
        self.assertIsNotNone(settings.POSTGRES_USER)
        self.assertEqual(settings.VECTOR_DIM, 384)

        # Connection string should dynamically incorporate credentials
        conn_str = settings.connection_string
        self.assertTrue(conn_str.startswith("postgresql://"))
        self.assertIn(settings.POSTGRES_HOST, conn_str)
        self.assertIn(settings.POSTGRES_DB, conn_str)

    def test_embedding_vector_properties(self):
        """Confirm the embedded chunk has a valid 384-dimensional vector."""
        self.assertEqual(self.embedded_chunk.vector_dim, 384)
        self.assertEqual(len(self.embedded_chunk.embedding), 384)
        self.assertEqual(self.embedded_chunk.filename, "mrpl_sample_sop.pdf")
        self.assertEqual(self.embedded_chunk.page_number, 1)
        self.assertEqual(self.embedded_chunk.chunk_index, 0)

    def test_init_schema_ddl_generation(self):
        """Verify DDL execution for pgvector extension, table, and HNSW index."""
        mock_cursor = MagicMock()
        mock_conn = MagicMock()
        mock_conn.cursor.return_value.__enter__.return_value = mock_cursor

        vs = VectorStoreService()
        vs.init_schema(conn=mock_conn)

        # Verify extension, table, and HNSW index statements were executed
        executed_statements = [call[0][0] for call in mock_cursor.execute.call_args_list]
        self.assertTrue(any("CREATE EXTENSION IF NOT EXISTS vector" in s for s in executed_statements))
        self.assertTrue(any("CREATE TABLE IF NOT EXISTS document_chunks" in s for s in executed_statements))
        self.assertTrue(any("vector(384)" in s for s in executed_statements))
        self.assertTrue(any("USING hnsw" in s for s in executed_statements))
        self.assertTrue(any("vector_cosine_ops" in s for s in executed_statements))

    def test_store_and_retrieve_chunk_simulated(self):
        """Verify that an embedding can be stored and retrieved with exact metadata and vector preservation."""
        # Simulated database storage dict
        db_storage = {}

        class SimulatedCursor:
            def __init__(self):
                self.last_query = ""
                self.last_params = None
                self.rowcount = 0
                self._current_result = None

            def execute(self, query, params=None):
                self.last_query = query
                self.last_params = params

                if "INSERT INTO document_chunks" in query and params:
                    chunk_id = params["chunk_id"]
                    # Store as simulated DB row
                    db_storage[chunk_id] = {
                        "chunk_id": params["chunk_id"],
                        "filename": params["filename"],
                        "page_number": params["page_number"],
                        "chunk_index": params["chunk_index"],
                        "page_chunk_index": params["page_chunk_index"],
                        "text": params["text"],
                        "char_count": params["char_count"],
                        "word_count": params["word_count"],
                        "metadata": params["metadata"].obj if hasattr(params["metadata"], "obj") else params["metadata"],
                        "model_name": params["model_name"],
                        "vector_dim": params["vector_dim"],
                        "embedding": params["embedding"],
                    }
                    self.rowcount = 1
                elif "WHERE chunk_id = %s" in query and params:
                    self._current_result = db_storage.get(params[0])
                elif "COUNT(*)" in query:
                    self._current_result = {"count": len(db_storage)}

            def fetchone(self):
                return self._current_result

            def fetchall(self):
                return list(db_storage.values())

            def __enter__(self):
                return self

            def __exit__(self, exc_type, exc_val, exc_tb):
                pass

        mock_conn = MagicMock()
        mock_conn.cursor.side_effect = lambda: SimulatedCursor()

        vs = VectorStoreService()

        # 1. Store chunk
        success = vs.store_chunk(self.embedded_chunk, conn=mock_conn)
        self.assertTrue(success)

        # 2. Retrieve chunk by ID
        retrieved = vs.get_chunk_by_id(self.embedded_chunk.chunk_id, conn=mock_conn)

        self.assertIsNotNone(retrieved)
        self.assertIsInstance(retrieved, EmbeddedChunk)
        self.assertEqual(retrieved.chunk_id, "mrpl_sample_sop_pdf_p1_c0")
        self.assertEqual(retrieved.filename, "mrpl_sample_sop.pdf")
        self.assertEqual(retrieved.page_number, 1)
        self.assertEqual(retrieved.chunk_index, 0)
        self.assertEqual(retrieved.text, self.embedded_chunk.text)
        self.assertEqual(retrieved.vector_dim, 384)
        self.assertEqual(len(retrieved.embedding), 384)
        self.assertEqual(retrieved.metadata.get("citation"), "mrpl_sample_sop.pdf (Page 1)")
        self.assertEqual(retrieved.metadata.get("Title"), "MRPL Hydrocracker Unit SOP")

    def test_live_postgres_if_available(self):
        """If a real PostgreSQL instance is available on the configured port, test live storage."""
        if not vector_store_service.check_connection():
            self.skipTest("Local PostgreSQL service is not currently active on configured port. Simulated tests passed.")

        # If live database is online:
        vector_store_service.init_schema()
        stored = vector_store_service.store_chunk(self.embedded_chunk)
        self.assertTrue(stored)

        retrieved = vector_store_service.get_chunk_by_id(self.embedded_chunk.chunk_id)
        self.assertIsNotNone(retrieved)
        self.assertEqual(retrieved.chunk_id, self.embedded_chunk.chunk_id)
        self.assertEqual(len(retrieved.embedding), 384)


if __name__ == "__main__":
    unittest.main()
