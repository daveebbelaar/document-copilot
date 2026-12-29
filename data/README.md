# Data

Local data artifacts for development live here.

- `downloads/` holds raw source files fetched from SEC EDGAR, grouped by year.
- Downloaded payloads are gitignored because the corpus can get large.
- Fetch a sample corpus with `uv run data/download.py`. The command also prints
  the newest downloaded filing for each ticker to PDF under `downloads/pdfs/`.
- PDF conversion uses Microsoft Edge or Google Chrome in headless mode. To
  regenerate PDFs from an existing download manifest, run
  `uv run data/convert_to_pdf.py`.
