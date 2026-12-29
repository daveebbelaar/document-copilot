# /// script
# requires-python = ">=3.12"
# ///
from __future__ import annotations

import json
import os
import shutil
import subprocess
from collections.abc import Sequence
from pathlib import Path


INPUT_DIR = Path(__file__).resolve().parent / "downloads"
OUTPUT_DIR = INPUT_DIR / "pdfs"
MANIFEST_PATH = INPUT_DIR / "manifest.json"


def _find_browser() -> Path:
    for name in (
        "msedge",
        "msedge.exe",
        "chrome",
        "chrome.exe",
        "chromium",
        "chromium-browser",
        "google-chrome",
    ):
        executable = shutil.which(name)
        if executable:
            return Path(executable)

    if os.name == "nt":
        roots = [
            Path(os.environ.get("PROGRAMFILES(X86)", r"C:\Program Files (x86)")),
            Path(os.environ.get("PROGRAMFILES", r"C:\Program Files")),
            Path.home() / "AppData" / "Local",
        ]
        relative_paths = (
            Path("Microsoft/Edge/Application/msedge.exe"),
            Path("Google/Chrome/Application/chrome.exe"),
        )
        for root in roots:
            for relative_path in relative_paths:
                candidate = root / relative_path
                if candidate.is_file():
                    return candidate

    raise FileNotFoundError(
        "A Chromium-based browser (Microsoft Edge or Google Chrome) is required "
        "to print the downloaded filings to PDF."
    )


def _latest_filings_by_ticker(
    filings: list[dict],
    tickers: Sequence[str] | None,
) -> list[dict]:
    selected_tickers = (
        list(tickers)
        if tickers is not None
        else sorted({filing["ticker"] for filing in filings})
    )
    latest_filings = []

    for ticker in selected_tickers:
        ticker_filings = [filing for filing in filings if filing["ticker"] == ticker]
        if not ticker_filings:
            raise ValueError(f"No downloaded filings found for {ticker}.")
        latest_filings.append(
            max(
                ticker_filings,
                key=lambda filing: (
                    filing.get("report_date") or filing["filing_date"],
                    filing["filing_date"],
                ),
            )
        )

    return latest_filings


def convert_latest_per_ticker(tickers: Sequence[str] | None = None) -> list[Path]:
    if not MANIFEST_PATH.is_file():
        raise FileNotFoundError(
            f"Missing {MANIFEST_PATH}. Run `uv run data/download.py` first."
        )

    manifest = json.loads(MANIFEST_PATH.read_text(encoding="utf-8"))
    filings = manifest.get("filings")
    if not isinstance(filings, list) or not filings:
        raise ValueError(f"No filings listed in {MANIFEST_PATH}.")

    browser = _find_browser()
    OUTPUT_DIR.mkdir(parents=True, exist_ok=True)
    input_root = INPUT_DIR.resolve()
    output_paths = []

    for filing in _latest_filings_by_ticker(filings, tickers):
        relative_path = Path(filing["local_path"])
        html_path = (INPUT_DIR / relative_path).resolve()
        if not html_path.is_relative_to(input_root):
            raise ValueError(
                f"Filing path is outside the downloads directory: {relative_path}"
            )
        if html_path.suffix.lower() not in {".htm", ".html"}:
            raise ValueError(f"Expected an HTM/HTML filing, got {relative_path}.")
        if not html_path.is_file():
            raise FileNotFoundError(f"Missing downloaded filing: {html_path}")

        pdf_path = OUTPUT_DIR / f"{html_path.stem}.pdf"
        pdf_path.unlink(missing_ok=True)
        result = subprocess.run(
            [
                str(browser),
                "--headless",
                "--disable-gpu",
                "--no-pdf-header-footer",
                f"--print-to-pdf={pdf_path}",
                html_path.as_uri(),
            ],
            timeout=180,
            capture_output=True,
            text=True,
        )
        if result.returncode:
            details = result.stderr.strip() or result.stdout.strip()
            raise RuntimeError(
                f"Browser failed to print {html_path} "
                f"(exit code {result.returncode}): {details[-2000:]}"
            )

        if not pdf_path.is_file() or pdf_path.stat().st_size == 0:
            raise RuntimeError(f"Browser did not produce a PDF for {html_path}.")
        with pdf_path.open("rb") as pdf_file:
            if pdf_file.read(5) != b"%PDF-":
                raise RuntimeError(f"Browser produced an invalid PDF for {html_path}.")

        print(f"Created {pdf_path.relative_to(INPUT_DIR)}")
        output_paths.append(pdf_path)

    return output_paths


if __name__ == "__main__":
    pdfs = convert_latest_per_ticker()
    print(f"Created {len(pdfs)} PDF(s) in {OUTPUT_DIR}")
