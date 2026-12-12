import logging
from fastapi import APIRouter, File, HTTPException, Query, UploadFile, status

from typing import Dict, Optional
from pydantic import BaseModel, Field

from app.models.chunk import ChunkingResult, EmbeddingResult
from app.models.document import PDFExtractionResponse
from app.rag.bm25 import bm25_index
from app.rag.embeddings import embedding_service
from app.rag.ingestion import document_chunker
from app.rag.vector_store import vector_store_service
from app.services.pdf_service import InvalidPDFError, PDFExtractionError, pdf_service

logger = logging.getLogger(__name__)

router = APIRouter()


class DocumentIndexResponse(BaseModel):
    """Response returned upon successfully indexing a document into pgvector."""
    filename: str = Field(..., description="Name of the indexed document")
    total_pages: int = Field(..., description="Total pages processed")
    total_chunks: int = Field(..., description="Total semantic chunks generated")
    indexed_chunks: int = Field(..., description="Number of chunks stored in pgvector")
    source_types: Dict[str, int] = Field(default_factory=dict, description="Count of pages by source type ('text' vs 'ocr')")
    status: str = Field(default="indexed", description="Indexing outcome status")


@router.post(
    "/upload",
    response_model=PDFExtractionResponse,
    status_code=status.HTTP_200_OK,
    summary="Upload and extract text from a PDF or image document",
    description=(
        "Uploads a PDF or image (PNG, JPG, JPEG) and extracts text page-by-page. "
        "Scanned pages and images are automatically processed with local OCR."
    ),
)
async def upload_pdf_document(
    file: UploadFile = File(..., description="The PDF or image file to upload and extract text from")
) -> PDFExtractionResponse:
    """
    Handle document upload and extract content page-by-page.
    Preserves exact page numbers for downstream RAG citations and semantic chunking.
    """
    try:
        extraction_result = await pdf_service.extract_text_from_upload(file)
        return extraction_result
    except InvalidPDFError as err:
        logger.warning(f"Invalid document upload rejected: {err}")
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail={"error": "INVALID_PDF", "message": str(err)}
        ) from err
    except PDFExtractionError as err:
        logger.error(f"Error extracting document: {err}")
        raise HTTPException(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            detail={"error": "EXTRACTION_FAILED", "message": str(err)}
        ) from err
    except Exception as err:
        logger.error(f"Unexpected error processing document upload: {err}", exc_info=True)
        raise HTTPException(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            detail={"error": "INTERNAL_ERROR", "message": "An unexpected error occurred during document text extraction."}
        ) from err


@router.post(
    "/chunk",
    response_model=ChunkingResult,
    status_code=status.HTTP_200_OK,
    summary="Upload and chunk a document for RAG ingestion",
    description="Uploads a PDF or image, extracts text with OCR if scanned, and splits it into semantic chunks with page citations."
)
async def chunk_pdf_document(
    file: UploadFile = File(..., description="The PDF or image file to chunk"),
    chunk_size: int = Query(default=500, ge=50, le=4000, description="Maximum chunk size in characters"),
    chunk_overlap: int = Query(default=50, ge=0, le=1000, description="Chunk overlap in characters")
) -> ChunkingResult:
    """
    Upload and chunk a document.
    Preserves page numbers, source_type, and document metadata for citations and vectorization.
    """
    try:
        extraction_result = await pdf_service.extract_text_from_upload(file)
        chunking_result = document_chunker.chunk_extraction_result(
            extraction_result,
            chunk_size=chunk_size,
            chunk_overlap=chunk_overlap
        )
        return chunking_result
    except InvalidPDFError as err:
        logger.warning(f"Invalid document chunking request rejected: {err}")
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail={"error": "INVALID_PDF", "message": str(err)}
        ) from err
    except Exception as err:
        logger.error(f"Unexpected error during document chunking: {err}", exc_info=True)
        raise HTTPException(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            detail={"error": "CHUNKING_FAILED", "message": str(err)}
        ) from err


# Also support /extract endpoint alias
@router.post(
    "/extract",
    response_model=PDFExtractionResponse,
    status_code=status.HTTP_200_OK,
    summary="Extract text from an uploaded document (alias)",
    include_in_schema=False
)
async def extract_pdf_document_alias(file: UploadFile = File(...)) -> PDFExtractionResponse:
    return await upload_pdf_document(file=file)


@router.post(
    "/embed",
    response_model=EmbeddingResult,
    status_code=status.HTTP_200_OK,
    summary="Upload, chunk, and embed a document",
    description="Uploads a PDF or image, extracts text with OCR if scanned, chunks it, and generates 384-dimensional dense vector embeddings."
)
async def embed_pdf_document(
    file: UploadFile = File(..., description="The PDF or image file to embed"),
    chunk_size: int = Query(default=500, ge=50, le=4000, description="Maximum chunk size in characters"),
    chunk_overlap: int = Query(default=50, ge=0, le=1000, description="Chunk overlap in characters")
) -> EmbeddingResult:
    """
    Complete in-memory RAG pipeline stage:
    Upload -> Page Extraction/OCR -> Chunking -> Dense Vector Embedding.
    """
    try:
        extraction_result = await pdf_service.extract_text_from_upload(file)
        chunking_result = document_chunker.chunk_extraction_result(
            extraction_result,
            chunk_size=chunk_size,
            chunk_overlap=chunk_overlap
        )
        embedding_result = embedding_service.embed_chunking_result(chunking_result)
        return embedding_result
    except InvalidPDFError as err:
        logger.warning(f"Invalid document embedding request rejected: {err}")
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail={"error": "INVALID_PDF", "message": str(err)}
        ) from err
    except Exception as err:
        logger.error(f"Unexpected error during document embedding: {err}", exc_info=True)
        raise HTTPException(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            detail={"error": "EMBEDDING_FAILED", "message": str(err)}
        ) from err


@router.post(
    "/index",
    response_model=DocumentIndexResponse,
    status_code=status.HTTP_200_OK,
    summary="One-click document ingestion: Upload -> OCR -> Chunk -> Embed -> Store in pgvector",
    description=(
        "Full end-to-end ingestion pipeline: uploads PDF or image, performs OCR on scanned pages, "
        "generates semantic chunks, computes dense embeddings, and persists chunks to PostgreSQL pgvector. "
        "Once indexed, the document is immediately queryable via RAG and LangGraph agent endpoints."
    ),
)
async def index_document(
    file: UploadFile = File(..., description="The PDF or image file to ingest into the knowledge base"),
    chunk_size: int = Query(default=500, ge=50, le=4000, description="Maximum chunk size in characters"),
    chunk_overlap: int = Query(default=50, ge=0, le=1000, description="Chunk overlap in characters"),
) -> DocumentIndexResponse:
    """
    Ingest a document into the live MRPL sovereign pgvector store.
    """
    try:
        extraction_result = await pdf_service.extract_text_from_upload(file)
        chunking_result = document_chunker.chunk_extraction_result(
            extraction_result,
            chunk_size=chunk_size,
            chunk_overlap=chunk_overlap,
        )
        if not chunking_result.chunks:
            return DocumentIndexResponse(
                filename=extraction_result.filename,
                total_pages=extraction_result.total_pages,
                total_chunks=0,
                indexed_chunks=0,
                source_types=extraction_result.source_types,
                status="empty_document",
            )

        embedding_result = embedding_service.embed_chunking_result(chunking_result)
        stored_count = vector_store_service.store_chunks(embedding_result.chunks)

        # Rebuild BM25 keyword index to include newly ingested chunks.
        # The index is built from the in-memory fallback cache which is always
        # populated by store_chunk regardless of PG availability.
        try:
            bm25_index.build(vector_store_service._fallback_chunks)
            logger.info(
                f"BM25 index rebuilt: {bm25_index.corpus_size} chunks after indexing "
                f"'{extraction_result.filename}'."
            )
        except Exception as bm25_err:
            # Non-fatal: vector retrieval still works without BM25
            logger.warning(f"BM25 index rebuild failed (non-fatal): {bm25_err}")

        return DocumentIndexResponse(
            filename=extraction_result.filename,
            total_pages=extraction_result.total_pages,
            total_chunks=len(chunking_result.chunks),
            indexed_chunks=stored_count,
            source_types=extraction_result.source_types,
            status="indexed",
        )
    except InvalidPDFError as err:
        logger.warning(f"Invalid document indexing request rejected: {err}")
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail={"error": "INVALID_PDF", "message": str(err)}
        ) from err
    except Exception as err:
        logger.error(f"Unexpected error during document indexing: {err}", exc_info=True)
        raise HTTPException(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            detail={"error": "INDEXING_FAILED", "message": str(err)}
        ) from err


