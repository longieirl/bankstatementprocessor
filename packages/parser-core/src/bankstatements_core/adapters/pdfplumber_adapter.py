"""Adapter for pdfplumber library implementing PDF reader protocol."""

from __future__ import annotations

from pathlib import Path
from typing import TYPE_CHECKING, Any

import pdfplumber

if TYPE_CHECKING:
    from pdfplumber.page import Page
    from pdfplumber.pdf import PDF

# Resource limits for untrusted input PDFs; larger files are excluded.
DEFAULT_MAX_PDF_SIZE_BYTES = 50 * 1024 * 1024
DEFAULT_MAX_PDF_PAGES = 500


class PDFPlumberPageAdapter:
    """Adapter wrapping pdfplumber Page to implement IPDFPage protocol."""

    def __init__(self, page: Page):
        """Initialize page adapter.

        Args:
            page: pdfplumber Page object
        """
        self._page = page

    @property
    def underlying_page(self) -> Any:
        """Get the underlying pdfplumber Page object.

        This is useful for legacy code that expects pdfplumber.Page directly.

        Returns:
            The wrapped pdfplumber Page object
        """
        return self._page

    @property
    def width(self) -> float:
        """Page width in points."""
        return self._page.width

    @property
    def height(self) -> float:
        """Page height in points."""
        return self._page.height

    @property
    def page_number(self) -> int:
        """Page number (1-indexed)."""
        # pdfplumber.Page has page_number attribute but it's not in type stubs
        return self._page.page_number  # type: ignore[no-any-return, attr-defined]

    def extract_text(self) -> str:
        """Extract text from page.

        Returns:
            Text content of the page, or empty string if no text
        """
        result = self._page.extract_text()
        return result if result is not None else ""

    def extract_words(self, **kwargs: Any) -> list[dict[str, Any]]:
        """Extract words with positioning information.

        Args:
            **kwargs: Additional arguments passed to pdfplumber extract_words()

        Returns:
            List of word dictionaries with keys: text, x0, top, x1, bottom
        """
        result = self._page.extract_words(**kwargs)
        return result if result is not None else []

    def extract_tables(self, table_settings: dict[str, Any] | None = None) -> list[Any]:
        """Extract tables from page.

        Args:
            table_settings: Optional table extraction settings

        Returns:
            List of table objects
        """
        if table_settings:
            result = self._page.extract_tables(table_settings=table_settings)
        else:
            result = self._page.extract_tables()
        return result if result is not None else []

    def find_tables(self, table_settings: dict[str, Any] | None = None) -> list[Any]:
        """Find tables on page without extracting data.

        Args:
            table_settings: Optional table detection settings

        Returns:
            List of table boundary objects
        """
        if table_settings:
            # pdfplumber.Page has find_tables method but it's not in type stubs
            result = self._page.find_tables(table_settings=table_settings)  # type: ignore[attr-defined]
        else:
            result = self._page.find_tables()  # type: ignore[attr-defined]
        return result if result is not None else []

    def crop(self, bbox: tuple[float, float, float, float]) -> PDFPlumberPageAdapter:
        """Crop page to bounding box.

        Args:
            bbox: Bounding box as (x0, y0, x1, y1)

        Returns:
            Cropped page wrapped in adapter
        """
        cropped_page = self._page.crop(bbox)
        return PDFPlumberPageAdapter(cropped_page)


class PDFPlumberDocumentAdapter:
    """Adapter wrapping pdfplumber PDF to implement IPDFDocument protocol."""

    def __init__(self, pdf_doc: PDF):
        """Initialize document adapter.

        Args:
            pdf_doc: pdfplumber PDF object
        """
        self._pdf_doc = pdf_doc
        self._pages_cache: list[PDFPlumberPageAdapter] | None = None

    @property
    def pages(self) -> list[PDFPlumberPageAdapter]:
        """List of pages in document (cached)."""
        if self._pages_cache is None:
            self._pages_cache = [
                PDFPlumberPageAdapter(page) for page in self._pdf_doc.pages
            ]
        return self._pages_cache

    def __enter__(self) -> PDFPlumberDocumentAdapter:
        """Context manager entry.

        Returns:
            Self for context manager usage
        """
        return self

    def __exit__(self, *args: Any) -> None:
        """Context manager exit.

        Args:
            *args: Exception information if any
        """
        self._pdf_doc.close()


class PDFPlumberReaderAdapter:
    """Adapter implementing IPDFReader using pdfplumber."""

    def __init__(
        self,
        max_file_size_bytes: int = DEFAULT_MAX_PDF_SIZE_BYTES,
        max_pages: int = DEFAULT_MAX_PDF_PAGES,
    ):
        """Initialize with resource limits for untrusted PDFs.

        Args:
            max_file_size_bytes: Reject PDFs larger than this
            max_pages: Reject PDFs with more pages than this
        """
        self.max_file_size_bytes = max_file_size_bytes
        self.max_pages = max_pages

    def open(self, pdf_path: Path) -> PDFPlumberDocumentAdapter:
        """Open PDF document for reading.

        Args:
            pdf_path: Path to PDF file

        Returns:
            PDF document adapter

        Raises:
            FileNotFoundError: If PDF file doesn't exist
            IOError: If PDF cannot be opened or exceeds the size or page limit
        """
        try:
            # Missing files fall through so pdfplumber reports them as before
            file_size = pdf_path.stat().st_size if pdf_path.is_file() else 0
            if file_size > self.max_file_size_bytes:
                raise ValueError(
                    f"file size {file_size} bytes exceeds size limit of {self.max_file_size_bytes} bytes"
                )
            pdf_doc = pdfplumber.open(pdf_path)
            page_count = len(pdf_doc.pages)
            if page_count > self.max_pages:
                pdf_doc.close()
                raise ValueError(
                    f"{page_count} pages exceeds page limit of {self.max_pages}"
                )
            # pdfplumber.open returns pdfplumber.PDF but type system expects pdfplumber.pdf.PDF
            return PDFPlumberDocumentAdapter(pdf_doc)  # type: ignore[arg-type]
        except FileNotFoundError:
            raise FileNotFoundError(f"PDF file not found: {pdf_path}") from None
        except (OSError, ValueError, TypeError, RuntimeError) as e:
            # Expected errors: file I/O errors, invalid PDF structure, type errors, PDF library errors
            # PDFSyntaxError and other pdfminer exceptions inherit from RuntimeError or are library-specific
            raise OSError(f"Failed to open PDF {pdf_path}: {e}") from e
        except Exception as e:
            # Catch any other PDF library exceptions (PDFSyntaxError, etc.)
            # These are library-specific errors that indicate corrupted/invalid PDFs
            raise OSError(f"Failed to open PDF {pdf_path}: {e}") from e
