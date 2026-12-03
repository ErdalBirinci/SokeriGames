#!/usr/bin/env python3
"""Print QA for the SOKERI site.

Prints every page to PDF twice (Letter and A4), then reports, per page and
paper: how many sheets came out, whether each sheet carries the footer and the
right "n / total", whether anything spilled past the margins or onto the footer,
how much colour ink the sheet needs, and how full the last sheet is.

    python tools/print-check.py

Any failure (missing footer, wrong numbering, overflow, overlap, wrong paper
size) makes the script exit 1, so it can be used as a check in a workflow.

Requires Google Chrome and PyMuPDF (`pip install pymupdf`).
"""

from __future__ import annotations

import argparse
import functools
import glob
import os
import shutil
import subprocess
import sys
import tempfile
import threading
from http.server import SimpleHTTPRequestHandler, ThreadingHTTPServer
from urllib.parse import urlparse, parse_qs

try:  # PyMuPDF renamed its module; accept both.
    import pymupdf as fitz
except ImportError:  # pragma: no cover - older wheels
    try:
        import fitz
    except ImportError:
        sys.exit("PyMuPDF is required: pip install pymupdf")

FOOTER = "erdalbirinci.github.io/SokeriGames"
PAPERS = {  # name -> (width, height, css @page size)
    "letter": (612.0, 792.0, "letter"),
    "a4": (595.0, 842.0, "A4"),
}
# @page margin is 14mm on the sides and bottom, so text must stay inside it.
MARGIN = 14 * 72 / 25.4
TOL = 2.0


def find_chrome(explicit: str | None) -> str:
    if explicit:
        return explicit
    for env in ("CHROME", "GOOGLE_CHROME"):
        if os.environ.get(env):
            return os.environ[env]
    candidates = [
        r"C:\Program Files\Google\Chrome\Application\chrome.exe",
        r"C:\Program Files (x86)\Google\Chrome\Application\chrome.exe",
        os.path.expandvars(r"%LOCALAPPDATA%\Google\Chrome\Application\chrome.exe"),
        "/Applications/Google Chrome.app/Contents/MacOS/Google Chrome",
    ]
    for path in candidates:
        if os.path.isfile(path):
            return path
    for name in ("google-chrome", "chromium", "chromium-browser", "chrome"):
        found = shutil.which(name)
        if found:
            return found
    sys.exit("Chrome not found; pass --chrome /path/to/chrome")


class SiteServer(ThreadingHTTPServer):
    """Serves the site and, for `?paper=a4`, injects an A4 @page size.

    The size has to come from CSS, and the copy that styles.css loads must live
    beside it so the relative font URLs still resolve; injecting into the served
    HTML avoids writing any temporary file into the project.
    """

    daemon_threads = True

    def __init__(self, root: str):
        handler = functools.partial(_InjectingHandler, directory=root)
        super().__init__(("127.0.0.1", 0), handler)
        self.port = self.server_address[1]


class _InjectingHandler(SimpleHTTPRequestHandler):
    root = "."

    def do_GET(self):  # noqa: N802 - stdlib naming
        parsed = urlparse(self.path)
        query = parse_qs(parsed.query)
        if parsed.path.endswith(".html") and "paper" in query:
            path = os.path.join(self.root, parsed.path.lstrip("/"))
            if os.path.isfile(path):
                with open(path, encoding="utf-8") as handle:
                    html = handle.read()
                size = PAPERS_BY_ID.get(query["paper"][0], "letter")
                style = f'<style>@page {{ size: {size}; }}</style>'
                head = html.lower().find("</head>")
                html = html[:head] + style + html[head:] if head > 0 else html + style
                body = html.encode("utf-8")
                self.send_response(200)
                self.send_header("Content-Type", "text/html; charset=utf-8")
                self.send_header("Content-Length", str(len(body)))
                self.end_headers()
                self.wfile.write(body)
                return
        super().do_GET()

    def log_message(self, *args):  # keep the report readable
        pass


PAPERS_BY_ID = {name: css for name, (_, _, css) in PAPERS.items()}


def print_page(chrome: str, url: str, pdf: str, profile: str) -> None:
    subprocess.run(
        [
            chrome,
            "--headless=new",
            "--disable-gpu",
            "--hide-scrollbars",
            f"--user-data-dir={profile}",
            "--no-pdf-header-footer",
            "--print-to-pdf-no-header",
            f"--print-to-pdf={pdf}",
            url,
        ],
        check=True,
        capture_output=True,
    )


def text_blocks(page):
    return [b for b in page.get_text("blocks") if b[4].strip()]


def inspect(pdf: str, paper: str) -> dict:
    doc = fitz.open(pdf)
    width, height, _ = PAPERS[paper]
    sheets = doc.page_count
    problems: list[str] = []
    ink = 0
    max_x = 0.0
    footer_top = None
    content_bottom = 0.0
    numbering_ok = True
    footer_pages = 0

    for index, page in enumerate(doc):
        if abs(page.rect.width - width) > TOL or abs(page.rect.height - height) > TOL:
            problems.append(f"p{index + 1}: paper {page.rect.width:.0f}x{page.rect.height:.0f}")

        footers = [b for b in text_blocks(page) if FOOTER in b[4]]
        if len(footers) != 1:
            problems.append(f"p{index + 1}: {len(footers)} footers")
        else:
            footer_pages += 1
            footer_top = footers[0][1]
            if not footers[0][4].strip().endswith(f"{index + 1} / {sheets}"):
                numbering_ok = False
                problems.append(f"p{index + 1}: numbering {footers[0][4].strip()[-12:]!r}")

        content = [b for b in text_blocks(page) if FOOTER not in b[4]]
        if content:
            content_bottom = max(b[3] for b in content)
            for block in content:
                max_x = max(max_x, block[2])

        for drawing in page.get_drawings():
            max_x = max(max_x, drawing["rect"].x1)
            for colour in (drawing.get("color"), drawing.get("fill")):
                if colour and max(colour) - min(colour) > 0.15:
                    ink += 1
                    break
        for image in page.get_image_info():
            max_x = max(max_x, image["bbox"][2])

        if footer_top is not None and content_bottom > footer_top - TOL:
            problems.append(f"p{index + 1}: text runs into the footer")

    if max_x > width - MARGIN + TOL:
        problems.append(f"right edge {max_x:.0f} > {width - MARGIN:.0f}")

    last = doc[-1]
    content = [b for b in text_blocks(last) if FOOTER not in b[4]]
    top = min(b[1] for b in content) if content else MARGIN
    bottom = max(b[3] for b in content) if content else MARGIN
    fill = 100 * (bottom - top) / (height - MARGIN - 40)
    doc.close()
    return {
        "sheets": sheets,
        "footer_pages": footer_pages,
        "numbering_ok": numbering_ok,
        "max_x": max_x,
        "ink": ink,
        "fill": fill,
        "problems": problems,
    }


def main() -> int:
    parser = argparse.ArgumentParser(description="Print QA for the site.")
    parser.add_argument("--chrome", help="path to the Chrome binary")
    parser.add_argument("--root", default=os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
    parser.add_argument("--pages", help="comma separated page names (default: every root .html)")
    parser.add_argument("--keep", metavar="DIR", help="keep the PDFs in DIR")
    parser.add_argument("--papers", default="letter,a4", help="comma separated: letter,a4")
    args = parser.parse_args()

    root = os.path.abspath(args.root)
    chrome = find_chrome(args.chrome)
    if args.pages:
        pages = [f"{name.removesuffix('.html')}.html" for name in args.pages.split(",")]
    else:
        pages = sorted(
            os.path.basename(p) for p in glob.glob(os.path.join(root, "*.html"))
            if not os.path.basename(p).startswith("_")
        )
    papers = [p.strip() for p in args.papers.split(",") if p.strip() in PAPERS]
    if not pages or not papers:
        sys.exit("nothing to print")

    work = tempfile.mkdtemp(prefix="print-check-")
    profile = os.path.join(work, "chrome")
    server = SiteServer(root)
    threading.Thread(target=server.serve_forever, daemon=True).start()
    base = f"http://127.0.0.1:{server.port}"

    rows, failures, warnings = [], 0, 0
    try:
        for page in pages:
            for paper in papers:
                pdf = os.path.join(work, f"{page[:-5]}-{paper}.pdf")
                print_page(chrome, f"{base}/{page}?paper={paper}", pdf, profile)
                result = inspect(pdf, paper)
                bad = bool(result["problems"])
                failures += bad
                warn = result["ink"] > 0 or result["fill"] < 15
                warnings += warn and not bad
                rows.append((page, paper, result, bad, warn))
    finally:
        server.shutdown()
        if args.keep:
            os.makedirs(args.keep, exist_ok=True)
            for name in os.listdir(work):
                source = os.path.join(work, name)
                if os.path.isfile(source):
                    shutil.copy2(source, args.keep)
        shutil.rmtree(work, ignore_errors=True)

    header = f"{'page':<26}{'paper':<8}{'sheets':>7}{'footer':>8}{'number':>8}{'edge':>7}{'ink':>5}{'last':>6}  status"
    print(header)
    print("-" * len(header))
    for page, paper, result, bad, warn in rows:
        status = "FAIL: " + "; ".join(result["problems"]) if bad else ("warn" if warn else "ok")
        print(
            f"{page:<26}{paper:<8}{result['sheets']:>7}"
            f"{result['footer_pages']:>8}{'ok' if result['numbering_ok'] else 'BAD':>8}"
            f"{result['max_x']:>7.0f}{result['ink']:>5}{result['fill']:>5.0f}%  {status}"
        )
    print(f"\n{len(rows)} checks | {failures} failed | {warnings} warnings")
    return 1 if failures else 0


if __name__ == "__main__":
    raise SystemExit(main())
