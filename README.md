# O'Reilly Book Downloader

A command-line tool to download books from your [O'Reilly Learning](https://learning.oreilly.com) subscription in **EPUB** or **PDF** format, ready to read on your Kindle or any other e-reader.

> **Disclaimer:** Requires an active O'Reilly subscription. This tool is intended for **personal use only**. Do not use it to distribute or share copyrighted content. Respect O'Reilly's terms of service.

## Requirements

- Python 3.10 or higher
- Google Chrome installed (required for credential-based login)
- (Optional) [Calibre](https://calibre-ebook.com/download) for PDF conversion

## Installation

```bash
# Clone or copy the project
cd "Oreilly Downloader"

# Create a virtual environment (recommended)
python -m venv venv
venv\Scripts\activate        # Windows
# source venv/bin/activate   # Linux/macOS

# Install dependencies
pip install -r requirements.txt
```

## Authentication

The tool supports three authentication methods:

### 1. Credential login (uses Selenium + Chrome)

Automated login opens a Chrome browser (headless by default) to authenticate, since the O'Reilly API is protected by Akamai Bot Manager.

```bash
python main.py download 9781098131067
# You will be prompted for your email and password
```

Or pass credentials directly via flags:

```bash
python main.py download 9781098131067 --email your@email.com --password yourpassword
```

If headless login fails, you can open the browser window to debug:

```bash
python main.py download 9781098131067 --no-headless
```

### 2. Browser cookies

If automated login does not work (corporate SSO, captcha, etc.), you can copy cookies from your browser:

1. Log in to [learning.oreilly.com](https://learning.oreilly.com) in your browser
2. Open the browser console (F12 → **Console** tab)
3. Paste and run this script:

```javascript
copy(document.cookie); console.log("Cookies copied to clipboard!");
```

4. Your cookies are now in the clipboard. Use them with the `--cookie` flag:

```bash
python main.py download 9781098131067 --cookie "<paste here>"
```

> **Note:** If `copy()` does not work in your browser, use this alternative to display the cookies for manual copying:
> ```javascript
> prompt("Copy these cookies (Ctrl+A, Ctrl+C):", document.cookie);
> ```

### 3. Saved session (automatic)

After a successful authentication, cookies are saved to `~/.oreilly/cookies.json`. On subsequent runs the session is reused automatically.

To force a new login:

```bash
python main.py download 9781098131067 --no-cache
```

## Usage

### How to find the book ID

Every book on O'Reilly has a unique identifier that appears in its URL:

```
https://learning.oreilly.com/library/view/fluent-python/9781492056348/
                                                         ↑
                                                    this is the book ID (ISBN-13)
```

You can also find it on the book's page — it is the 13-digit number in the URL path. Alternatively, use the `search` command to look up a book and copy its ID from the results.

### Download a book

You can pass the book ID (ISBN), or the full O'Reilly URL:

```bash
# By book ID / ISBN
python main.py download 9781098131067

# By full URL (the ID is extracted automatically)
python main.py download "https://learning.oreilly.com/library/view/fluent-python/9781492056348/"

# In PDF format (requires Calibre)
python main.py download 9781098131067 --format pdf

# Specify output directory
python main.py download 9781098131067 --output ./my-books
```

### Search for books

```bash
# Search books
python main.py search "Python"

# Search with a result limit
python main.py search "Kubernetes" --limit 20

# Search and download interactively
python main.py search "Machine Learning" --interactive
```

`--interactive` mode displays the results and lets you pick a book to download directly.

### Aliases

Commands have short aliases:

```bash
python main.py dl 9781098131067     # alias for 'download'
python main.py s "Python"           # alias for 'search'
```

## All options

```
usage: main.py {download,dl,search,s} [options]

Authentication:
  --email, -e          O'Reilly account email
  --password, -p       Password (prompted interactively if not provided)
  --cookie, -c         Browser cookie string
  --no-cache           Do not use the saved session
  --no-headless        Show the browser during login (for debugging)

Options:
  --output, -o         Output directory (default: downloads)
  --format, -f         Output format: epub or pdf (default: epub)

Commands:
  download (dl)        Download a book by ID or URL
  search (s)           Search for books
    --limit, -l        Maximum number of results (default: 10)
    --interactive, -i  Choose and download from the search results
```

## Project structure

```
Oreilly Downloader/
├── main.py                  # CLI entry point
├── requirements.txt         # Python dependencies
├── README.md                # This file
└── oreilly/
    ├── __init__.py
    ├── auth.py              # Authentication (Selenium + cookies)
    ├── api.py               # API client (metadata, chapters, TOC)
    ├── downloader.py        # Download orchestrator
    └── epub_builder.py      # EPUB file builder
```

## PDF conversion

PDF conversion uses Calibre's `ebook-convert`. To enable it:

1. Install [Calibre](https://calibre-ebook.com/download)
2. Make sure `ebook-convert` is in your PATH:
   - **Windows:** The Calibre installer usually adds it automatically. If not, add `C:\Program Files\Calibre2\` to your PATH variable.
   - **macOS:** `ln -s /Applications/calibre.app/Contents/MacOS/ebook-convert /usr/local/bin/`
   - **Linux:** Installed automatically with the Calibre package.

## Troubleshooting

| Problem | Solution |
|---------|----------|
| `Selenium is required` | Install with `pip install selenium` and make sure Chrome is installed. |
| `Login timed out` | Use `--no-headless` to see the browser. Check your credentials. |
| `Session expired` | Use `--no-cache` to force a new login. |
| `Access denied` | Session has expired. Log in again with `--no-cache`. |
| `Resource not found` | Check that the book ISBN or URL is correct. |
| `PDF conversion requires Calibre` | Install Calibre and add `ebook-convert` to your PATH. |
| Rate limiting (HTTP 429) | The tool handles this automatically with retries. |

## Reading on Kindle

Once the EPUB is downloaded:

1. **Send by email:** Send the `.epub` file to your Kindle email address (found in Amazon → Manage Your Content and Devices → Preferences → Personal Document Settings).
2. **USB:** Connect your Kindle via USB and copy the file to the `documents` folder.
3. **Send to Kindle:** Use Amazon's [Send to Kindle](https://www.amazon.com/sendtokindle) app.

> Modern Kindles support EPUB natively. If you have an older model, use PDF conversion or convert to MOBI with Calibre.
