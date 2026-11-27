"""Combine figures of the same type (across robustness filters) into one slide each.

Expects the layout produced by run_models.py:
    <figures>/<filter>/<name>.png
    <figures>/<filter>/models/<name>.png

Usage:
    pip install typst
    python make_slides.py path/to/figures -o slides.pdf --cols 3
"""

import argparse
import math
from collections import defaultdict
from pathlib import Path

import typst

# Usable area of a 16:9 presentation page (25.4cm x 14.29cm) minus margins/title
CONTENT_HEIGHT_CM = 10.8
CAPTION_HEIGHT_CM = 0.8


def collect(figure_dir: Path) -> dict[str, list[tuple[str, Path]]]:
    """Group figures by type: relative path inside each filter folder -> [(filter, path)]."""
    groups: dict[str, list[tuple[str, Path]]] = defaultdict(list)
    for filter_dir in sorted(p for p in figure_dir.iterdir() if p.is_dir()):
        for img in sorted(filter_dir.rglob("*.png")):
            groups[img.relative_to(filter_dir).as_posix()].append(
                (filter_dir.name, img)
            )
    return dict(sorted(groups.items()))


def esc(text: str) -> str:
    """Escape text for Typst content blocks."""
    for ch in "\\#$*_`@<>~[]":
        text = text.replace(ch, f"\\{ch}")
    return text


def build_typst(
    groups: dict[str, list[tuple[str, Path]]], figure_dir: Path, cols: int
) -> str:
    out = [
        '#set page(paper: "presentation-16-9", margin: (x: 1cm, y: 0.8cm))',
        '#set text(size: 12pt, font: "Libertinus Serif")',
        "",
    ]
    for i, (name, items) in enumerate(groups.items()):
        if i:
            out.append("#pagebreak()")
        n_cols = min(cols, len(items))
        n_rows = math.ceil(len(items) / n_cols)
        img_h = CONTENT_HEIGHT_CM / n_rows - CAPTION_HEIGHT_CM

        title = Path(name).with_suffix("").as_posix().replace("/", " / ")
        out.append(f'#align(center, text(size: 18pt, weight: "bold")[{esc(title)}])')
        out.append(
            f"#grid(columns: (1fr,) * {n_cols}, row-gutter: 6pt, column-gutter: 6pt,"
        )
        for filter_name, path in items:
            rel = (
                "/" + path.relative_to(figure_dir).as_posix()
            )  # relative to Typst root
            out.append(
                f"  align(center, stack(dir: ttb, spacing: 3pt, "
                f'image("{rel}", width: 100%, height: {img_h:.2f}cm, fit: "contain"), '
                f"text(size: 9pt)[{esc(filter_name)}])),"
            )
        out.append(")")
        out.append("")
    return "\n".join(out)


def main() -> None:
    ap = argparse.ArgumentParser(
        description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter
    )
    ap.add_argument(
        "figures", type=Path, help="figures directory (contains one folder per filter)"
    )
    ap.add_argument("-o", "--output", type=Path, default=Path("slides.pdf"))
    ap.add_argument(
        "--cols", type=int, default=3, help="max images per row (default 3)"
    )
    ap.add_argument(
        "--keep-typ", action="store_true", help="keep the generated .typ file"
    )
    args = ap.parse_args()

    figure_dir = args.figures.resolve()
    groups = collect(figure_dir)
    if not groups:
        raise SystemExit(f"No PNG figures found under {figure_dir}")

    typ_path = figure_dir / "_slides.typ"
    typ_path.write_text(build_typst(groups, figure_dir, args.cols), encoding="utf-8")
    try:
        typst.compile(typ_path, output=args.output.resolve(), root=figure_dir)
    finally:
        if not args.keep_typ:
            typ_path.unlink(missing_ok=True)
    print(f"Wrote {args.output} ({len(groups)} slides)")


if __name__ == "__main__":
    main()
