#!/usr/bin/env python3
"""O'Reilly Book Downloader - Download books from your O'Reilly subscription."""

import argparse
import getpass
import sys

from rich.console import Console
from rich.progress import Progress, SpinnerColumn, TextColumn, BarColumn, TaskProgressColumn
from rich.table import Table
from rich.panel import Panel
from rich.prompt import Prompt, IntPrompt

from oreilly.auth import OreillyAuth, AuthError
from oreilly.api import OreillyApi, ApiError
from oreilly.downloader import BookDownloader

console = Console()


def authenticate(args) -> OreillyAuth:
    """Handle authentication flow."""
    auth = OreillyAuth()

    # Try saved session first
    if not args.no_cache:
        with console.status("Checking saved session..."):
            if auth.load_saved_session():
                console.print("[green]Restored saved session.[/green]")
                return auth

    # Cookie-based auth
    if args.cookie:
        with console.status("Authenticating with cookies..."):
            auth.login_with_cookie(args.cookie)
            console.print("[green]Authenticated via cookies.[/green]")
            return auth

    # Interactive login
    console.print(Panel(
        "[bold]O'Reilly Login[/bold]\n"
        "Enter your O'Reilly Learning credentials.\n"
        "Alternatively, use --cookie to authenticate with browser cookies.",
        title="Authentication",
    ))
    email = args.email or Prompt.ask("Email")
    password = args.password or getpass.getpass("Password: ")

    headless = not getattr(args, "no_headless", False)
    with console.status("Logging in via browser..." if headless else ""):
        auth.login(email, password, headless=headless)
    console.print("[green]Login successful![/green]")
    return auth


def cmd_download(args):
    """Download a book by ID or URL."""
    try:
        auth = authenticate(args)
    except AuthError as e:
        console.print(f"[red]Authentication error:[/red] {e}")
        sys.exit(1)

    api = OreillyApi(auth.get_session())
    downloader = BookDownloader(api, output_dir=args.output)

    book_input = args.book
    fmt = args.format

    # Show book info before downloading
    try:
        with console.status("Fetching book information..."):
            book_id = OreillyApi.extract_book_id(book_input)
            meta = api.get_book_metadata(book_id)

        console.print(Panel(
            f"[bold]{meta.title}[/bold]\n"
            f"Authors: {', '.join(meta.authors)}\n"
            f"Publisher: {meta.publisher}\n"
            f"ISBN: {meta.isbn}\n"
            f"Chapters: {len(meta.flat_toc)}",
            title="Book Details",
        ))
    except ApiError as e:
        console.print(f"[red]API error:[/red] {e}")
        sys.exit(1)

    # Download with progress bar
    try:
        with Progress(
            SpinnerColumn(),
            TextColumn("[progress.description]{task.description}"),
            BarColumn(),
            TaskProgressColumn(),
            console=console,
        ) as progress:
            task = progress.add_task("Downloading chapters...", total=len(meta.flat_toc))

            def on_progress(current, total, title):
                progress.update(task, completed=current, description=f"[cyan]{title[:60]}[/cyan]")

            output_path = downloader.download_book(book_input, fmt=fmt, progress_callback=on_progress)

        console.print(f"\n[green bold]Download complete![/green bold]")
        console.print(f"Saved to: [blue]{output_path}[/blue]")

    except ApiError as e:
        console.print(f"\n[red]Download error:[/red] {e}")
        sys.exit(1)
    except RuntimeError as e:
        console.print(f"\n[red]Error:[/red] {e}")
        sys.exit(1)


def cmd_search(args):
    """Search for books."""
    try:
        auth = authenticate(args)
    except AuthError as e:
        console.print(f"[red]Authentication error:[/red] {e}")
        sys.exit(1)

    api = OreillyApi(auth.get_session())

    with console.status(f"Searching for '{args.query}'..."):
        results = api.search_books(args.query, limit=args.limit)

    if not results:
        console.print("[yellow]No results found.[/yellow]")
        return

    table = Table(title=f"Search Results for '{args.query}'")
    table.add_column("#", style="dim", width=4)
    table.add_column("Title", style="bold")
    table.add_column("Authors")
    table.add_column("ID", style="cyan")

    for i, book in enumerate(results, 1):
        authors = ", ".join(book["authors"]) if book["authors"] else "N/A"
        table.add_row(str(i), book["title"], authors, book["id"])

    console.print(table)

    # Interactive download option
    if args.interactive:
        choice = IntPrompt.ask(
            "\nEnter book number to download (0 to cancel)",
            default=0,
        )
        if 0 < choice <= len(results):
            book = results[choice - 1]
            console.print(f"\nDownloading: [bold]{book['title']}[/bold]")
            downloader = BookDownloader(api, output_dir=args.output)
            try:
                with Progress(
                    SpinnerColumn(),
                    TextColumn("[progress.description]{task.description}"),
                    BarColumn(),
                    TaskProgressColumn(),
                    console=console,
                ) as progress:
                    # We need to get metadata first for the total
                    meta = api.get_book_metadata(book["id"])
                    task = progress.add_task("Downloading...", total=len(meta.flat_toc))

                    def on_progress(current, total, title):
                        progress.update(task, completed=current, description=f"[cyan]{title[:60]}[/cyan]")

                    output_path = downloader.download_book(book["id"], fmt=args.format, progress_callback=on_progress)

                console.print(f"\n[green bold]Download complete![/green bold]")
                console.print(f"Saved to: [blue]{output_path}[/blue]")
            except (ApiError, RuntimeError) as e:
                console.print(f"\n[red]Error:[/red] {e}")


def main():
    parser = argparse.ArgumentParser(
        description="O'Reilly Book Downloader - Download books from your O'Reilly subscription",
        formatter_class=argparse.RawDescriptionHelpFormatter,
        epilog="""\
Examples:
  %(prog)s download 9781098131067
  %(prog)s download "https://learning.oreilly.com/library/view/fluent-python/9781492056348/" --format pdf
  %(prog)s search "Python" --interactive
  %(prog)s download 9781098131067 --cookie "BrowserCookie=abc123; orm-jwt=xyz789"
        """,
    )

    # Shared parent parser for common options (auth, output, format)
    common = argparse.ArgumentParser(add_help=False)
    auth_group = common.add_argument_group("Authentication")
    auth_group.add_argument("--email", "-e", help="O'Reilly account email")
    auth_group.add_argument("--password", "-p", help="O'Reilly account password (prompted if not given)")
    auth_group.add_argument("--cookie", "-c", help="Browser cookie string for authentication")
    auth_group.add_argument("--no-cache", action="store_true", help="Don't use saved session")
    auth_group.add_argument("--no-headless", action="store_true", help="Show browser window during login (for debugging)")
    common.add_argument("--output", "-o", default="downloads", help="Output directory (default: downloads)")
    common.add_argument("--format", "-f", choices=["epub", "pdf"], default="epub", help="Output format (default: epub)")

    subparsers = parser.add_subparsers(dest="command", help="Available commands")

    # Download command
    dl_parser = subparsers.add_parser("download", aliases=["dl"], parents=[common], help="Download a book by ID or URL")
    dl_parser.add_argument("book", help="Book ID, ISBN, or O'Reilly URL")

    # Search command
    search_parser = subparsers.add_parser("search", aliases=["s"], parents=[common], help="Search for books")
    search_parser.add_argument("query", help="Search query")
    search_parser.add_argument("--limit", "-l", type=int, default=10, help="Max results (default: 10)")
    search_parser.add_argument("--interactive", "-i", action="store_true", help="Prompt to download from results")

    args = parser.parse_args()

    if not args.command:
        parser.print_help()
        sys.exit(0)

    console.print(Panel(
        "[bold blue]O'Reilly Book Downloader[/bold blue]",
        subtitle="For personal use with your O'Reilly subscription",
    ))

    if args.command in ("download", "dl"):
        cmd_download(args)
    elif args.command in ("search", "s"):
        cmd_search(args)


if __name__ == "__main__":
    main()
