import logging
from pathlib import Path
from typing import Any, Dict, List, Optional, Union

from sentence_transformers import SentenceTransformer

from app.models.chunk import ChunkingResult, DocumentChunk, EmbeddedChunk, EmbeddingResult
from app.rag.ingestion import document_chunker

logger = logging.getLogger(__name__)


class EmbeddingService:
    """
    RAG embedding service converting document chunks into dense vector embeddings.
    Runs 100% locally and air-gapped using Sentence Transformers.
    """

    DEFAULT_MODEL_NAME = "sentence-transformers/all-MiniLM-L6-v2"
    DEFAULT_VECTOR_DIM = 384

    def __init__(self, model_name: str = DEFAULT_MODEL_NAME):
        self.model_name = model_name
        self.vector_dim = self.DEFAULT_VECTOR_DIM
        self._model: Optional[SentenceTransformer] = None

    @property
    def model(self) -> SentenceTransformer:
        """Lazy load the SentenceTransformer model on first usage."""
        if self._model is None:
            logger.info(f"Loading local embedding model: {self.model_name}")
            self._model = SentenceTransformer(self.model_name)
            # Infer actual dimensionality from model
            if hasattr(self._model, "get_embedding_dimension"):
                sample_dim = self._model.get_embedding_dimension()
            elif hasattr(self._model, "get_sentence_embedding_dimension"):
                sample_dim = self._model.get_sentence_embedding_dimension()
            else:
                sample_dim = self.DEFAULT_VECTOR_DIM

            if sample_dim:
                self.vector_dim = int(sample_dim)
            logger.info(f"Local embedding model loaded successfully. Vector dimension: {self.vector_dim}")
        return self._model

    def embed_query(self, query: str) -> List[float]:
        """
        Embed a single search/chat query string into a normalized dense vector.

        Args:
            query: User prompt or retrieval search string.

        Returns:
            List[float]: 384-dimensional dense embedding vector.
        """
        if not query or not query.strip():
            # Return zero vector for empty query
            return [0.0] * self.vector_dim

        vec = self.model.encode(
            query.strip(),
            normalize_embeddings=True,
            show_progress_bar=False,
        )
        return vec.tolist()

    def embed_chunks(
        self,
        chunks: List[DocumentChunk],
        batch_size: int = 32,
    ) -> List[EmbeddedChunk]:
        """
        Convert a list of DocumentChunk instances into EmbeddedChunk objects with dense vector embeddings.
        Preserves all source metadata (filename, page number, chunk index, text, citation).

        Args:
            chunks: List of DocumentChunk from the chunking stage.
            batch_size: Batch size for model inference.

        Returns:
            List[EmbeddedChunk]: Chunks enriched with embedding vectors.
        """
        if not chunks:
            return []

        texts = [chunk.text for chunk in chunks]

        logger.debug(f"Generating embeddings for {len(texts)} chunks using {self.model_name}...")
        raw_embeddings = self.model.encode(
            texts,
            batch_size=batch_size,
            normalize_embeddings=True,
            show_progress_bar=False,
        )

        embedded_chunks: List[EmbeddedChunk] = []
        for chunk, vec in zip(chunks, raw_embeddings):
            embedded_chunks.append(
                EmbeddedChunk(
                    chunk_id=chunk.chunk_id,
                    chunk_index=chunk.chunk_index,
                    page_chunk_index=chunk.page_chunk_index,
                    filename=chunk.filename,
                    page_number=chunk.page_number,
                    text=chunk.text,
                    char_count=chunk.char_count,
                    word_count=chunk.word_count,
                    source_type=getattr(chunk, "source_type", "text"),
                    embedding=vec.tolist(),
                    vector_dim=self.vector_dim,
                    model_name=self.model_name,
                    metadata=chunk.metadata,
                )
            )

        return embedded_chunks

    def embed_chunking_result(
        self,
        chunking_result: ChunkingResult,
        batch_size: int = 32,
    ) -> EmbeddingResult:
        """
        Embed all chunks within a ChunkingResult.

        Args:
            chunking_result: ChunkingResult output from DocumentChunker.
            batch_size: Batch size for model inference.

        Returns:
            EmbeddingResult containing embedded chunks and summary metadata.
        """
        embedded_chunks = self.embed_chunks(chunking_result.chunks, batch_size=batch_size)

        return EmbeddingResult(
            filename=chunking_result.filename,
            total_chunks=len(embedded_chunks),
            vector_dim=self.vector_dim,
            model_name=self.model_name,
            chunks=embedded_chunks,
            status="success",
        )

    def embed_pdf_file(
        self,
        file_path: Union[str, Path],
        chunk_size: Optional[int] = None,
        chunk_overlap: Optional[int] = None,
    ) -> EmbeddingResult:
        """Convenience end-to-end method: extract -> chunk -> embed a local PDF file."""
        chunking_result = document_chunker.chunk_pdf_file(
            file_path, chunk_size=chunk_size, chunk_overlap=chunk_overlap
        )
        return self.embed_chunking_result(chunking_result)


# Singleton instance for application-wide service usage
embedding_service = EmbeddingService()
