"""EPUB builder - assembles downloaded chapters into an EPUB file."""

import hashlib
import mimetypes
import re
from io import BytesIO
from pathlib import Path
from urllib.parse import urljoin, urlparse

from bs4 import BeautifulSoup
from ebooklib import epub

from .api import BookMeta, OreillyApi


MIME_MAP = {
    ".jpg": "image/jpeg",
    ".jpeg": "image/jpeg",
    ".png": "image/png",
    ".gif": "image/gif",
    ".svg": "image/svg+xml",
    ".webp": "image/webp",
}

DEFAULT_CSS = """
body { font-family: Georgia, serif; line-height: 1.6; margin: 1em; }
h1, h2, h3, h4, h5, h6 { font-family: Helvetica, Arial, sans-serif; }
pre, code { font-family: "Courier New", monospace; font-size: 0.9em;
    background: #f4f4f4; padding: 2px 4px; }
pre { padding: 1em; overflow-x: auto; border: 1px solid #ddd; }
img { max-width: 100%; height: auto; }
table { border-collapse: collapse; width: 100%; }
td, th { border: 1px solid #ddd; padding: 8px; }
"""


class EpubBuilder:
    def __init__(self, api: OreillyApi, meta: BookMeta):
        self.api = api
        self.meta = meta
        self.book = epub.EpubBook()
        self._images: dict[str, epub.EpubImage] = {}
        self._chapters: list[epub.EpubHtml] = []

    def build(self, progress_callback=None) -> epub.EpubBook:
        """Build the EPUB book from metadata and downloaded content."""
        self._set_metadata()
        self._add_cover()
        self._add_stylesheet()

        total = len(self.meta.flat_toc)
        for idx, toc_entry in enumerate(self.meta.flat_toc):
            if progress_callback:
                progress_callback(idx + 1, total, toc_entry["title"])

            chapter = self._build_chapter(idx, toc_entry)
            if chapter:
                self._chapters.append(chapter)
                self.book.add_item(chapter)

        self._build_toc()
        self._build_spine()
        return self.book

    def save(self, output_path: str | Path):
        """Write the EPUB file to disk."""
        output_path = Path(output_path)
        output_path.parent.mkdir(parents=True, exist_ok=True)
        epub.write_epub(str(output_path), self.book)

    def _set_metadata(self):
        self.book.set_identifier(self.meta.isbn or self.meta.identifier)
        self.book.set_title(self.meta.title)
        self.book.set_language(self.meta.language)

        for author in self.meta.authors:
            self.book.add_author(author)

        if self.meta.publisher:
            self.book.add_metadata("DC", "publisher", self.meta.publisher)
        if self.meta.description:
            self.book.add_metadata("DC", "description", self.meta.description)

    def _add_cover(self):
        """Download and embed the cover image."""
        from .api import API_BASE, LEARNING_BASE

        # Try multiple cover sources in order of quality
        cover_urls = [
            # 1. Original asset from the EPUB files (highest quality)
            (f"{API_BASE}/api/v2/epubs/urn:orm:book:{self.meta.identifier}/files/assets/cover.png", ".png"),
            (f"{API_BASE}/api/v2/epubs/urn:orm:book:{self.meta.identifier}/files/assets/cover.jpg", ".jpg"),
            # 2. Learning platform cover endpoint (good quality)
            (f"{LEARNING_BASE}/covers/urn:orm:book:{self.meta.identifier}/400w/", ".jpg"),
            (f"{LEARNING_BASE}/library/cover/{self.meta.identifier}/", ".jpg"),
        ]
        # 3. The URL from metadata (often blocked by Akamai, try last)
        if self.meta.cover_url:
            cover_urls.append((self.meta.cover_url, Path(urlparse(self.meta.cover_url).path).suffix or ".jpg"))

        for url, ext in cover_urls:
            try:
                cover_data = self.api.download_asset(url)
                if len(cover_data) > 100:  # Sanity check: not an error page
                    self.book.set_cover(f"cover{ext}", cover_data)
                    return
            except Exception:
                continue

    def _add_stylesheet(self):
        style = epub.EpubItem(
            uid="default_style",
            file_name="style/default.css",
            media_type="text/css",
            content=DEFAULT_CSS.encode("utf-8"),
        )
        self.book.add_item(style)
        self._stylesheet = style

    def _build_chapter(self, index: int, toc_entry: dict) -> epub.EpubHtml | None:
        """Download a chapter and convert it to an EpubHtml item."""
        try:
            raw_html = self.api.get_chapter_content(
                self.meta.identifier, toc_entry["filename"]
            )
        except Exception:
            return None

        if not raw_html or len(raw_html.strip()) < 20:
            return None

        soup = BeautifulSoup(raw_html, "lxml")

        # Extract only the body content if full HTML page
        body = soup.find("body")
        if body:
            content_html = body.decode_contents()
        else:
            content_html = str(soup)

        # Process images - download and embed them
        content_html = self._process_images(content_html, toc_entry)

        filename = f"chapter_{index:04d}.xhtml"
        title = toc_entry.get("title", f"Chapter {index + 1}")

        chapter = epub.EpubHtml(
            title=title,
            file_name=filename,
            lang=self.meta.language,
        )
        chapter.content = content_html.encode("utf-8")
        chapter.add_item(self._stylesheet)
        return chapter

    def _process_images(self, html: str, toc_entry: dict) -> str:
        """Find all images in HTML, download them, and update src paths."""
        from .api import API_BASE
        base_url = f"{API_BASE}/api/v2/epubs/urn:orm:book:{self.meta.identifier}/files/"

        soup = BeautifulSoup(html, "lxml")
        for img in soup.find_all("img"):
            src = img.get("src") or img.get("data-original-src")
            if not src:
                continue

            # Resolve relative URLs against the book's files endpoint
            if not src.startswith("http"):
                src = urljoin(base_url + toc_entry["filename"], src)

            # Generate a unique filename based on URL hash
            url_hash = hashlib.md5(src.encode()).hexdigest()[:12]
            ext = Path(urlparse(src).path).suffix or ".jpg"
            img_filename = f"images/{url_hash}{ext}"

            if img_filename not in self._images:
                try:
                    img_data = self.api.download_asset(src)
                    mime = MIME_MAP.get(ext.lower(), "image/jpeg")
                    epub_img = epub.EpubImage(
                        uid=url_hash,
                        file_name=img_filename,
                        media_type=mime,
                        content=img_data,
                    )
                    self.book.add_item(epub_img)
                    self._images[img_filename] = epub_img
                except Exception:
                    continue

            img["src"] = img_filename
            # Remove srcset to avoid broken references
            if img.get("srcset"):
                del img["srcset"]

        # Return the inner content (without <html>/<body> wrappers lxml adds)
        body = soup.find("body")
        return body.decode_contents() if body else str(soup)

    def _build_toc(self):
        """Build the table of contents."""
        toc = []
        for ch in self._chapters:
            toc.append(epub.Link(ch.file_name, ch.title, ch.id))

        self.book.toc = toc
        self.book.add_item(epub.EpubNcx())
        self.book.add_item(epub.EpubNav())

    def _build_spine(self):
        """Build the reading order."""
        self.book.spine = ["nav"] + self._chapters
