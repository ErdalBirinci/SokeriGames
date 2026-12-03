#!/usr/bin/env python3
"""Static checks for the SOKERI site.

    python tools/check-site.py            # local files only
    python tools/check-site.py --online   # also request every external link

Checks, per page: every internal href/src resolves, title and description
length, canonical, one h1, image alt text, duplicate ids, target=_blank has
rel=noopener, and every JSON-LD block parses. Exit code 1 means something to
fix; the print layout is checked separately by tools/print-check.py.
"""

from __future__ import annotations

import argparse
import glob
import json
import os
import re
import sys
import urllib.parse
import urllib.request

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
SITE_PREFIX = "/SokeriGames/"


def pages() -> list[str]:
    found = glob.glob(os.path.join(ROOT, "*.html"))
    found += glob.glob(os.path.join(ROOT, "games", "*.html"))
    return sorted(found)


def attr(tag: str, name: str) -> str:
    match = re.search(r'\b%s\s*=\s*"([^"]*)"' % name, tag, re.I)
    return match.group(1) if match else ""


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--online", action="store_true", help="also fetch external links")
    args = parser.parse_args()

    problems: list[str] = []
    externals: set[str] = set()
    checked = 0

    for path in pages():
        name = os.path.relpath(path, ROOT).replace("\\", "/")
        raw = open(path, encoding="utf-8", newline="").read()
        html = raw.replace("\r\n", "\n")

        def problem(message: str) -> None:
            problems.append(f"{name}: {message}")

        title = re.search(r"<title[^>]*>(.*?)</title>", html, re.I | re.S)
        title_text = re.sub(r"\s+", " ", title.group(1)).strip() if title else ""
        if not title_text:
            problem("no <title>")
        elif not 15 <= len(title_text) <= 70:
            problem(f"title is {len(title_text)} characters")

        description = re.search(r'<meta[^>]+name="description"[^>]+content="([^"]*)"', html, re.I)
        if not description:
            problem("no meta description")
        elif not 50 <= len(description.group(1)) <= 170:
            problem(f"description is {len(description.group(1))} characters")

        if 'class="skip"' not in html and "class='skip'" not in html:
            problem("no skip link")

        if "404.html" not in name:
            if 'rel="canonical"' not in html:
                problem("no canonical")
            if 'property="og:image"' not in html:
                problem("no og:image")

        h1 = re.findall(r"<h1\b", html, re.I)
        if len(h1) != 1:
            problem(f"{len(h1)} h1 elements")

        if not re.search(r'<html[^>]+lang="[a-z]{2}', html, re.I):
            problem("no lang on <html>")

        ids = re.findall(r'\bid="([^"]+)"', html)
        duplicates = sorted({value for value in ids if ids.count(value) > 1})
        if duplicates:
            problem("duplicate ids: " + ", ".join(duplicates))

        for tag in re.findall(r"<img\b[^>]*>", html, re.I):
            if not re.search(r"\balt=", tag):
                problem("image without alt: " + attr(tag, "src"))

        for tag in re.findall(r"<a\b[^>]*>", html, re.I):
            if attr(tag, "target") == "_blank" and "noopener" not in attr(tag, "rel"):
                problem("target=_blank without rel=noopener: " + attr(tag, "href"))

        for block in re.findall(r'<script type="application/ld\+json">(.*?)</script>', html, re.S):
            try:
                json.loads(block)
            except json.JSONDecodeError as error:
                problem(f"JSON-LD does not parse: {error}")

        for reference in re.findall(r'(?:href|src)="([^"]+)"', html):
            if reference.startswith(("data:", "mailto:", "tel:", "javascript:", "#")):
                continue
            if reference.startswith("http"):
                externals.add(reference.split("#")[0])
                continue
            target = reference.split("#")[0].split("?")[0]
            if not target:
                continue
            if target.startswith(SITE_PREFIX):
                target = target[len(SITE_PREFIX):]
            resolved = os.path.normpath(os.path.join(os.path.dirname(path), target))
            if target.endswith("/") or os.path.isdir(resolved):
                resolved = os.path.join(resolved, "index.html")
            if not os.path.isfile(resolved):
                problem(f"missing file for {reference}")
        checked += 1

    if args.online:
        for url in sorted(externals):
            try:
                request = urllib.request.Request(url, method="GET", headers={"User-Agent": "Mozilla/5.0"})
                with urllib.request.urlopen(request, timeout=25) as response:
                    if response.status >= 400:
                        problems.append(f"{url}: HTTP {response.status}")
            except Exception as error:  # noqa: BLE001
                problems.append(f"{url}: {error}")

    print(f"{checked} pages, {len(externals)} external links"
          + (" (fetched)" if args.online else " (not fetched; pass --online)"))
    for entry in problems:
        print("  " + entry)
    print(f"{len(problems)} problems")
    return 1 if problems else 0


if __name__ == "__main__":
    raise SystemExit(main())
