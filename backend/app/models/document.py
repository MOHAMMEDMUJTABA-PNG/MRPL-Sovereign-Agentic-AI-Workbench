from typing import Any, Dict, List, Optional
from pydantic import BaseModel, Field


class PageExtraction(BaseModel):
    """Represents extracted text and metadata for an individual PDF page."""
    page_number: int = Field(..., description="1-based page number")
    text: str = Field(..., description="Extracted raw text of the page")
    char_count: int = Field(..., description="Total characters on this page")
    word_count: int = Field(..., description="Total words on this page")
    source_type: str = Field(default="text", description="Source of page text: 'text' (digital PDF) or 'ocr' (scanned page/image)")


class PDFExtractionResponse(BaseModel):
    """Structured response for PDF text extraction, feeding downstream RAG pipelines."""
    filename: str = Field(..., description="Name of the PDF file")
    total_pages: int = Field(..., description="Total number of pages in the document")
    total_characters: int = Field(..., description="Total character count across all pages")
    total_words: int = Field(..., description="Total word count across all pages")
    pages: List[PageExtraction] = Field(..., description="List of page extractions preserving page numbers")
    full_text: str = Field(..., description="Concatenated text of all pages")
    metadata: Dict[str, Any] = Field(default_factory=dict, description="Document metadata such as author, title, etc.")
    file_path: Optional[str] = Field(default=None, description="Local stored path of the uploaded file, if saved")
    source_types: Dict[str, int] = Field(default_factory=dict, description="Breakdown of pages by source type: text vs ocr")
    status: str = Field(default="success", description="Status indicator of the extraction process")

