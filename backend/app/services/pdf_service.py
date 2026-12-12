import io
import logging
from pathlib import Path
from typing import Any, BinaryIO, Dict, List, Optional, Union

import pypdf
from pypdf.errors import EmptyFileError, FileNotDecryptedError, PdfReadError
from fastapi import UploadFile

from app.models.document import PageExtraction, PDFExtractionResponse
from app.services.ocr_service import SUPPORTED_IMAGE_EXTENSIONS, ocr_service

logger = logging.getLogger(__name__)


class PDFExtractionError(Exception):
    """Base exception for PDF extraction failures."""
    pass


class InvalidPDFError(PDFExtractionError):
    """Raised when an uploaded file is not a valid PDF or is corrupted."""
    pass


class PDFService:
    """
    Service responsible for extracting text from PDF documents and images page-by-page.
    Designed for air-gapped sovereign RAG pipelines requiring deterministic page-level citations.
    Integrates local OCR fallback for scanned PDF pages and industrial drawings.
    """

    @staticmethod
    def _sanitize_metadata(raw_metadata: Optional[Dict[str, Any]]) -> Dict[str, Any]:
        """Convert pypdf metadata dictionary into clean, JSON-serializable primitives."""
        if not raw_metadata:
            return {}

        clean_meta: Dict[str, Any] = {}
        for key, value in raw_metadata.items():
            clean_key = str(key).lstrip("/")
            if value is not None:
                clean_meta[clean_key] = str(value)
        return clean_meta

    @classmethod
    def _validate_pdf_content(cls, content: bytes, filename: str) -> None:
        """Verify that byte content contains valid PDF magic header and isn't empty."""
        if not content or len(content.strip()) == 0:
            raise InvalidPDFError(f"File '{filename}' is empty (0 bytes).")

        # PDF files must start with %PDF- (standard allows up to 1024 bytes of header prefix/comments)
        header_sample = content[:1024]
        if b"%PDF-" not in header_sample:
            raise InvalidPDFError(
                f"File '{filename}' is not a valid PDF document. Missing '%PDF-' header identifier."
            )

    def extract_text_from_bytes(
        self,
        content: bytes,
        filename: str = "document.pdf",
        enable_ocr: bool = True,
    ) -> PDFExtractionResponse:
        """
        Extract text from raw PDF or image bytes page-by-page.
        For PDFs, performs digital extraction first, falling back to local OCR
        for scanned pages containing little or no digital text.

        Args:
            content: Raw byte content of the PDF or image.
            filename: Original or display filename.
            enable_ocr: Whether to run OCR on scanned/empty pages (default True).

        Returns:
            PDFExtractionResponse containing page extractions and document statistics.
        """
        ext = Path(filename).suffix.lower()
        if ext in SUPPORTED_IMAGE_EXTENSIONS:
            try:
                return ocr_service.extract_from_image(content, filename=filename)
            except ValueError as val_err:
                raise InvalidPDFError(str(val_err)) from val_err

        self._validate_pdf_content(content, filename)

        try:
            stream = io.BytesIO(content)
            reader = pypdf.PdfReader(stream)

            # Handle password-protected or encrypted PDFs
            if reader.is_encrypted:
                try:
                    # Attempt decrypt with empty password for standard viewer restrictions
                    decrypt_success = reader.decrypt("")
                    if decrypt_success == 0:
                        raise InvalidPDFError(
                            f"File '{filename}' is encrypted or password-protected and cannot be parsed."
                        )
                except Exception as dec_err:
                    raise InvalidPDFError(
                        f"Encrypted PDF '{filename}' cannot be decrypted: {str(dec_err)}"
                    ) from dec_err

            total_pages = len(reader.pages)
            if total_pages == 0:
                raise InvalidPDFError(f"PDF '{filename}' contains no readable pages.")

            pages: List[PageExtraction] = []
            full_text_chunks: List[str] = []
            total_chars = 0
            total_words = 0

            for page_index, page in enumerate(reader.pages):
                page_num = page_index + 1
                source_type = "text"
                try:
                    raw_text = page.extract_text() or ""
                except Exception as page_err:
                    logger.warning(f"Error extracting text from page {page_num} of '{filename}': {page_err}")
                    raw_text = ""

                # Sanitize text: remove null bytes that would corrupt storage/JSON
                cleaned_text = raw_text.replace("\x00", "").strip()

                # OCR Fallback: if page is scanned or has little/no digital text
                if enable_ocr and ocr_service.is_page_scanned(cleaned_text):
                    try:
                        ocr_result = ocr_service.ocr_pdf_page(content, page_num)
                        if ocr_result and ocr_result.strip():
                            cleaned_text = ocr_result.strip()
                            source_type = "ocr"
                            logger.info(
                                f"Applied OCR to scanned page {page_num} of '{filename}' ({len(cleaned_text)} chars)."
                            )
                    except Exception as ocr_err:
                        logger.warning(f"OCR fallback failed on page {page_num} of '{filename}': {ocr_err}")

                char_count = len(cleaned_text)
                word_count = len(cleaned_text.split()) if cleaned_text else 0

                total_chars += char_count
                total_words += word_count

                pages.append(
                    PageExtraction(
                        page_number=page_num,
                        text=cleaned_text,
                        char_count=char_count,
                        word_count=word_count,
                        source_type=source_type,
                    )
                )

                if cleaned_text:
                    full_text_chunks.append(cleaned_text)

            full_text = "\n\n".join(full_text_chunks)
            doc_metadata = self._sanitize_metadata(reader.metadata)

            source_counts: Dict[str, int] = {}
            for p in pages:
                source_counts[p.source_type] = source_counts.get(p.source_type, 0) + 1

            return PDFExtractionResponse(
                filename=filename,
                total_pages=total_pages,
                total_characters=total_chars,
                total_words=total_words,
                pages=pages,
                full_text=full_text,
                metadata=doc_metadata,
                source_types=source_counts,
                status="success",
            )

        except (EmptyFileError, PdfReadError, FileNotDecryptedError) as pypdf_err:
            logger.error(f"pypdf error reading '{filename}': {pypdf_err}")
            raise InvalidPDFError(f"Corrupted or unreadable PDF '{filename}': {str(pypdf_err)}") from pypdf_err
        except InvalidPDFError:
            raise
        except Exception as err:
            logger.error(f"Unexpected error extracting text from '{filename}': {err}", exc_info=True)
            raise PDFExtractionError(f"Failed to process PDF '{filename}': {str(err)}") from err

    def extract_text_from_file(self, file_path: Union[str, Path]) -> PDFExtractionResponse:
        """Extract text from a PDF or image file path on the local filesystem."""
        path = Path(file_path)
        if not path.exists():
            raise FileNotFoundError(f"File not found at path: {file_path}")

        filename = path.name
        content = path.read_bytes()
        ext = path.suffix.lower()
        if ext in SUPPORTED_IMAGE_EXTENSIONS:
            try:
                return ocr_service.extract_from_image(content, filename=filename)
            except ValueError as val_err:
                raise InvalidPDFError(str(val_err)) from val_err
        return self.extract_text_from_bytes(content, filename=filename)

    async def extract_text_from_upload(
        self,
        upload_file: UploadFile,
        save_to_disk: bool = True
    ) -> PDFExtractionResponse:
        """
        Safely extract text from a FastAPI UploadFile stream (PDF or supported image).

        Args:
            upload_file: FastAPI UploadFile object.
            save_to_disk: If True, saves a copy of the uploaded file to the local uploads directory.

        Returns:
            PDFExtractionResponse with structured text and page citations.
        """
        filename = upload_file.filename or "uploaded_document.pdf"
        ext = Path(filename).suffix.lower()

        if ext != ".pdf" and ext not in SUPPORTED_IMAGE_EXTENSIONS:
            raise InvalidPDFError(
                f"Invalid file extension for '{filename}'. Expected PDF or image ({', '.join(sorted(SUPPORTED_IMAGE_EXTENSIONS))})."
            )

        try:
            content = await upload_file.read()
            response = self.extract_text_from_bytes(content, filename=filename)

            if save_to_disk:
                uploads_dir = Path(__file__).resolve().parent.parent / "uploads"
                uploads_dir.mkdir(parents=True, exist_ok=True)
                target_path = uploads_dir / filename
                target_path.write_bytes(content)
                response.file_path = str(target_path)

            return response
        finally:
            await upload_file.seek(0)


# Singleton instance for application-wide service usage
pdf_service = PDFService()
