#!/usr/bin/env bash
# Spider is distributed from the official page: https://yale-lily.github.io/spider
# (the zip is hosted on Google Drive and the link changes, so it is not hard-coded here).
#
#   1. Open the page, follow the "Spider Dataset" download link, and copy the Google Drive URL
#   2. SPIDER_URL="<that url>" bash scripts/download_spider.sh
#      (or download manually and unzip so that data/spider/tables.json exists)
set -euo pipefail
DEST="data/spider"
if [ -f "$DEST/tables.json" ]; then echo "Spider already at $DEST"; exit 0; fi
if [ -z "${SPIDER_URL:-}" ]; then
  echo "Set SPIDER_URL to the Google Drive link from https://yale-lily.github.io/spider" >&2
  echo "or unzip the dataset manually into $DEST (needs tables.json, dev.json, train_spider.json, database/)." >&2
  exit 1
fi
pip install -q gdown
mkdir -p data && gdown --fuzzy "$SPIDER_URL" -O data/spider.zip
unzip -q data/spider.zip -d data/ && rm data/spider.zip
# The archive unpacks to data/spider/ ; verify the expected files.
for f in tables.json dev.json train_spider.json database; do
  [ -e "$DEST/$f" ] || { echo "missing $DEST/$f after unzip" >&2; exit 1; }
done
echo "Spider ready in $DEST"
