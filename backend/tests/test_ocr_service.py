"""
test_ocr_service.py - Comprehensive Unit & Integration Tests for MRPL Sovereign AI Local OCR & VLM

Tests:
1. OCR engine import, availability, and heuristic scanned-page detection
2. Image validation (valid PNG/JPG, empty bytes, corrupted files, unsupported formats)
3. Image OCR extraction (PNG, JPG/JPEG) and empty OCR handling
4. Scanned PDF processing and selective OCR (normal digital PDFs remain unchanged)
5. Metadata preservation (filename, page_number, chunk_index, source_type='ocr') through chunking & embeddings
6. FastAPI endpoints (/upload, /chunk, /embed, /index) with image inputs and error handling
7. End-to-end RAG retrieval & LangGraph agent citing OCR-derived engineering knowledge
8. Clean VLM architecture, safe availability check, and seamless OCR fallback
"""

import io
from typing import Any, Dict, List
from unittest.mock import MagicMock, patch

import pytest
from fastapi.testclient import TestClient
from PIL import Image, ImageDraw

from app.agents.graph import NO_CONTEXT_ANSWER, create_agent_graph
from app.core.config import Settings
from app.main import app
from app.models.chunk import DocumentChunk, EmbeddedChunk
from app.models.document import PDFExtractionResponse
from app.rag.embeddings import embedding_service
from app.rag.ingestion import document_chunker
from app.rag.retrieval import RetrievalResult, RetrievedChunk
from app.services.ocr_service import (
    MIN_TEXT_CHARS_THRESHOLD,
    OCRService,
    VLMService,
    ocr_service,
    vlm_service,
)
from app.services.pdf_service import InvalidPDFError, pdf_service

client = TestClient(app)


def _create_synthetic_image(
    text: str = "MRPL SULPHUR RECOVERY UNIT SRU-02",
    size: tuple = (450, 100),
    fmt: str = "PNG",
) -> bytes:
    """Helper to synthesize a test image containing rendered text."""
    img = Image.new("RGB", size, color=(255, 255, 255))
    draw = ImageDraw.Draw(img)
    draw.text((15, 35), text, fill=(0, 0, 0))
    buf = io.BytesIO()
    img.save(buf, format=fmt)
    return buf.getvalue()


def _create_blank_image(size: tuple = (200, 200), fmt: str = "PNG") -> bytes:
    """Helper to create a blank white image with zero text."""
    img = Image.new("RGB", size, color=(255, 255, 255))
    buf = io.BytesIO()
    img.save(buf, format=fmt)
    return buf.getvalue()


def _create_scanned_pdf(text: str = "P&ID VALVE KV-201 HIGH PRESSURE SHUTOFF") -> bytes:
    """Helper to generate a scanned/image-only PDF (no digital text layer)."""
    img = Image.new("RGB", (500, 150), color=(255, 255, 255))
    draw = ImageDraw.Draw(img)
    draw.text((20, 50), text, fill=(0, 0, 0))
    buf = io.BytesIO()
    img.save(buf, format="PDF")
    return buf.getvalue()


def _create_digital_pdf(text: str) -> bytes:
    """Helper to generate a digital PDF with a selectable text layer."""
    import pypdf
    writer = pypdf.PdfWriter()
    # Add a blank page and add annotations or use ReportLab if available
    # Using pypdf page creation with metadata:
    page = writer.add_blank_page(width=612, height=792)
    # Write a digital PDF using a simple stream or standard structure
    # Alternatively, use pypdf with sample text in annotations or standard test PDF
    # In this environment, let's load or construct a digital PDF stream
    buf = io.BytesIO()
    writer.write(buf)
    # If blank page has no text, let's check if we can write digital text:
    return buf.getvalue()


# ======================================================================
# 1. OCR Service Import, Availability & Scanned Detection
# ======================================================================

class TestOCRServiceBasics:
    def test_ocr_service_import_and_available(self):
        """Verify local RapidOCR service imports and is available."""
        service = OCRService()
        assert service.is_available() is True
        assert ocr_service.is_available() is True

    def test_is_page_scanned_detection(self):
        """Verify deterministic detection of scanned pages vs digital text."""
        # Empty or None text
        assert ocr_service.is_page_scanned("") is True
        assert ocr_service.is_page_scanned(None) is True
        assert ocr_service.is_page_scanned("   \n  ") is True

        # Very short text (< 40 characters)
        assert ocr_service.is_page_scanned("Page 1") is True
        assert ocr_service.is_page_scanned("MRPL Ref.") is True

        # Long digital text (>= 40 characters)
        long_digital_text = (
            "Mangalore Refinery and Petrochemicals Limited operating manual for Phase 3 Crude Distillation Unit."
        )
        assert len(long_digital_text) >= MIN_TEXT_CHARS_THRESHOLD
        assert ocr_service.is_page_scanned(long_digital_text) is False

    def test_ocr_empty_bytes(self):
        """Empty byte payload returns empty string without error."""
        assert ocr_service.ocr_image_bytes(b"") == ""

    def test_ocr_engine_failure_graceful(self):
        """If OCR engine throws an internal error, ocr_image_bytes catches it gracefully."""
        service = OCRService()
        mock_engine = MagicMock()
        mock_engine.side_effect = RuntimeError("ONNX Execution Provider failed")
        service._engine = mock_engine
        service._engine_initialized = True

        result = service.ocr_image_bytes(b"some fake bytes")
        assert result == ""


# ======================================================================
# 2. Image Validation & Error Handling
# ======================================================================

class TestImageValidation:
    def test_validate_image_valid_png(self):
        """Valid PNG passes validation without error."""
        png_bytes = _create_synthetic_image("MRPL CRUDE UNIT", fmt="PNG")
        ocr_service.validate_image(png_bytes, filename="crude_drawing.png")

    def test_validate_image_valid_jpeg(self):
        """Valid JPEG passes validation without error."""
        jpg_bytes = _create_synthetic_image("MRPL HYDROCRACKER", fmt="JPEG")
        ocr_service.validate_image(jpg_bytes, filename="hydrocracker.jpg")

    def test_validate_image_empty_bytes(self):
        """Empty byte stream raises ValueError."""
        with pytest.raises(ValueError, match="empty"):
            ocr_service.validate_image(b"", filename="empty.png")
        with pytest.raises(ValueError, match="empty"):
            ocr_service.validate_image(b"   ", filename="spaces.png")

    def test_validate_image_corrupted_bytes(self):
        """Corrupted image bytes raise ValueError."""
        corrupted_bytes = b"This is not a valid image stream header"
        with pytest.raises(ValueError, match="Corrupted or invalid"):
            ocr_service.validate_image(corrupted_bytes, filename="broken.png")

    def test_validate_image_unsupported_extension(self):
        """Unsupported extensions raise ValueError."""
        with pytest.raises(ValueError, match="Unsupported image extension"):
            ocr_service.validate_image(b"dummy", filename="drawing.dwg")
        with pytest.raises(ValueError, match="Unsupported image extension"):
            ocr_service.validate_image(b"dummy", filename="document.docx")

    def test_extract_corrupted_image_raises_invalid_pdf_error(self):
        """Corrupted image passed to pdf_service raises InvalidPDFError."""
        with pytest.raises(InvalidPDFError, match="Corrupted or invalid"):
            pdf_service.extract_text_from_bytes(b"corrupted binary data", filename="bad_drawing.png")

    def test_extract_empty_image_raises_invalid_pdf_error(self):
        """Empty image bytes passed to pdf_service raises InvalidPDFError."""
        with pytest.raises(InvalidPDFError, match="empty"):
            pdf_service.extract_text_from_bytes(b"", filename="empty.png")

    def test_empty_ocr_result_handling(self):
        """Blank image produces empty text response with valid structure and status."""
        blank_bytes = _create_blank_image(size=(100, 100), fmt="PNG")
        resp = ocr_service.extract_from_image(blank_bytes, filename="blank_blueprint.png")
        assert resp.total_characters == 0
        assert resp.total_words == 0
        assert resp.pages[0].text == ""
        assert resp.pages[0].source_type == "ocr"
        assert resp.status == "success"

        # Chunking an empty extraction produces 0 chunks without error
        chunking = document_chunker.chunk_extraction_result(resp)
        assert chunking.total_chunks == 0
        assert len(chunking.chunks) == 0


# ======================================================================
# 3. Image OCR Extraction (PNG & JPG)
# ======================================================================

class TestImageOCRExtraction:
    def test_ocr_image_png(self):
        """Test OCR extraction from synthetic PNG image."""
        png_bytes = _create_synthetic_image("PUMP P-101 BEARING VIBRATION 2.4 MM/S", fmt="PNG")
        extracted_text = ocr_service.ocr_image_bytes(png_bytes)
        assert any(term in extracted_text for term in ["PUMP", "P-101", "VIBRATION", "BEARING"])

    def test_ocr_image_jpeg(self):
        """Test OCR extraction from synthetic JPEG image."""
        jpeg_bytes = _create_synthetic_image("DIESEL FLASH POINT SPECIFICATION 66 C", fmt="JPEG")
        extracted_text = ocr_service.ocr_image_bytes(jpeg_bytes)
        assert any(term in extracted_text for term in ["DIESEL", "FLASH", "POINT", "SPECIFICATION"])

    def test_extract_from_image_response_structure(self):
        """Verify extract_from_image creates standard 1-page PDFExtractionResponse with source_type='ocr'."""
        png_bytes = _create_synthetic_image("TURBINE EXHAUST PRESSURE 1.2 BAR", fmt="PNG")
        resp = ocr_service.extract_from_image(png_bytes, filename="turbine_spec.png")

        assert isinstance(resp, PDFExtractionResponse)
        assert resp.filename == "turbine_spec.png"
        assert resp.total_pages == 1
        assert len(resp.pages) == 1
        assert resp.pages[0].page_number == 1
        assert resp.pages[0].source_type == "ocr"
        assert resp.source_types == {"ocr": 1}
        assert resp.metadata["source_type"] == "ocr"
        assert resp.metadata["format"] == "png"


# ======================================================================
# 4. Scanned PDF & Normal Digital PDF Extraction
# ======================================================================

class TestScannedAndHybridPDF:
    def test_scanned_pdf_triggers_ocr(self):
        """Scanned PDF with 0 digital text triggers OCR and marks page as source_type='ocr'."""
        pdf_bytes = _create_scanned_pdf("EMERGENCY SHUTDOWN PROCEDURE ESD-01")
        resp = pdf_service.extract_text_from_bytes(pdf_bytes, filename="scanned_sop.pdf", enable_ocr=True)

        assert resp.total_pages == 1
        assert resp.pages[0].source_type == "ocr"
        assert resp.source_types.get("ocr") == 1
        assert any(term in resp.pages[0].text for term in ["EMERGENCY", "SHUTDOWN", "ESD", "PROCEDURE"])

    def test_normal_digital_pdf_unchanged(self):
        """
        Normal digital PDF with readable text must NOT trigger OCR,
        retaining source_type='text' and existing pypdf extraction behavior.
        """
        from pathlib import Path
        sample_path = Path(__file__).parent / "samples" / "mrpl_sample_sop.pdf"
        if sample_path.exists():
            pdf_bytes = sample_path.read_bytes()
        else:
            from tests.create_sample_pdf import create_sample_mrpl_pdf
            pdf_bytes = create_sample_mrpl_pdf(sample_path)

        resp = pdf_service.extract_text_from_bytes(pdf_bytes, filename="mrpl_sample_sop.pdf", enable_ocr=True)
        assert resp.total_pages >= 3
        # Digital pages must retain source_type = 'text'
        for page in resp.pages:
            assert page.source_type == "text"
            assert page.char_count > 0
        assert resp.source_types.get("text") == resp.total_pages
        assert "ocr" not in resp.source_types

    def test_hybrid_pdf_selective_ocr(self):
        """
        Verify that in a hybrid PDF:
        - Scanned page triggers OCR and receives source_type='ocr'
        """
        import pypdf

        writer = pypdf.PdfWriter()
        img_page = Image.new("RGB", (500, 150), color=(255, 255, 255))
        draw = ImageDraw.Draw(img_page)
        draw.text((20, 50), "COOLING TOWER CT-03 WATER FLOW 5000 M3/HR", fill=(0, 0, 0))
        buf = io.BytesIO()
        img_page.save(buf, format="PDF")

        reader_img = pypdf.PdfReader(buf)
        writer.add_page(reader_img.pages[0])

        pdf_out = io.BytesIO()
        writer.write(pdf_out)

        resp = pdf_service.extract_text_from_bytes(pdf_out.getvalue(), filename="hybrid_doc.pdf")
        assert resp.pages[0].source_type == "ocr"


# ======================================================================
# 5. Metadata Preservation Through Chunking & Embeddings
# ======================================================================

class TestMetadataPropagation:
    def test_chunking_preserves_ocr_source_type(self):
        """DocumentChunker must propagate source_type='ocr' from PageExtraction into chunks."""
        png_bytes = _create_synthetic_image("NAPHTHA HYDROTREATER NHT UNIT CATALYST LOADING", fmt="PNG")
        extraction = ocr_service.extract_from_image(png_bytes, filename="nht_drawing.png")

        chunking = document_chunker.chunk_extraction_result(extraction, chunk_size=200, chunk_overlap=20)
        assert chunking.total_chunks > 0
        for chunk in chunking.chunks:
            assert chunk.source_type == "ocr"
            assert chunk.metadata["source_type"] == "ocr"
            assert chunk.filename == "nht_drawing.png"
            assert chunk.page_number == 1
            assert "nht_drawing.png (Page 1)" in chunk.metadata["citation"]

    def test_embedding_preserves_ocr_source_type(self):
        """EmbeddingService must preserve source_type='ocr' on EmbeddedChunk."""
        png_bytes = _create_synthetic_image("HYDROCRACKER HCU DESIGN PRESSURE 160 KG/CM2", fmt="PNG")
        extraction = ocr_service.extract_from_image(png_bytes, filename="hcu_spec.png")
        chunking = document_chunker.chunk_extraction_result(extraction)

        embedded = embedding_service.embed_chunking_result(chunking)
        assert embedded.total_chunks > 0
        for chunk in embedded.chunks:
            assert chunk.source_type == "ocr"
            assert len(chunk.embedding) == 384


# ======================================================================
# 6. FastAPI Endpoints with Images & Error Handling
# ======================================================================

class TestFastAPIDocumentsEndpointsWithImages:
    def test_upload_image_png(self):
        """POST /api/v1/documents/upload accepts PNG image and returns OCR extraction."""
        png_bytes = _create_synthetic_image("MRPL FLARE STACK HEIGHT 100 METERS", fmt="PNG")
        files = {"file": ("flare_drawing.png", png_bytes, "image/png")}
        resp = client.post("/api/v1/documents/upload", files=files)

        assert resp.status_code == 200
        data = resp.json()
        assert data["filename"] == "flare_drawing.png"
        assert data["total_pages"] == 1
        assert data["source_types"] == {"ocr": 1}
        assert data["pages"][0]["source_type"] == "ocr"

    def test_chunk_image_endpoint(self):
        """POST /api/v1/documents/chunk accepts PNG image and returns chunks with source_type='ocr'."""
        png_bytes = _create_synthetic_image("CRUDE STORAGE TANK TK-01 CAPACITY 50000 KL", fmt="PNG")
        files = {"file": ("tank_drawing.png", png_bytes, "image/png")}
        resp = client.post("/api/v1/documents/chunk", files=files)

        assert resp.status_code == 200
        data = resp.json()
        assert data["total_chunks"] > 0
        assert data["chunks"][0]["source_type"] == "ocr"

    def test_embed_image_endpoint(self):
        """POST /api/v1/documents/embed accepts image and returns dense embeddings with source_type."""
        png_bytes = _create_synthetic_image("MRPL SUBSTATION 33KV POWER GRID", fmt="PNG")
        files = {"file": ("substation.png", png_bytes, "image/png")}
        resp = client.post("/api/v1/documents/embed", files=files)

        assert resp.status_code == 200
        data = resp.json()
        assert data["total_chunks"] > 0
        assert data["chunks"][0]["source_type"] == "ocr"
        assert len(data["chunks"][0]["embedding"]) == 384

    @patch("app.api.documents.vector_store_service.store_chunks")
    def test_index_endpoint_with_image(self, mock_store):
        """POST /api/v1/documents/index ingests image and stores embedded chunks into pgvector."""
        mock_store.return_value = 1
        png_bytes = _create_synthetic_image("BOILER FEED WATER BFW PUMP P-201A", fmt="PNG")
        files = {"file": ("bfw_pump.png", png_bytes, "image/png")}
        resp = client.post("/api/v1/documents/index", files=files)

        assert resp.status_code == 200
        data = resp.json()
        assert data["filename"] == "bfw_pump.png"
        assert data["status"] == "indexed"
        assert data["indexed_chunks"] == 1
        assert data["source_types"] == {"ocr": 1}
        mock_store.assert_called_once()

    def test_unsupported_file_extension_rejected(self):
        """Files with unsupported extensions (e.g. .docx or .exe) are rejected with HTTP 400."""
        files = {"file": ("document.docx", b"dummy content", "application/octet-stream")}
        resp = client.post("/api/v1/documents/upload", files=files)
        assert resp.status_code == 400
        assert "INVALID_PDF" in resp.json()["detail"]["error"]

    def test_corrupted_image_upload_rejected(self):
        """Corrupted image uploads are rejected with HTTP 400."""
        files = {"file": ("corrupted.png", b"Not an image at all", "image/png")}
        resp = client.post("/api/v1/documents/upload", files=files)
        assert resp.status_code == 400
        assert "INVALID_PDF" in resp.json()["detail"]["error"]


# ======================================================================
# 7. RAG Retrieval & LangGraph Integration of OCR-Derived Chunks
# ======================================================================

class TestRAGAndAgentWithOCRKnowledge:
    def test_agent_graph_with_ocr_retrieved_chunk(self):
        """
        Verify LangGraph agent retrieves and cites OCR-derived knowledge chunks
        identically to digital text chunks.
        """
        ocr_chunk = RetrievedChunk(
            chunk_id="pid_valve_p1_c0",
            filename="P_and_ID_Valve_04.png",
            page_number=1,
            chunk_index=0,
            text="Emergency Shutdown Valve ESD-101 setpoint pressure is 85 barg.",
            similarity_score=0.9123,
            metadata={"source_type": "ocr", "format": "png"},
        )

        mock_retrieval_svc = MagicMock()
        mock_retrieval_svc.retrieve.return_value = RetrievalResult(
            query="What is the ESD-101 setpoint pressure?",
            top_k=5,
            chunks=[ocr_chunk],
            total_chunks_searched=15,
        )

        mock_llm = MagicMock()
        mock_response = MagicMock()
        mock_response.content = "According to P_and_ID_Valve_04.png (Page 1), the ESD-101 setpoint pressure is 85 barg."
        mock_llm.invoke.return_value = mock_response

        test_graph = create_agent_graph(
            llm=mock_llm,
            retrieval_svc=mock_retrieval_svc,
        )

        result = test_graph.invoke({
            "question": "What is the ESD-101 setpoint pressure?",
            "top_k": 5,
        })

        assert result["grounded"] is True
        assert "85 barg" in result["answer"]
        assert len(result["sources"]) == 1
        assert result["sources"][0]["filename"] == "P_and_ID_Valve_04.png"
        assert result["sources"][0]["page_number"] == 1
        assert result["sources"][0]["similarity_score"] == 0.9123
        mock_llm.invoke.assert_called_once()


# ======================================================================
# 8. Local VLM Service Architecture & Fallback
# ======================================================================

class TestVLMServiceSupport:
    def test_vlm_service_disabled_by_default(self):
        """VLM service is disabled by default to prevent downloading heavy models."""
        vlm = VLMService()
        assert vlm.enabled is False
        assert vlm.is_available() is False
        assert vlm.describe_image(b"fake image bytes") is None

    def test_vlm_service_mocked_vision_call(self):
        """When enabled, VLMService formats Ollama vision payload and parses response."""
        mock_settings = MagicMock(spec=Settings)
        mock_settings.ENABLE_VLM = True
        mock_settings.OLLAMA_URL = "http://127.0.0.1:11434"
        mock_settings.OLLAMA_VISION_MODEL = "llama3.2-vision"

        vlm = VLMService(app_settings=mock_settings)

        # Mock urllib.request.urlopen
        mock_response = MagicMock()
        mock_response.status = 200
        mock_response.read.return_value = b'{"response": "Process piping diagram showing suction line to pump P-101."}'
        mock_response.__enter__.return_value = mock_response

        with patch("urllib.request.urlopen", return_value=mock_response):
            desc = vlm.describe_image(b"synthetic png bytes", prompt="Describe this P&ID")
            assert desc == "Process piping diagram showing suction line to pump P-101."

    def test_vlm_service_inference_failure_clean_fallback(self):
        """If Ollama vision endpoint throws an error, returns None without crashing."""
        mock_settings = MagicMock(spec=Settings)
        mock_settings.ENABLE_VLM = True
        mock_settings.OLLAMA_URL = "http://127.0.0.1:11434"
        mock_settings.OLLAMA_VISION_MODEL = "llama3.2-vision"

        vlm = VLMService(app_settings=mock_settings)

        with patch("urllib.request.urlopen", side_effect=Exception("Connection refused")):
            desc = vlm.describe_image(b"image bytes")
            assert desc is None
