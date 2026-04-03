"""High-level downloader that orchestrates fetching and building books."""

import re
import subprocess
import shutil
from pathlib import Path

from .api import OreillyApi, BookMeta
from .epub_builder import EpubBuilder


def sanitize_filename(name: str) -> str:
    """Remove characters that are invalid in filenames."""
    name = re.sub(r'[<>:"/\\|?*]', "", name)
    name = name.strip(". ")
    return name[:200]  # Limit length


class BookDownloader:
    def __init__(self, api: OreillyApi, output_dir: str | Path = "downloads"):
        self.api = api
        self.output_dir = Path(output_dir)
        self.output_dir.mkdir(parents=True, exist_ok=True)

    def download_book(
        self,
        book_id: str,
        fmt: str = "epub",
        progress_callback=None,
    ) -> Path:
        """Download a book and return the output file path.

        Args:
            book_id: Book ID, ISBN, or O'Reilly URL.
            fmt: Output format - "epub" or "pdf".
            progress_callback: Optional callable(current, total, title).

        Returns:
            Path to the downloaded file.
        """
        meta = self.api.get_book_metadata(book_id)
        epub_path = self._build_epub(meta, progress_callback)

        if fmt == "pdf":
            pdf_path = epub_path.with_suffix(".pdf")
            self._convert_to_pdf(epub_path, pdf_path)
            return pdf_path

        return epub_path

    def _build_epub(self, meta: BookMeta, progress_callback=None) -> Path:
        """Build an EPUB file from book metadata."""
        builder = EpubBuilder(self.api, meta)
        builder.build(progress_callback=progress_callback)

        filename = sanitize_filename(f"{meta.title} - {', '.join(meta.authors)}")
        epub_path = self.output_dir / f"{filename}.epub"
        builder.save(epub_path)
        return epub_path

    @staticmethod
    def _convert_to_pdf(epub_path: Path, pdf_path: Path):
        """Convert EPUB to PDF using Calibre's ebook-convert if available."""
        ebook_convert = shutil.which("ebook-convert")
        if not ebook_convert:
            raise RuntimeError(
                "PDF conversion requires Calibre's 'ebook-convert' tool.\n"
                "Install Calibre from https://calibre-ebook.com/download\n"
                "and make sure 'ebook-convert' is in your PATH."
            )
        subprocess.run(
            [ebook_convert, str(epub_path), str(pdf_path)],
            check=True,
            capture_output=True,
        )
