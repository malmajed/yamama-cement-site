# Yamama Cement (Tadawul 3020) investor site

A bilingual (Arabic / English) site about Yamama Cement: overview, news, financials, technical analysis, the Saudi cement sector, projects, history, and a forensic audit with verification notes.

Independent summary of public information. Not affiliated with Yamama Cement. Not investment advice.

## Files

- `index.html`: the page (no build step).
- `data.json`: company facts, financials, news, projects, sector data and the audit.
- `prices.csv`: daily prices (`date,open,high,low,close,adj_close,volume`). Technical indicators are calculated in the browser from this file.

## Updating

1. Append new rows to `prices.csv` (oldest first; one row per trading day).
2. Edit `data.json`: update `meta.updated`, `meta.priceThrough`, and add news, quarters or other changes.
3. Commit and push to `main`. GitHub Pages republishes automatically.

To preview locally: `python3 -m http.server` in this folder, then open http://localhost:8000.

## Old plant land monitoring

`tools/land_monitor.py` checks the public Sentinel-2 archive for new clear images of the old Riyadh plant site,
saves them under `land/`, and logs a change index in `land.json`. Run it daily:

    pip install rasterio pillow numpy
    python3 tools/land_monitor.py

Imagery: contains modified Copernicus Sentinel data (ESA), via the AWS Open Data Sentinel-2 COG archive.
