from typing import Any, Dict, List
from pydantic import BaseModel, Field


class DocumentChunk(BaseModel):
    """Represents a discrete semantic chunk of a document for vectorization and citation grounding."""
    chunk_id: str = Field(..., description="Unique deterministic identifier for the chunk")
    chunk_index: int = Field(..., description="Global 0-based sequential index of the chunk in the document")
    page_chunk_index: int = Field(default=0, description="0-based index of the chunk within the specific page")
    filename: str = Field(..., description="Source document filename")
    page_number: int = Field(..., description="1-based page number where the chunk originates")
    text: str = Field(..., description="Extracted chunk text content")
    char_count: int = Field(..., description="Character count of the chunk")
    word_count: int = Field(..., description="Word count of the chunk")
    source_type: str = Field(default="text", description="Source type: 'text' (digital PDF) or 'ocr' (scanned/image)")
    metadata: Dict[str, Any] = Field(default_factory=dict, description="Metadata preserving citations, document attributes, and headers")


class ChunkingResult(BaseModel):
    """Structured response containing all generated document chunks and summary metrics."""
    filename: str = Field(..., description="Name of the source document")
    total_pages: int = Field(..., description="Total pages processed")
    total_chunks: int = Field(..., description="Total chunks generated")
    chunks: List[DocumentChunk] = Field(..., description="Ordered list of generated chunks with page citations")
    chunk_size: int = Field(..., description="Configured maximum chunk size in characters")
    chunk_overlap: int = Field(..., description="Configured chunk overlap in characters")
    status: str = Field(default="success", description="Status of the chunking operation")


class EmbeddedChunk(BaseModel):
    """Represents a document chunk combined with its dense vector embedding."""
    chunk_id: str = Field(..., description="Unique deterministic identifier for the chunk")
    chunk_index: int = Field(..., description="Global 0-based sequential index of the chunk in the document")
    page_chunk_index: int = Field(default=0, description="0-based index of the chunk within the specific page")
    filename: str = Field(..., description="Source document filename")
    page_number: int = Field(..., description="1-based page number where the chunk originates")
    text: str = Field(..., description="Extracted chunk text content")
    char_count: int = Field(..., description="Character count of the chunk")
    word_count: int = Field(..., description="Word count of the chunk")
    source_type: str = Field(default="text", description="Source type: 'text' (digital PDF) or 'ocr' (scanned/image)")
    embedding: List[float] = Field(..., description="Dense vector embedding of the chunk text")
    vector_dim: int = Field(default=384, description="Dimensionality of the vector embedding")
    model_name: str = Field(default="sentence-transformers/all-MiniLM-L6-v2", description="Model used for embedding generation")
    metadata: Dict[str, Any] = Field(default_factory=dict, description="Metadata preserving citations, document attributes, and headers")


class EmbeddingResult(BaseModel):
    """Structured response containing embedded document chunks and embedding metadata."""
    filename: str = Field(..., description="Name of the source document")
    total_chunks: int = Field(..., description="Total chunks embedded")
    vector_dim: int = Field(..., description="Dimensionality of generated embeddings")
    model_name: str = Field(..., description="Name of the embedding model")
    chunks: List[EmbeddedChunk] = Field(..., description="List of embedded chunks with vectors and metadata")
    status: str = Field(default="success", description="Status of the embedding operation")

