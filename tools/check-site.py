#!/usr/bin/env python3
"""Static checks for the SOKERI site.

    python tools/check-site.py            # local files only
    python tools/check-site.py --online   # also request every external link

Checks, per page: every internal href/src resolves, title and description
length, canonical, one h1, image alt text, duplicate ids, target=_blank has
rel=noopener, and every JSON-LD block parses. It also checks that the hub's
offline FAQ matches the non-caching worker in sw.js. Exit code 1 means
something to fix; the print layout is checked separately by
tools/print-check.py.
"""

from __future__ import annotations

import argparse
import glob
import html
import json
import os
import re
import sys
import urllib.parse
import urllib.request

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
SITE_PREFIX = "/SokeriGames/"
OFFLINE_QUESTION = "Do they work offline or on a school network?"


def pages() -> list[str]:
    found = glob.glob(os.path.join(ROOT, "*.html"))
    found += glob.glob(os.path.join(ROOT, "games", "*.html"))
    return sorted(found)


def attr(tag: str, name: str) -> str:
    match = re.search(r'\b%s\s*=\s*"([^"]*)"' % name, tag, re.I)
    return match.group(1) if match else ""


def plain_text(fragment: str) -> str:
    return re.sub(r"\s+", " ", html.unescape(re.sub(r"<[^>]+>", "", fragment))).strip()


def check_offline_claim(problems: list[str]) -> None:
    """Keep the hub's offline copy true while sw.js caches nothing."""
    index_path = os.path.join(ROOT, "index.html")
    sw_path = os.path.join(ROOT, "sw.js")
    if not os.path.isfile(index_path) or not os.path.isfile(sw_path):
        problems.append("offline contract: index.html or sw.js is missing")
        return

    with open(index_path, encoding="utf-8", newline="") as handle:
        page = handle.read().replace("\r\n", "\n")
    with open(sw_path, encoding="utf-8", newline="") as handle:
        worker = handle.read().replace("\r\n", "\n")

    if re.search(r"addEventListener\s*\(\s*['\"]fetch['\"]", worker) or re.search(r"caches\.open|cache\.put", worker):
        problems.append(
            "offline contract: sw.js now implements an offline layer; update the hub's offline answer and this check"
        )

    visible = re.search(
        r"<summary>\s*" + re.escape(OFFLINE_QUESTION) + r"\s*</summary>\s*<p>(.*?)</p>",
        page,
        re.I | re.S,
    )
    visible_text = plain_text(visible.group(1)) if visible else ""

    jsonld_text = ""
    for block in re.findall(r'<script type="application/ld\+json">(.*?)</script>', page, re.S):
        try:
            data = json.loads(block)
        except json.JSONDecodeError:
            continue
        if not isinstance(data, dict) or data.get("@type") != "FAQPage":
            continue
        for entry in data.get("mainEntity", []):
            if entry.get("name") == OFFLINE_QUESTION:
                answer = entry.get("acceptedAnswer", {})
                if isinstance(answer, dict):
                    jsonld_text = plain_text(answer.get("text", ""))
                break
        if jsonld_text:
            break

    if not visible_text:
        problems.append("offline contract: no visible offline FAQ answer")
    if not jsonld_text:
        problems.append("offline contract: no JSON-LD offline FAQ answer")
    if visible_text and jsonld_text and visible_text != jsonld_text:
        problems.append("offline contract: the visible and JSON-LD offline answers differ")

    answer = visible_text or jsonld_text
    if answer:
        prefix = "SokerDeck and 3 A.M. keep working once loaded"
        if not answer.startswith(prefix):
            problems.append(f'offline contract: answer must start with "{prefix}"')
        if not re.search(r"this page needs a connection", answer, re.I):
            problems.append("offline contract: answer must say this page needs a connection")
        if re.search(
            r"this page[^.]{0,120}?(keep working|works? offline|runs? offline|plays? offline|no connection)",
            answer,
            re.I,
        ):
            problems.append("offline contract: answer still claims this page works offline")

        offline_part = re.split(r"this page needs a connection", answer, maxsplit=1, flags=re.I)[0]
        for game in ("HypoDash", "CarbGuessr", "Pancreas Inc.", "SokeriPet"):
            if re.search(re.escape(game), offline_part, re.I):
                problems.append(f"offline contract: {game} appears in the offline sentence")
            if not re.search(re.escape(game), answer, re.I):
                problems.append(f"offline contract: answer does not mention {game} as needing a connection")

    craft = re.search(r"<strong>Offline where it matters\.</strong>\s*(.*?)</li>", page, re.I | re.S)
    craft_text = plain_text(craft.group(1)) if craft else ""
    if not craft_text:
        problems.append("offline contract: no craft-list offline claim")
    else:
        if "SokerDeck" not in craft_text or "3 A.M." not in craft_text:
            problems.append("offline contract: craft list must name SokerDeck and 3 A.M.")
        for game in ("HypoDash", "CarbGuessr", "Pancreas Inc.", "SokeriPet"):
            if game in craft_text:
                problems.append(f"offline contract: craft list names {game} as offline")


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

    check_offline_claim(problems)

    print(f"{checked} pages, {len(externals)} external links"
          + (" (fetched)" if args.online else " (not fetched; pass --online)"))
    for entry in problems:
        print("  " + entry)
    print(f"{len(problems)} problems")
    return 1 if problems else 0


if __name__ == "__main__":
    raise SystemExit(main())
