#!/usr/bin/env python3
"""Responsive checks for every page at phone widths.

    python tools/mobile-check.py

Serves the site to headless Chrome, opens every root and games/*.html page in a
320, 390 and 768 CSS-pixel viewport, opens every <details> disclosure, and
reports:

  * horizontal page overflow;
  * elements that extend past the viewport without a scrollable or clipping
    container around them (the page's own `overflow-x: hidden` is ignored, so
    content it hides is still reported);
  * visible controls that overlap each other;
  * visible controls smaller than 24x24 CSS pixels.

Inline links in running text are exempt (WCAG 2.5.8), and a radio or checkbox
inside a <label> is skipped because the label is the target. Exit code 1 means
something to fix, so the command can be used as a check in a workflow.

Requires Google Chrome. No third-party Python packages.
"""

from __future__ import annotations

import argparse
import functools
import glob
import html
import json
import os
import re
import shutil
import subprocess
import sys
import tempfile
import threading
from http.server import SimpleHTTPRequestHandler, ThreadingHTTPServer
from urllib.parse import urlparse

HARNESS = "/__mobile-check.html"
CONTROL_SELECTOR = 'a, button, summary, input, select, textarea, [role="button"]'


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


def collect_pages(root: str, only: str | None) -> list[str]:
    found = sorted(glob.glob(os.path.join(root, "*.html")))
    found += sorted(glob.glob(os.path.join(root, "games", "*.html")))
    names = [
        os.path.relpath(path, root).replace(os.sep, "/")
        for path in found
        if not os.path.basename(path).startswith("_")
    ]
    if not only:
        return names
    wanted = []
    for name in (part.strip() for part in only.split(",")):
        if not name:
            continue
        name = name.lstrip("/")
        if not name.endswith(".html"):
            name += ".html"
        wanted.append(name)
    return wanted


def build_harness(pages: list[str], widths: list[int]) -> str:
    return """<!doctype html>
<meta charset="utf-8">
<title>mobile check</title>
<body style="margin:0;background:#111;color:#eee">
<pre id="result">RUNNING</pre>
<iframe id="frame" title="audit" style="position:fixed;left:0;top:0;border:0;opacity:0;pointer-events:none;width:320px;height:900px"></iframe>
<script>
const PAGES = %s;
const WIDTHS = %s;
const frame = document.getElementById('frame');
const result = document.getElementById('result');
const sleep = ms => new Promise(resolve => setTimeout(resolve, ms));

function label(el) {
  let name = el.tagName.toLowerCase();
  if (el.id) name += '#' + el.id;
  const classes = (el.getAttribute('class') || '').trim().split(/\\s+/).filter(Boolean).slice(0, 2);
  if (classes.length) name += '.' + classes.join('.');
  return name;
}

function text(el) {
  return (el.textContent || el.value || '').trim().replace(/\\s+/g, ' ').slice(0, 42);
}

function audit(win) {
  const doc = win.document;
  const width = doc.documentElement.clientWidth;
  const out = {
    viewport: win.innerWidth,
    content: width,
    scroll: doc.documentElement.scrollWidth,
    pageOverflow: doc.documentElement.scrollWidth > width + 1,
    height: doc.documentElement.scrollHeight,
    overflow: [],
    targets: [],
    overlap: [],
    clipped: []
  };

  const isHidden = el => {
    const cs = win.getComputedStyle(el);
    if (cs.display === 'none' || cs.visibility === 'hidden') return true;
    const r = el.getBoundingClientRect();
    return r.width <= 1 || r.height <= 1;
  };
  const inClosedDetails = el => {
    const closed = el.closest('details:not([open])');
    return Boolean(closed) && el.tagName !== 'SUMMARY';
  };
  const visible = el => !isHidden(el) && !inClosedDetails(el);

  /* body/html are deliberately ignored: body has overflow-x: hidden, and an
     element it cuts off is still a problem worth reporting. */
  const clippedByContainer = el => {
    let parent = el.parentElement;
    while (parent && parent !== doc.body && parent !== doc.documentElement) {
      const cs = win.getComputedStyle(parent);
      if (cs.overflowX !== 'visible' || cs.overflowY !== 'visible') return true;
      parent = parent.parentElement;
    }
    return false;
  };

  doc.querySelectorAll('body *').forEach(el => {
    if (!visible(el)) return;
    const r = el.getBoundingClientRect();
    if (r.right > width + 1 || r.left < -1) {
      if (!clippedByContainer(el)) {
        out.overflow.push({ el: label(el), left: Math.round(r.left), right: Math.round(r.right) });
      }
    }
  });
  out.overflow = out.overflow.slice(0, 20);

  const isInlineLink = el => el.tagName === 'A' && win.getComputedStyle(el).display === 'inline';
  const controls = [];
  doc.querySelectorAll('%s').forEach(el => {
    if (!visible(el) || isInlineLink(el)) return;
    if (el.tagName === 'INPUT' && (el.type === 'radio' || el.type === 'checkbox') && el.closest('label')) return;
    controls.push(el);
    const r = el.getBoundingClientRect();
    if (r.width < 24 || r.height < 24) {
      out.targets.push({
        el: label(el),
        text: text(el),
        w: Math.round(r.width * 10) / 10,
        h: Math.round(r.height * 10) / 10
      });
    }
  });
  out.targets = out.targets.slice(0, 30);

  for (let i = 0; i < controls.length; i += 1) {
    for (let j = i + 1; j < controls.length; j += 1) {
      const a = controls[i];
      const b = controls[j];
      if (a.contains(b) || b.contains(a)) continue;
      const ra = a.getBoundingClientRect();
      const rb = b.getBoundingClientRect();
      const ox = Math.min(ra.right, rb.right) - Math.max(ra.left, rb.left);
      const oy = Math.min(ra.bottom, rb.bottom) - Math.max(ra.top, rb.top);
      if (ox > 2 && oy > 2) {
        out.overlap.push({
          a: label(a) + ' "' + text(a) + '"',
          b: label(b) + ' "' + text(b) + '"',
          ox: Math.round(ox),
          oy: Math.round(oy)
        });
      }
    }
  }
  out.overlap = out.overlap.slice(0, 15);

  doc.querySelectorAll('main *').forEach(el => {
    if (!visible(el)) return;
    if (el.closest('.sr-only, .ticker, .hero, .band-scroll, .game-shot')) return;
    const cs = win.getComputedStyle(el);
    if (cs.overflowX !== 'hidden' || el.clientWidth < 2) return;
    if (el.scrollWidth > el.clientWidth + 2 && (el.textContent || '').trim()) {
      out.clipped.push({ el: label(el), shown: el.clientWidth, content: el.scrollWidth });
    }
  });
  out.clipped = out.clipped.slice(0, 15);

  return out;
}

(async () => {
  const out = {};
  try {
    for (const page of PAGES) {
      out[page] = {};
      await new Promise(resolve => {
        let done = false;
        const finish = () => {
          if (done) return;
          done = true;
          clearTimeout(timer);
          setTimeout(resolve, 180);
        };
        const timer = setTimeout(finish, 8000);
        frame.onload = finish;
        frame.onerror = finish;
        frame.src = '/' + page + '?audit=' + Date.now();
      });
      const doc = frame.contentDocument;
      const win = frame.contentWindow;
      if (!doc.URL.includes('?audit=')) throw new Error('did not load ' + page);
      if (doc.fonts && doc.fonts.ready) {
        try { await doc.fonts.ready; } catch (error) { /* fall through */ }
      }
      const style = doc.createElement('style');
      style.textContent = '*,*::before,*::after{animation:none!important;transition:none!important}.reveal{opacity:1!important;transform:none!important}';
      doc.head.appendChild(style);
      doc.querySelectorAll('details').forEach(item => { item.open = true; });
      doc.querySelectorAll('.reveal').forEach(el => el.classList.add('is-in'));
      for (const width of WIDTHS) {
        frame.style.width = width + 'px';
        await sleep(160);
        out[page][width] = audit(win);
      }
    }
  } catch (error) {
    out.__error = String((error && error.stack) || error);
  }
  result.textContent = JSON.stringify(out);
  document.title = 'DONE';
})();
</script>
""" % (json.dumps(pages), json.dumps(widths), CONTROL_SELECTOR)


class Handler(SimpleHTTPRequestHandler):
    harness = ""

    def __init__(self, *args, harness: str = "", **kwargs):
        self.harness = harness
        super().__init__(*args, **kwargs)

    def do_GET(self):  # noqa: N802 - stdlib naming
        if urlparse(self.path).path == HARNESS:
            body = self.harness.encode("utf-8")
            self.send_response(200)
            self.send_header("Content-Type", "text/html; charset=utf-8")
            self.send_header("Cache-Control", "no-store")
            self.send_header("Content-Length", str(len(body)))
            self.end_headers()
            self.wfile.write(body)
            return
        super().do_GET()

    def log_message(self, *args):  # keep the command output to the report
        pass


class SiteServer(ThreadingHTTPServer):
    daemon_threads = True

    def __init__(self, root: str, harness: str):
        handler = functools.partial(Handler, directory=root, harness=harness)
        super().__init__(("127.0.0.1", 0), handler)
        self.port = self.server_address[1]


def parse_result(dom: str) -> dict:
    match = re.search(r'<pre id="result">(.*?)</pre>', dom, re.S)
    if not match:
        raise ValueError("the browser returned no result block")
    payload = html.unescape(match.group(1)).strip()
    if payload == "RUNNING":
        raise ValueError("the browser did not finish the audit")
    return json.loads(payload)


def main() -> int:
    parser = argparse.ArgumentParser(description="Check every page at phone widths.")
    parser.add_argument("--chrome", help="path to the Chrome binary")
    parser.add_argument("--root", default=os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
    parser.add_argument("--pages", help="comma separated page names (default: every root and games/*.html)")
    parser.add_argument("--widths", default="320,390,768", help="comma separated CSS widths")
    parser.add_argument("--budget", type=int, default=30000, help="virtual time budget in ms")
    parser.add_argument("--timeout", type=int, default=120, help="real timeout in seconds")
    args = parser.parse_args()

    try:
        widths = [int(part) for part in args.widths.split(",") if part.strip()]
    except ValueError:
        sys.exit("--widths must be comma separated numbers")
    if not widths or any(width < 240 or width > 2160 for width in widths):
        sys.exit("--widths must be between 240 and 2160")

    root = os.path.abspath(args.root)
    pages = collect_pages(root, args.pages)
    if not pages:
        sys.exit("no pages found")
    missing = [page for page in pages if not os.path.isfile(os.path.join(root, page))]
    if missing:
        sys.exit("missing page(s): " + ", ".join(missing))

    chrome = find_chrome(args.chrome)
    work = tempfile.mkdtemp(prefix="mobile-check-")
    profile = os.path.join(work, "chrome")
    server = SiteServer(root, build_harness(pages, widths))
    threading.Thread(target=server.serve_forever, daemon=True).start()
    url = f"http://127.0.0.1:{server.port}{HARNESS}"
    command = [
        chrome,
        "--headless=new",
        "--disable-gpu",
        "--disable-extensions",
        "--no-first-run",
        "--no-default-browser-check",
        f"--user-data-dir={profile}",
        "--window-size=1100,1000",
        f"--virtual-time-budget={args.budget}",
        "--dump-dom",
        url,
    ]
    try:
        run = subprocess.run(command, capture_output=True, text=True, timeout=args.timeout)
    except subprocess.TimeoutExpired:
        server.shutdown()
        shutil.rmtree(work, ignore_errors=True)
        sys.exit(f"Chrome did not finish within {args.timeout}s; try a larger --budget")
    finally:
        server.shutdown()

    try:
        if run.returncode != 0:
            detail = (run.stderr or "").strip().splitlines()
            raise ValueError(detail[-1] if detail else f"Chrome exited {run.returncode}")
        results = parse_result(run.stdout)
    except (ValueError, json.JSONDecodeError) as error:
        shutil.rmtree(work, ignore_errors=True)
        sys.exit(f"mobile check failed: {error}")
    shutil.rmtree(work, ignore_errors=True)

    if "__error" in results:
        sys.exit("browser audit failed: " + results["__error"])

    failed = 0
    details = []
    header = f"{'page':<28}" + "".join(f"{width:>8}" for width in widths)
    print(header)
    print("-" * len(header))
    for page in pages:
        row = f"{page:<28}"
        for width in widths:
            result = results.get(page, {}).get(str(width))
            if not result:
                row += f"{'MISSING':>8}"
                failed += 1
                details.append(f"{page} @ {width}px: no result")
                continue
            problems = []
            if result.get("pageOverflow"):
                problems.append(f"page scrolls horizontally ({result['scroll']} > {result['content']})")
            for item in result.get("overflow", []):
                problems.append(f"past the edge: {item['el']} ({item['left']}..{item['right']})")
            for item in result.get("targets", []):
                problems.append(f"small target: {item['el']} \"{item['text']}\" {item['w']}x{item['h']}")
            for item in result.get("overlap", []):
                problems.append(f"overlap: {item['a']} x {item['b']} ({item['ox']}x{item['oy']})")
            for item in result.get("clipped", []):
                problems.append(f"clipped: {item['el']} ({item['shown']} of {item['content']})")
            if problems:
                failed += 1
                row += f"{'FAIL':>8}"
                details.extend(f"{page} @ {width}px: {problem}" for problem in problems)
            else:
                row += f"{'ok':>8}"
        print(row)

    checks = len(pages) * len(widths)
    print(f"\n{len(pages)} pages x {len(widths)} widths | {checks} checks | {failed} failed")
    if details:
        print("\n" + "\n".join(details))
        return 1
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
