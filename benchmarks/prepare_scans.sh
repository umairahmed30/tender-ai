#!/usr/bin/env bash
# Render real pages as low-quality JPEGs so the benchmark exercises OCR.
set -eu
mkdir -p data/benchmarks/scans
render_test_page() {
    pdftoppm -f "$2" -l "$2" -singlefile -scale-to 1550 -jpeg -jpegopt quality=35 \
        "$1" "data/benchmarks/scans/$3-$2"
}
render_test_page data/docs/860824-2026/disciplinare-di-gara.pdf 12 860824
render_test_page data/docs/865730-2026/buyer-ba44c0297b502dbb.pdf 25 865730
render_test_page data/docs/861358-2026/1668_Allegato_3.pdf 10 861358
