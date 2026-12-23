#!/usr/bin/env bash
# Rebuild the ten pages in a clean folder. Publish separately after review.
set -euo pipefail
: "${ZW:?Set ZW to a new, empty workspace directory}"
PM="${PM:-$HOME/.codex/skills/ppt-master/scripts}"
base=$(cd "$(dirname "$0")" && pwd)
deck="$base/../知界-决赛十页版.pptx"
pages="$base/课件源码"
if [[ -e "$ZW" ]]; then
    echo "为避免覆盖，请为 ZW 指定尚不存在的目录。" >&2
    exit 2
fi
export ZW
python3 -B "$PM/pptx_to_svg.py" "$deck" -o "$ZW" --inheritance-mode both --roundtrip
mkdir -p "$ZW/exports"
python3 -B "$pages/slides.py"
python3 -B "$PM/stamp_native_fallbacks.py" "$ZW/authoring-svg-flat/slide_10.svg" --write
python3 -B "$PM/svg_authoring_view.py" "$ZW/authoring-svg-flat" --refresh-summary
python3 -B "$PM/svg_quality_checker.py" "$ZW" --roundtrip --json
python3 -B "$pages/notes.py"
python3 -B "$PM/animation_config.py" validate "$ZW"
python3 -B "$PM/svg_to_pptx.py" "$ZW" --roundtrip --native-charts-and-tables --primary-language zh-CN --animation-config "$ZW/animations.json" -o "$ZW/exports/final.pptx"
python3 -B "$PM/pptx_delivery_check.py" "$ZW/exports/final.pptx" > "$ZW/validation/final.delivery.json"
python3 -B "$PM/source_to_md/ppt_to_md.py" "$ZW/exports/final.pptx" -o "$ZW/validation/readback.md"
