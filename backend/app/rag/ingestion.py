import logging
import re
from pathlib import Path
from typing import Any, Dict, List, Optional, Union

from langchain_text_splitters import RecursiveCharacterTextSplitter

from app.models.chunk import ChunkingResult, DocumentChunk
from app.models.document import PDFExtractionResponse
from app.services.pdf_service import pdf_service

logger = logging.getLogger(__name__)


class DocumentChunker:
    """
    RAG ingestion service for splitting document text into semantic chunks.
    Preserves exact page-level attribution for deterministic citations in air-gapped industrial RAG.
    """

    DEFAULT_CHUNK_SIZE = 500
    DEFAULT_CHUNK_OVERLAP = 50
    DEFAULT_SEPARATORS = ["\n\n", "\n", ". ", "? ", "! ", "; ", ", ", " ", ""]

    def __init__(
        self,
        chunk_size: int = DEFAULT_CHUNK_SIZE,
        chunk_overlap: int = DEFAULT_CHUNK_OVERLAP,
        separators: Optional[List[str]] = None,
    ):
        self.chunk_size = chunk_size
        self.chunk_overlap = chunk_overlap
        self.separators = separators or self.DEFAULT_SEPARATORS

    @staticmethod
    def _sanitize_slug(name: str) -> str:
        """Create a filesystem/ID safe slug from a filename."""
        clean = re.sub(r"[^\w\-.]", "_", name.lower())
        return clean.replace(".", "_")

    def _get_splitter(self, chunk_size: int, chunk_overlap: int) -> RecursiveCharacterTextSplitter:
        """Instantiate a LangChain RecursiveCharacterTextSplitter with the specified parameters."""
        return RecursiveCharacterTextSplitter(
            chunk_size=chunk_size,
            chunk_overlap=chunk_overlap,
            separators=self.separators,
            keep_separator=True,
        )

    def chunk_extraction_result(
        self,
        extraction: PDFExtractionResponse,
        chunk_size: Optional[int] = None,
        chunk_overlap: Optional[int] = None,
    ) -> ChunkingResult:
        """
        Split an extracted PDF document page-by-page into citation-preserving chunks.

        Args:
            extraction: PDFExtractionResponse from PDFService containing page-level extractions.
            chunk_size: Optional override for chunk size.
            chunk_overlap: Optional override for chunk overlap.

        Returns:
            ChunkingResult containing generated chunks and document summary metrics.
        """
        effective_chunk_size = chunk_size or self.chunk_size
        effective_chunk_overlap = chunk_overlap if chunk_overlap is not None else self.chunk_overlap

        if effective_chunk_overlap >= effective_chunk_size:
            effective_chunk_overlap = max(0, effective_chunk_size // 4)

        splitter = self._get_splitter(effective_chunk_size, effective_chunk_overlap)
        doc_slug = self._sanitize_slug(extraction.filename)

        chunks: List[DocumentChunk] = []
        global_chunk_idx = 0

        for page in extraction.pages:
            page_text = page.text.strip() if page.text else ""

            # Handle empty pages safely without throwing errors
            if not page_text:
                logger.debug(
                    f"Page {page.page_number} in '{extraction.filename}' is empty. Skipping chunk generation for this page."
                )
                continue

            # Handle very short pages: if page is shorter than chunk size, treat as single atomic chunk
            if len(page_text) <= effective_chunk_size:
                page_chunks = [page_text]
            else:
                page_chunks = splitter.split_text(page_text)

            for page_chunk_idx, chunk_content in enumerate(page_chunks):
                cleaned_chunk = chunk_content.strip()
                if not cleaned_chunk:
                    continue

                chunk_id = f"{doc_slug}_p{page.page_number}_c{page_chunk_idx}"
                page_source_type = getattr(page, "source_type", "text")

                # Metadata preserving both document-level info and page-level citation anchors
                chunk_meta: Dict[str, Any] = {
                    **extraction.metadata,
                    "filename": extraction.filename,
                    "page_number": page.page_number,
                    "chunk_index": global_chunk_idx,
                    "citation": f"{extraction.filename} (Page {page.page_number})",
                    "source_type": page_source_type,
                }

                chunks.append(
                    DocumentChunk(
                        chunk_id=chunk_id,
                        chunk_index=global_chunk_idx,
                        page_chunk_index=page_chunk_idx,
                        filename=extraction.filename,
                        page_number=page.page_number,
                        text=cleaned_chunk,
                        char_count=len(cleaned_chunk),
                        word_count=len(cleaned_chunk.split()),
                        source_type=page_source_type,
                        metadata=chunk_meta,
                    )
                )
                global_chunk_idx += 1

        return ChunkingResult(
            filename=extraction.filename,
            total_pages=extraction.total_pages,
            total_chunks=len(chunks),
            chunks=chunks,
            chunk_size=effective_chunk_size,
            chunk_overlap=effective_chunk_overlap,
            status="success",
        )

    def chunk_pdf_file(
        self,
        file_path: Union[str, Path],
        chunk_size: Optional[int] = None,
        chunk_overlap: Optional[int] = None,
    ) -> ChunkingResult:
        """Extract text from a PDF file path and immediately chunk it."""
        extraction = pdf_service.extract_text_from_file(file_path)
        return self.chunk_extraction_result(
            extraction, chunk_size=chunk_size, chunk_overlap=chunk_overlap
        )

    def chunk_pdf_bytes(
        self,
        content: bytes,
        filename: str = "document.pdf",
        chunk_size: Optional[int] = None,
        chunk_overlap: Optional[int] = None,
    ) -> ChunkingResult:
        """Extract text from raw PDF bytes and immediately chunk it."""
        extraction = pdf_service.extract_text_from_bytes(content, filename=filename)
        return self.chunk_extraction_result(
            extraction, chunk_size=chunk_size, chunk_overlap=chunk_overlap
        )


# Singleton instance for modular application-wide usage
document_chunker = DocumentChunker()
