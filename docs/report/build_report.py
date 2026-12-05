"""Build docs/REPORT.pdf from docs/REPORT.md.

Renders the Markdown with Python-Markdown, embeds the print stylesheet, and
prints the result to PDF through headless Chrome over the DevTools protocol.
The script is intentionally self-contained so the report can be rebuilt after
any wording or evidence change.
"""

from __future__ import annotations

import base64
import json
import random
import shutil
import subprocess
import sys
import tempfile
import time
import urllib.request
from pathlib import Path

import markdown

ROOT = Path(__file__).resolve().parents[2]
DOCS = ROOT / "docs"
OUT_DIR = DOCS / "report"
HTML_PATH = OUT_DIR / "report.html"
PDF_PATH = DOCS / "REPORT.pdf"
CHROME = Path(r"C:\Program Files\Google\Chrome\Application\chrome.exe")


def build_html() -> str:
    source = (DOCS / "REPORT.md").read_text(encoding="utf-8")
    body = markdown.markdown(
        source,
        extensions=[
            "extra",
            "codehilite",
            "sane_lists",
            "attr_list",
            "md_in_html",
        ],
        extension_configs={
            "codehilite": {"guess_lang": False, "css_class": "highlight"}
        },
    )
    body = body.replace('src="screenshots/', 'src="../screenshots/')
    body = body.replace('src="diagrams/', 'src="../diagrams/')
    css = (OUT_DIR / "report.css").read_text(encoding="utf-8")
    html = f"""<!DOCTYPE html>
<html lang="en">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<title>OracleDock Studio — Technical Report</title>
<style>{css}</style>
</head>
<body>
{body}
</body>
</html>
"""
    OUT_DIR.mkdir(parents=True, exist_ok=True)
    HTML_PATH.write_text(html, encoding="utf-8")
    return str(HTML_PATH)


def run_cdp(html_path: str) -> None:
    port = random.randint(9300, 9900)
    profile = Path(tempfile.mkdtemp(prefix="oracledock-report-"))
    chrome = subprocess.Popen(
        [
            str(CHROME),
            "--headless=new",
            "--disable-gpu",
            "--no-first-run",
            "--no-default-browser-check",
            f"--remote-debugging-port={port}",
            f"--user-data-dir={profile}",
            f"file:///{html_path.replace(chr(92), '/')}",
        ],
        stdout=subprocess.DEVNULL,
        stderr=subprocess.DEVNULL,
    )
    try:
        ws_url = None
        deadline = time.time() + 30
        while time.time() < deadline:
            try:
                pages = json.load(
                    urllib.request.urlopen(f"http://127.0.0.1:{port}/json", timeout=1)
                )
                target = next(
                    (p for p in pages if p.get("type") == "page"), None
                )
                if target:
                    ws_url = target["webSocketDebuggerUrl"]
                    break
            except Exception:
                pass
            time.sleep(0.3)
        if not ws_url:
            raise RuntimeError("Chrome did not expose a page target")

        script = OUT_DIR / "print.mjs"
        result = subprocess.run(
            ["node", str(script), ws_url, str(PDF_PATH)],
            capture_output=True,
            text=True,
            timeout=180,
        )
        if result.returncode != 0:
            raise RuntimeError(result.stderr or result.stdout)
        print(result.stdout.strip())
    finally:
        chrome.terminate()
        try:
            chrome.wait(timeout=10)
        except subprocess.TimeoutExpired:
            chrome.kill()
        shutil.rmtree(profile, ignore_errors=True)


if __name__ == "__main__":
    path = build_html()
    run_cdp(path)
    print(f"report: {PDF_PATH} ({PDF_PATH.stat().st_size / 1024:.0f} KB)")
