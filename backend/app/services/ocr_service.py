"""
ocr_service.py - MRPL Sovereign AI Local OCR & VLM Service

Provides local, air-gapped Optical Character Recognition (OCR) and optional Vision-Language
Model (VLM) hooks for scanned PDFs and industrial engineering drawings/images (PNG, JPG, JPEG, TIFF, BMP).
Runs entirely on CPU using ONNX Runtime with zero external cloud or API dependencies.
"""

import base64
import io
import json
import logging
from pathlib import Path
from typing import Any, Dict, List, Optional, Union
import urllib.error
import urllib.request

from PIL import Image, UnidentifiedImageError

from app.core.config import Settings, settings
from app.models.document import PageExtraction, PDFExtractionResponse

logger = logging.getLogger(__name__)

SUPPORTED_IMAGE_EXTENSIONS = {".png", ".jpg", ".jpeg", ".tiff", ".tif", ".bmp", ".webp"}
MIN_TEXT_CHARS_THRESHOLD = 40


class OCRService:
    """
    Air-gapped local OCR service for Mangalore Refinery & Petrochemicals Limited.
    Utilizes RapidOCR (ONNX Runtime CPU) and pypdfium2 for rasterization.
    """

    def __init__(self):
        self._engine = None
        self._engine_initialized = False

    def _get_engine(self) -> Optional[Any]:
        """Lazy initialization of RapidOCR engine."""
        if not self._engine_initialized:
            try:
                from rapidocr_onnxruntime import RapidOCR
                self._engine = RapidOCR()
                logger.info("RapidOCR (ONNX Runtime CPU) initialized successfully.")
            except Exception as err:
                logger.warning(f"Could not initialize RapidOCR: {err}. OCR will be disabled.")
                self._engine = None
            self._engine_initialized = True
        return self._engine

    def is_available(self) -> bool:
        """Check whether local OCR engine is initialized and available."""
        return self._get_engine() is not None

    def validate_image(self, content: bytes, filename: str) -> None:
        """
        Validate that the byte content represents a valid, uncorrupted image.

        Args:
            content: Raw byte content.
            filename: Original file name.

        Raises:
            ValueError: If the file is empty, has an unsupported format, or is corrupted.
        """
        if not content or len(content.strip()) == 0:
            raise ValueError(f"Image file '{filename}' is empty (0 bytes).")

        ext = Path(filename).suffix.lower()
        if ext not in SUPPORTED_IMAGE_EXTENSIONS:
            raise ValueError(
                f"Unsupported image extension '{ext}' for file '{filename}'. "
                f"Supported extensions: {', '.join(sorted(SUPPORTED_IMAGE_EXTENSIONS))}."
            )

        try:
            with Image.open(io.BytesIO(content)) as img:
                img.verify()
        except (UnidentifiedImageError, OSError, SyntaxError, Exception) as err:
            raise ValueError(f"Corrupted or invalid image file '{filename}': {err}") from err

    def ocr_image_bytes(self, image_bytes: bytes) -> str:
        """
        Execute local OCR on raw image bytes.

        Args:
            image_bytes: Raw bytes of an image (PNG, JPEG, etc.).

        Returns:
            Extracted text string ordered by bounding boxes.
        """
        if not image_bytes or len(image_bytes) == 0:
            return ""

        engine = self._get_engine()
        if engine is None:
            logger.warning("OCR engine not available; returning empty string.")
            return ""

        try:
            # RapidOCR accepts bytes, numpy ndarray, or file path
            ocr_result, _ = engine(image_bytes)
            if not ocr_result:
                return ""

            # RapidOCR result format: [[box, text, score], ...]
            lines: List[str] = []
            for item in ocr_result:
                if len(item) >= 2:
                    text = str(item[1]).strip()
                    if text:
                        lines.append(text)

            return "\n".join(lines).strip()

        except Exception as err:
            logger.error(f"Error during OCR image processing: {err}", exc_info=True)
            return ""

    def render_pdf_page_to_bytes(
        self,
        pdf_bytes: bytes,
        page_number: int,
        dpi: int = 150,
    ) -> Optional[bytes]:
        """
        Render a specific PDF page to PNG image bytes for OCR processing.

        Args:
            pdf_bytes: Raw bytes of the PDF.
            page_number: 1-based page number.
            dpi: Resolution for rasterization (default 150 DPI).

        Returns:
            PNG image bytes or None if rendering fails.
        """
        try:
            import pypdfium2 as pdfium
            pdf = pdfium.PdfDocument(pdf_bytes)
            idx = page_number - 1
            if idx < 0 or idx >= len(pdf):
                logger.warning(f"Page number {page_number} out of range (1..{len(pdf)}).")
                return None

            page = pdf[idx]
            # Scale factor: 72 DPI is 1.0x
            scale = dpi / 72.0
            pil_image = page.render(scale=scale).to_pil()

            buf = io.BytesIO()
            pil_image.save(buf, format="PNG")
            return buf.getvalue()

        except ImportError:
            logger.warning("pypdfium2 not installed; attempting pypdf image fallback.")
            return self._fallback_render_pypdf(pdf_bytes, page_number)
        except Exception as err:
            logger.error(f"pypdfium2 rendering failed for page {page_number}: {err}")
            return self._fallback_render_pypdf(pdf_bytes, page_number)

    def _fallback_render_pypdf(self, pdf_bytes: bytes, page_number: int) -> Optional[bytes]:
        """Fallback: extract embedded image directly from PDF page using pypdf."""
        try:
            import pypdf
            reader = pypdf.PdfReader(io.BytesIO(pdf_bytes))
            idx = page_number - 1
            if idx < 0 or idx >= len(reader.pages):
                return None

            page = reader.pages[idx]
            for img in page.images:
                return img.data
            return None
        except Exception as err:
            logger.error(f"pypdf image extraction fallback failed: {err}")
            return None

    def ocr_pdf_page(self, pdf_bytes: bytes, page_number: int, dpi: int = 150) -> str:
        """
        Rasterize a PDF page and run OCR on it.

        Args:
            pdf_bytes: Raw PDF bytes.
            page_number: 1-based page number.
            dpi: Resolution (default 150).

        Returns:
            Extracted text from the scanned page.
        """
        page_img_bytes = self.render_pdf_page_to_bytes(pdf_bytes, page_number, dpi=dpi)
        if not page_img_bytes:
            return ""
        return self.ocr_image_bytes(page_img_bytes)

    @staticmethod
    def is_page_scanned(text: Optional[str], min_chars: int = MIN_TEXT_CHARS_THRESHOLD) -> bool:
        """
        Detect whether a page is likely scanned (little or no digital text).

        Args:
            text: Text extracted via digital parser (e.g. pypdf).
            min_chars: Minimum character threshold below which OCR is triggered.

        Returns:
            True if the page contains little or no text and requires OCR.
        """
        if not text:
            return True
        cleaned = text.strip()
        return len(cleaned) < min_chars

    def extract_from_image(self, content: bytes, filename: str) -> PDFExtractionResponse:
        """
        Extract text from an image file (PNG, JPG, etc.), returning a unified
        PDFExtractionResponse with 1 page and source_type='ocr'.
        Validates image integrity and handles empty OCR results gracefully.
        """
        # Validate format, non-emptiness, and integrity
        self.validate_image(content, filename)

        ocr_text = self.ocr_image_bytes(content)
        cleaned_text = ocr_text.strip()
        char_count = len(cleaned_text)
        word_count = len(cleaned_text.split()) if cleaned_text else 0

        pages = [
            PageExtraction(
                page_number=1,
                text=cleaned_text,
                char_count=char_count,
                word_count=word_count,
                source_type="ocr",
            )
        ]

        ext = Path(filename).suffix.lstrip(".").lower()
        return PDFExtractionResponse(
            filename=filename,
            total_pages=1,
            total_characters=char_count,
            total_words=word_count,
            pages=pages,
            full_text=cleaned_text,
            metadata={"source_type": "ocr", "format": ext},
            source_types={"ocr": 1},
            status="success",
        )


class VLMService:
    """
    Extensible interface for Local Vision-Language Models (VLMs) via Ollama.
    Designed for sovereign plant schematics, P&ID diagrams, and equipment nameplates.
    Defaults to disabled (ENABLE_VLM=False) to ensure zero heavy model downloads or stability issues.
    """

    def __init__(self, app_settings: Optional[Settings] = None):
        self.settings = app_settings or settings
        self.ollama_url = self.settings.OLLAMA_URL
        self.model_name = self.settings.OLLAMA_VISION_MODEL
        self.enabled = self.settings.ENABLE_VLM

    def is_available(self) -> bool:
        """
        Check if Ollama server is reachable and configured vision model is installed.
        Does NOT download or pull model weights.
        """
        if not self.enabled:
            return False
        try:
            req = urllib.request.Request(f"{self.ollama_url}/api/tags", method="GET")
            with urllib.request.urlopen(req, timeout=3) as resp:
                if resp.status == 200:
                    data = json.loads(resp.read().decode("utf-8"))
                    models = [m.get("name", "") for m in data.get("models", [])]
                    return any(self.model_name in m for m in models)
        except Exception as err:
            logger.debug(f"Local VLM check failed: {err}")
        return False

    def describe_image(
        self,
        image_bytes: bytes,
        prompt: str = "Describe this industrial engineering drawing, equipment schematic, or nameplate in concise technical detail."
    ) -> Optional[str]:
        """
        Query local VLM for visual technical captioning/analysis.
        Returns None if VLM is disabled, unavailable, or on inference failure.
        """
        if not self.enabled:
            return None

        try:
            b64_image = base64.b64encode(image_bytes).decode("utf-8")
            payload = json.dumps({
                "model": self.model_name,
                "prompt": prompt,
                "images": [b64_image],
                "stream": False,
            }).encode("utf-8")

            req = urllib.request.Request(
                f"{self.ollama_url}/api/generate",
                data=payload,
                headers={"Content-Type": "application/json"},
                method="POST",
            )
            with urllib.request.urlopen(req, timeout=30) as resp:
                status_code = getattr(resp, "status", getattr(resp, "code", 200))
                if status_code == 200:
                    result = json.loads(resp.read().decode("utf-8"))
                    return result.get("response", "").strip()
        except Exception as err:
            logger.warning(f"VLM inference failed: {err}. Falling back cleanly to standard OCR.")
        return None


# Singleton instances for application-wide service usage
ocr_service = OCRService()
vlm_service = VLMService()
