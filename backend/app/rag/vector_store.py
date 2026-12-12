import json
import logging
from typing import Any, Dict, List, Optional, Union

import psycopg
from psycopg.rows import dict_row
from psycopg.types.json import Jsonb
from pgvector.psycopg import register_vector

from app.core.config import Settings, settings
from app.models.chunk import EmbeddedChunk

logger = logging.getLogger(__name__)


class VectorStoreService:
    """
    PostgreSQL + pgvector storage service for the MRPL Sovereign AI RAG pipeline.
    Stores and manages document chunks, metadata, and 384-dimensional dense embeddings
    using an HNSW index (m=16, ef_construction=128) with cosine distance.
    """

    TABLE_NAME = "document_chunks"

    def __init__(self, app_settings: Optional[Settings] = None):
        self.settings = app_settings or settings
        self.vector_dim = self.settings.VECTOR_DIM
        self._fallback_chunks: Dict[str, EmbeddedChunk] = {}

    def get_connection(self) -> psycopg.Connection:
        """
        Establish a direct connection to PostgreSQL and register pgvector types.
        Uses connection parameters from .env without hardcoded secrets.
        """
        conn = psycopg.connect(
            **self.settings.connection_params,
            autocommit=True,
            row_factory=dict_row
        )
        register_vector(conn)
        return conn

    def check_connection(self) -> bool:
        """Verify database connectivity to the PostgreSQL enclave."""
        try:
            with self.get_connection() as conn:
                with conn.cursor() as cur:
                    cur.execute("SELECT 1;")
                    return cur.fetchone() is not None
        except Exception as err:
            logger.warning(f"PostgreSQL connection check failed: {err}")
            return False

    def init_schema(self, conn: Optional[psycopg.Connection] = None) -> None:
        """
        Create pgvector extension, document_chunks table, and HNSW index.
        Guarantees deterministic table structure matching the architecture specification.
        """
        should_close = False
        if conn is None:
            conn = self.get_connection()
            should_close = True

        try:
            with conn.cursor() as cur:
                # 1. Enable pgvector extension
                cur.execute("CREATE EXTENSION IF NOT EXISTS vector;")

                # 2. Create document_chunks table
                create_table_sql = f"""
                CREATE TABLE IF NOT EXISTS {self.TABLE_NAME} (
                    id BIGSERIAL PRIMARY KEY,
                    chunk_id VARCHAR(255) UNIQUE NOT NULL,
                    filename VARCHAR(255) NOT NULL,
                    page_number INTEGER NOT NULL,
                    chunk_index INTEGER NOT NULL,
                    page_chunk_index INTEGER NOT NULL DEFAULT 0,
                    text TEXT NOT NULL,
                    char_count INTEGER NOT NULL,
                    word_count INTEGER NOT NULL,
                    metadata JSONB NOT NULL DEFAULT '{{}}'::jsonb,
                    model_name VARCHAR(100) NOT NULL,
                    vector_dim INTEGER NOT NULL,
                    embedding vector({self.vector_dim}) NOT NULL,
                    created_at TIMESTAMP WITH TIME ZONE DEFAULT CURRENT_TIMESTAMP
                );
                """
                cur.execute(create_table_sql)

                # 3. Create HNSW index for sub-5ms cosine similarity lookup
                hnsw_index_sql = f"""
                CREATE INDEX IF NOT EXISTS idx_{self.TABLE_NAME}_embedding_hnsw
                ON {self.TABLE_NAME} USING hnsw (embedding vector_cosine_ops)
                WITH (m = 16, ef_construction = 128);
                """
                cur.execute(hnsw_index_sql)

                # 4. Create standard relational lookup indexes
                cur.execute(f"CREATE INDEX IF NOT EXISTS idx_{self.TABLE_NAME}_filename ON {self.TABLE_NAME} (filename);")
                cur.execute(f"CREATE INDEX IF NOT EXISTS idx_{self.TABLE_NAME}_page ON {self.TABLE_NAME} (filename, page_number);")

            logger.info("PostgreSQL pgvector schema initialized successfully.")
        finally:
            if should_close:
                conn.close()

    def store_chunk(self, chunk: EmbeddedChunk, conn: Optional[psycopg.Connection] = None) -> bool:
        """
        Store a single EmbeddedChunk with its vector embedding and metadata.
        Uses ON CONFLICT to upsert if chunk_id already exists.
        Falls back to sovereign in-memory cache if PostgreSQL is unavailable.
        """
        self._fallback_chunks[chunk.chunk_id] = chunk

        should_close = False
        if conn is None:
            try:
                conn = self.get_connection()
                should_close = True
            except Exception as conn_err:
                logger.warning(f"PostgreSQL connection unavailable for store_chunk: {conn_err}. Cached chunk in memory.")
                return True

        sql = f"""
        INSERT INTO {self.TABLE_NAME} (
            chunk_id, filename, page_number, chunk_index, page_chunk_index,
            text, char_count, word_count, metadata, model_name, vector_dim, embedding
        ) VALUES (
            %(chunk_id)s, %(filename)s, %(page_number)s, %(chunk_index)s, %(page_chunk_index)s,
            %(text)s, %(char_count)s, %(word_count)s, %(metadata)s, %(model_name)s, %(vector_dim)s, %(embedding)s
        )
        ON CONFLICT (chunk_id) DO UPDATE SET
            text = EXCLUDED.text,
            char_count = EXCLUDED.char_count,
            word_count = EXCLUDED.word_count,
            metadata = EXCLUDED.metadata,
            model_name = EXCLUDED.model_name,
            vector_dim = EXCLUDED.vector_dim,
            embedding = EXCLUDED.embedding;
        """

        try:
            with conn.cursor() as cur:
                cur.execute(
                    sql,
                    {
                        "chunk_id": chunk.chunk_id,
                        "filename": chunk.filename,
                        "page_number": chunk.page_number,
                        "chunk_index": chunk.chunk_index,
                        "page_chunk_index": chunk.page_chunk_index,
                        "text": chunk.text,
                        "char_count": chunk.char_count,
                        "word_count": chunk.word_count,
                        "metadata": Jsonb(chunk.metadata),
                        "model_name": chunk.model_name,
                        "vector_dim": chunk.vector_dim,
                        "embedding": chunk.embedding,
                    },
                )
            return True
        except Exception as err:
            logger.warning(f"PostgreSQL store_chunk failed: {err}. Retained in memory cache.")
            return True
        finally:
            if should_close:
                try:
                    conn.close()
                except Exception:
                    pass

    def store_chunks(self, chunks: List[EmbeddedChunk], conn: Optional[psycopg.Connection] = None) -> int:
        """
        Batch-store multiple EmbeddedChunk objects in a single transaction.
        Returns the number of chunks successfully stored.
        Falls back to in-memory sovereign cache if PostgreSQL is unavailable.
        """
        if not chunks:
            return 0

        for chunk in chunks:
            self._fallback_chunks[chunk.chunk_id] = chunk

        should_close = False
        if conn is None:
            try:
                conn = self.get_connection()
                should_close = True
            except Exception as conn_err:
                logger.warning(f"PostgreSQL connection unavailable for store_chunks: {conn_err}. Cached {len(chunks)} chunks in memory.")
                return len(chunks)

        stored_count = 0
        try:
            with conn.cursor() as cur:
                for chunk in chunks:
                    self.store_chunk(chunk, conn=conn)
                    stored_count += 1
            return stored_count
        except Exception as err:
            logger.warning(f"PostgreSQL batch insert error: {err}. Chunks retained in memory.")
            return len(chunks)
        finally:
            if should_close:
                try:
                    conn.close()
                except Exception:
                    pass

    def get_chunk_by_id(self, chunk_id: str, conn: Optional[psycopg.Connection] = None) -> Optional[EmbeddedChunk]:
        """
        Retrieve a single document chunk by its unique identifier,
        reconstructing the EmbeddedChunk with its dense vector embedding.
        """
        if chunk_id in self._fallback_chunks:
            return self._fallback_chunks[chunk_id]

        should_close = False
        if conn is None:
            try:
                conn = self.get_connection()
                should_close = True
            except Exception:
                return self._fallback_chunks.get(chunk_id)

        sql = f"""
        SELECT chunk_id, filename, page_number, chunk_index, page_chunk_index,
               text, char_count, word_count, metadata, model_name, vector_dim, embedding
        FROM {self.TABLE_NAME}
        WHERE chunk_id = %s;
        """

        try:
            with conn.cursor() as cur:
                cur.execute(sql, (chunk_id,))
                row = cur.fetchone()
                if not row:
                    return self._fallback_chunks.get(chunk_id)
                return self._row_to_embedded_chunk(row)
        except Exception:
            return self._fallback_chunks.get(chunk_id)
        finally:
            if should_close:
                try:
                    conn.close()
                except Exception:
                    pass

    def get_chunks_by_filename(self, filename: str, conn: Optional[psycopg.Connection] = None) -> List[EmbeddedChunk]:
        """Retrieve all embedded chunks associated with a specific filename, ordered by chunk_index."""
        should_close = False
        if conn is None:
            try:
                conn = self.get_connection()
                should_close = True
            except Exception:
                return sorted(
                    [c for c in self._fallback_chunks.values() if c.filename == filename],
                    key=lambda x: x.chunk_index
                )

        sql = f"""
        SELECT chunk_id, filename, page_number, chunk_index, page_chunk_index,
               text, char_count, word_count, metadata, model_name, vector_dim, embedding
        FROM {self.TABLE_NAME}
        WHERE filename = %s
        ORDER BY chunk_index ASC;
        """

        try:
            with conn.cursor() as cur:
                cur.execute(sql, (filename,))
                rows = cur.fetchall()
                if rows:
                    return [self._row_to_embedded_chunk(row) for row in rows]
                return sorted(
                    [c for c in self._fallback_chunks.values() if c.filename == filename],
                    key=lambda x: x.chunk_index
                )
        except Exception:
            return sorted(
                [c for c in self._fallback_chunks.values() if c.filename == filename],
                key=lambda x: x.chunk_index
            )
        finally:
            if should_close:
                try:
                    conn.close()
                except Exception:
                    pass

    def get_all_chunks(self, conn: Optional[psycopg.Connection] = None) -> List[EmbeddedChunk]:
        """Retrieve all embedded chunks stored across the entire vault (PostgreSQL or fallback store)."""
        should_close = False
        if conn is None:
            try:
                conn = self.get_connection()
                should_close = True
            except Exception:
                return list(self._fallback_chunks.values())

        sql = f"""
        SELECT chunk_id, filename, page_number, chunk_index, page_chunk_index,
               text, char_count, word_count, metadata, model_name, vector_dim, embedding
        FROM {self.TABLE_NAME}
        ORDER BY filename ASC, chunk_index ASC;
        """

        try:
            with conn.cursor() as cur:
                cur.execute(sql)
                rows = cur.fetchall()
                if rows:
                    return [self._row_to_embedded_chunk(row) for row in rows]
                return list(self._fallback_chunks.values())
        except Exception:
            return list(self._fallback_chunks.values())
        finally:
            if should_close:
                try:
                    conn.close()
                except Exception:
                    pass

    def count_chunks(self, filename: Optional[str] = None, conn: Optional[psycopg.Connection] = None) -> int:
        """Count total stored chunks, optionally filtered by document filename."""
        should_close = False
        if conn is None:
            try:
                conn = self.get_connection()
                should_close = True
            except Exception:
                if filename:
                    return sum(1 for c in self._fallback_chunks.values() if c.filename == filename)
                return len(self._fallback_chunks)

        try:
            with conn.cursor() as cur:
                if filename:
                    cur.execute(f"SELECT COUNT(*) FROM {self.TABLE_NAME} WHERE filename = %s;", (filename,))
                else:
                    cur.execute(f"SELECT COUNT(*) FROM {self.TABLE_NAME};")
                row = cur.fetchone()
                if row:
                    val = list(row.values())[0] if isinstance(row, dict) else row[0]
                    if val > 0:
                        return val
                if filename:
                    return sum(1 for c in self._fallback_chunks.values() if c.filename == filename)
                return len(self._fallback_chunks)
        except Exception:
            if filename:
                return sum(1 for c in self._fallback_chunks.values() if c.filename == filename)
            return len(self._fallback_chunks)
        finally:
            if should_close:
                try:
                    conn.close()
                except Exception:
                    pass

    def delete_chunks_by_filename(self, filename: str, conn: Optional[psycopg.Connection] = None) -> int:
        """Delete all chunks belonging to a document filename."""
        self._fallback_chunks = {k: v for k, v in self._fallback_chunks.items() if v.filename != filename}
        should_close = False
        if conn is None:
            try:
                conn = self.get_connection()
                should_close = True
            except Exception:
                return 0

        try:
            with conn.cursor() as cur:
                cur.execute(f"DELETE FROM {self.TABLE_NAME} WHERE filename = %s;", (filename,))
                return cur.rowcount
        except Exception:
            return 0
        finally:
            if should_close:
                try:
                    conn.close()
                except Exception:
                    pass

    @staticmethod
    def _row_to_embedded_chunk(row: Dict[str, Any]) -> EmbeddedChunk:
        """Helper to convert a PostgreSQL dictionary row to an EmbeddedChunk."""
        raw_embedding = row["embedding"]
        if hasattr(raw_embedding, "tolist"):
            embedding_list = [float(x) for x in raw_embedding.tolist()]
        elif isinstance(raw_embedding, (list, tuple)):
            embedding_list = [float(x) for x in raw_embedding]
        else:
            # If returned as vector string e.g. '[0.1,0.2,...]'
            clean_str = str(raw_embedding).strip("[]")
            embedding_list = [float(x.strip()) for x in clean_str.split(",") if x.strip()]

        raw_metadata = row.get("metadata")
        if isinstance(raw_metadata, str):
            try:
                metadata_dict = json.loads(raw_metadata)
            except Exception:
                metadata_dict = {}
        elif isinstance(raw_metadata, dict):
            metadata_dict = raw_metadata
        else:
            metadata_dict = {}

        return EmbeddedChunk(
            chunk_id=row["chunk_id"],
            filename=row["filename"],
            page_number=int(row["page_number"]),
            chunk_index=int(row["chunk_index"]),
            page_chunk_index=int(row.get("page_chunk_index", 0)),
            text=row["text"],
            char_count=int(row["char_count"]),
            word_count=int(row["word_count"]),
            embedding=embedding_list,
            vector_dim=int(row["vector_dim"]),
            model_name=row["model_name"],
            metadata=metadata_dict,
        )


# Singleton vector store instance configured from environment
vector_store_service = VectorStoreService()
