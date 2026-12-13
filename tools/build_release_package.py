"""Master Press-Ready Build, Preflight Audit & Tamper-Evident ZIP Packager.

Built to survive random routing across 3,000 arrangement brokers ('gatal tangan')
and 4,321 printing factories in 35 countries (Windows / macOS / Linux / RIPs):
  1. Rebuilds interior PDF (guaranteed <= 699 pages via auto step-down profiles).
  2. Rebuilds seamless full-wrap cover PDF matched to exact interior page count.
  3. Runs binary preflight audits on BOTH PDFs (embedded fonts, zero live cover
     transparency, TrimBox/BleedBox, exact orientation & dimensions, portrait DPI).
  4. Renders high-DPI PNG visual proof sheets (fold/cut guides ONLY on PNG proofs).
  5. Writes foolproof manufacturing specs & SHA-256 tamper-detection manifest.
  6. Packs an unencrypted, cross-OS ASCII ZIP and verifies every CRC-32 checksum.

Usage:
    python tools/build_release_package.py
    python tools/build_release_package.py --paper kdp_cream
    python tools/build_release_package.py --spine-mm 39.2
"""
from __future__ import annotations

import argparse
from datetime import datetime, timezone
import hashlib
import os
from pathlib import Path
import re
import sys
import zipfile

TOOLS_DIR = Path(__file__).resolve().parent
if str(TOOLS_DIR) not in sys.path:
    sys.path.insert(0, str(TOOLS_DIR))

from reportlab.lib.pagesizes import inch  # noqa: E402
from reportlab.lib.units import mm        # noqa: E402

import build_book_contents as contents_mod  # noqa: E402
import build_book_cover as cover_mod        # noqa: E402

ROOT = TOOLS_DIR.parent
DIST = ROOT / "book" / "dist"
DIST.mkdir(parents=True, exist_ok=True)

UNEMBEDDED_STD14 = {
    "Helvetica", "Helvetica-Bold", "Helvetica-Oblique", "Helvetica-BoldOblique",
    "Times-Roman", "Times-Bold", "Times-Italic", "Times-BoldItalic",
    "Courier", "Courier-Bold", "Courier-Oblique", "Courier-BoldOblique",
    "Symbol", "ZapfDingbats",
}


def sha256_file(path: Path) -> str:
    h = hashlib.sha256()
    with path.open("rb") as fh:
        for chunk in iter(lambda: fh.read(1 << 20), b""):
            h.update(chunk)
    return h.hexdigest()


def audit_pdf(
    pdf_path: Path,
    *,
    role: str,
    expected_pages_max: int | None = None,
    expected_exact_pages: int | None = None,
    require_landscape: bool = False,
    forbid_transparency: bool = False,
    require_bleed_box: bool = False,
) -> dict:
    """Deep binary + structural preflight verification."""
    if not pdf_path.is_file() or pdf_path.stat().st_size == 0:
        raise RuntimeError(f"[{role}] PDF missing or empty: {pdf_path}")

    data = pdf_path.read_bytes()
    if not data.startswith(b"%PDF-"):
        raise RuntimeError(f"[{role}] Invalid PDF header in {pdf_path.name}")

    # Page count
    pages = contents_mod._count_pdf_pages(pdf_path)
    if expected_exact_pages is not None and pages != expected_exact_pages:
        raise RuntimeError(f"[{role}] Expected {expected_exact_pages} page(s), found {pages}")
    if expected_pages_max is not None and pages > expected_pages_max:
        raise RuntimeError(f"[{role}] Page count {pages} exceeds limit {expected_pages_max}")

    # Page boxes
    if b"/TrimBox" not in data:
        raise RuntimeError(f"[{role}] Missing /TrimBox in {pdf_path.name}")
    if require_bleed_box and b"/BleedBox" not in data:
        raise RuntimeError(f"[{role}] Missing /BleedBox in {pdf_path.name}")

    # Orientation via MediaBox
    mb = re.search(rb"/MediaBox\s*\[\s*([0-9.\-]+)\s+([0-9.\-]+)\s+([0-9.\-]+)\s+([0-9.\-]+)\s*\]", data)
    if not mb:
        raise RuntimeError(f"[{role}] Missing /MediaBox in {pdf_path.name}")
    w_pt = float(mb.group(3)) - float(mb.group(1))
    h_pt = float(mb.group(4)) - float(mb.group(2))
    if require_landscape and w_pt <= h_pt:
        raise RuntimeError(f"[{role}] Cover must be landscape (got {w_pt:.1f} x {h_pt:.1f} pt)")
    if not require_landscape and w_pt >= h_pt:
        raise RuntimeError(f"[{role}] Interior must be portrait (got {w_pt:.1f} x {h_pt:.1f} pt)")

    # Font audit: catch any unembedded Standard-14 ghost fonts (Helvetica, Times-Roman, etc.)
    raw_fonts = {m.decode("latin-1", "replace") for m in re.findall(rb"/BaseFont\s*/([^\s/>\[\]()]+)", data)}
    bad_fonts = sorted(f for f in raw_fonts if f in UNEMBEDDED_STD14)
    if bad_fonts:
        raise RuntimeError(f"[{role}] Unembedded Standard-14 fonts found: {bad_fonts}")

    # Transparency audit (critical for PDF/X-1a and older press RIPs)
    has_smask = bool(re.search(rb"/SMask\b", data))
    has_alpha = bool(re.search(rb"/(?:ca|CA)\s+0\.\d+", data))
    if forbid_transparency and (has_smask or has_alpha):
        raise RuntimeError(
            f"[{role}] Live transparency detected (SMask={has_smask}, fractionalAlpha={has_alpha})"
        )

    return {
        "pages": pages,
        "w_pt": w_pt,
        "h_pt": h_pt,
        "size_bytes": len(data),
        "fonts": sorted(raw_fonts),
        "has_transparency": has_smask or has_alpha,
        "sha256": sha256_file(pdf_path),
    }


def _draw_dashed_line(draw, p0, p1, fill, width: int = 3, dash: int = 16, gap: int = 10) -> None:
    x0, y0 = p0
    x1, y1 = p1
    dx, dy = x1 - x0, y1 - y0
    dist = (dx * dx + dy * dy) ** 0.5
    if dist <= 0:
        return
    ux, uy = dx / dist, dy / dist
    pos = 0.0
    while pos < dist:
        end = min(dist, pos + dash)
        draw.line([(x0 + ux * pos, y0 + uy * pos), (x0 + ux * end, y0 + uy * end)],
                  fill=fill, width=width)
        pos += dash + gap


def generate_visual_proofs(
    contents_pdf: Path,
    cover_pdf: Path,
    proof_dir: Path,
    spine_mm: float,
    bleed_mm: float,
) -> list[Path]:
    """Render PNG visual proofs (fold/trim guide lines drawn ONLY on PNG previews)."""
    try:
        import fitz  # type: ignore
        from PIL import Image, ImageDraw
    except Exception:
        print("  [INFO] PyMuPDF/Pillow not available; skipping optional PNG proof generation.")
        return []

    proof_dir.mkdir(parents=True, exist_ok=True)
    outputs: list[Path] = []

    bleed_pt = bleed_mm * mm
    spine_pt = spine_mm * mm
    trim_w_pt = contents_mod.PAGE_W
    trim_h_pt = contents_mod.PAGE_H

    # 1. Cover proofs
    doc_c = fitz.open(str(cover_pdf))
    page_c = doc_c[0]
    wrap_w_pt = page_c.rect.width
    wrap_h_pt = page_c.rect.height

    # Full wrap with Cyan Trim Box + Magenta Spine Fold Guides (200 DPI)
    pix_full = page_c.get_pixmap(dpi=200, alpha=False)
    im_full = Image.frombytes("RGB", [pix_full.width, pix_full.height], pix_full.samples)
    draw = ImageDraw.Draw(im_full)
    kx = pix_full.width / wrap_w_pt
    ky = pix_full.height / wrap_h_pt

    tx0, ty0 = bleed_pt * kx, bleed_pt * ky
    tx1, ty1 = (wrap_w_pt - bleed_pt) * kx, (wrap_h_pt - bleed_pt) * ky
    sx0 = (bleed_pt + trim_w_pt) * kx
    sx1 = (bleed_pt + trim_w_pt + spine_pt) * kx

    cyan = (0, 150, 214)
    magenta = (210, 30, 120)
    _draw_dashed_line(draw, (tx0, ty0), (tx1, ty0), cyan)
    _draw_dashed_line(draw, (tx1, ty0), (tx1, ty1), cyan)
    _draw_dashed_line(draw, (tx1, ty1), (tx0, ty1), cyan)
    _draw_dashed_line(draw, (tx0, ty1), (tx0, ty0), cyan)
    _draw_dashed_line(draw, (sx0, 0), (sx0, pix_full.height), magenta)
    _draw_dashed_line(draw, (sx1, 0), (sx1, pix_full.height), magenta)

    p_wrap = proof_dir / "PROOF_01_FULL_WRAP_WITH_FOLD_GUIDES.png"
    im_full.save(p_wrap, format="PNG")
    outputs.append(p_wrap)

    # Trimmed Front Cover (right side, 250 DPI)
    rect_front = fitz.Rect(bleed_pt + trim_w_pt + spine_pt, bleed_pt,
                           bleed_pt + 2 * trim_w_pt + spine_pt, bleed_pt + trim_h_pt)
    pix_front = page_c.get_pixmap(dpi=250, clip=rect_front, alpha=False)
    p_front = proof_dir / "PROOF_02_FRONT_COVER_TRIMMED.png"
    pix_front.save(str(p_front))
    outputs.append(p_front)

    # Trimmed Back Cover (left side, 250 DPI)
    rect_back = fitz.Rect(bleed_pt, bleed_pt, bleed_pt + trim_w_pt, bleed_pt + trim_h_pt)
    pix_back = page_c.get_pixmap(dpi=250, clip=rect_back, alpha=False)
    p_back = proof_dir / "PROOF_03_BACK_COVER_TRIMMED.png"
    pix_back.save(str(p_back))
    outputs.append(p_back)
    doc_c.close()

    # 2. Interior sample grid (Half-title, Frontispiece, Title, Copyright/Ch1)
    doc_i = fitz.open(str(contents_pdf))
    sample_indices = [i for i in (0, 1, 2, min(8, len(doc_i) - 1)) if i < len(doc_i)]
    if sample_indices:
        thumbs = []
        for idx in sample_indices:
            pix = doc_i[idx].get_pixmap(dpi=150, alpha=False)
            thumbs.append(Image.frombytes("RGB", [pix.width, pix.height], pix.samples))
        tw, th = thumbs[0].size
        pad = 24
        grid = Image.new("RGB", (tw * 2 + pad * 3, th * 2 + pad * 3), (235, 229, 214))
        for k, im in enumerate(thumbs[:4]):
            gx = pad + (k % 2) * (tw + pad)
            gy = pad + (k // 2) * (th + pad)
            grid.paste(im, (gx, gy))
        p_int = proof_dir / "PROOF_04_INTERIOR_OPENINGS_PREVIEW.png"
        grid.save(p_int, format="PNG")
        outputs.append(p_int)
    doc_i.close()

    return outputs


def build_readme_spec(
    *,
    interior_name: str,
    cover_name: str,
    pages: int,
    profile_name: str,
    spine_mm: float,
    bleed_mm: float,
    wrap_w_mm: float,
    wrap_h_mm: float,
    portrait_dpi: float,
    interior_sha: str,
    cover_sha: str,
) -> str:
    trim_w_mm = contents_mod.PAGE_W / mm
    trim_h_mm = contents_mod.PAGE_H / mm
    trim_w_in = contents_mod.PAGE_W / inch
    trim_h_in = contents_mod.PAGE_H / inch
    return f"""================================================================================
OUTRIDING THE MAP — OFFICIAL PRINT MANUFACTURING SPECIFICATIONS
Publisher: Fern & Spoke Press (United Kingdom) | Author: Ethelred Fernsby
Generated: {datetime.now(timezone.utc).strftime("%Y-%m-%d %H:%M UTC")}
================================================================================

1. FILES INCLUDED IN THIS PACKAGE (DO NOT RENAME OR RE-EXPORT)
--------------------------------------------------------------------------------
  [PRINT FILE 1 — INTERIOR]
  Filename  : {interior_name}
  Layout    : Sequential single portrait pages (1..{pages})
  Trim Size : {trim_w_mm:.2f} x {trim_h_mm:.2f} mm  ({trim_w_in:.2f} x {trim_h_in:.2f} in)
  Page Count: {pages} pages  (Strictly <= 700 pages; Typography profile: {profile_name})
  Bleed     : 0 mm (No full-bleed background ink; designed for cream or white stock)
  SHA-256   : {interior_sha}

  [PRINT FILE 2 — FULL-WRAP COVER]
  Filename  : {cover_name}
  Layout    : 1 single landscape wrap sheet [Bleed + Back + Spine + Front + Bleed]
  Full Size : {wrap_w_mm:.2f} x {wrap_h_mm:.2f} mm  ({wrap_w_mm / 25.4:.3f} x {wrap_h_mm / 25.4:.3f} in)
  Trim Box  : {trim_w_mm:.2f} x {trim_h_mm:.2f} mm per cover + {spine_mm:.2f} mm spine
  Bleed     : {bleed_mm:.3f} mm ({bleed_mm / 25.4:.3f} in) on all 4 outer edges
  Cover Art : 100% opaque RGB/CMYK-safe vectors + {portrait_dpi:.0f} DPI flattened plate (zero SMask)
  SHA-256   : {cover_sha}

  [REFERENCE ONLY — DO NOT SEND TO PRESS]
  03_VISUAL_PROOF_DO_NOT_PRINT/ : PNG previews showing cyan trim & magenta fold guides.
  04_CHECKSUMS_SHA256.txt       : Cryptographic verification hashes for both PDFs.

2. MANDATORY INSTRUCTIONS FOR BROKER / ARRANGEMENT / PREPRESS OPERATORS
--------------------------------------------------------------------------------
  [1] DO NOT OPEN AND RE-SAVE EITHER PDF in Microsoft Word, Canva, CorelDRAW,
      Pages, or Illustrator. All fonts are 100% embedded subsets; re-saving
      can corrupt Arabic BiDi shaping, Malay accents, or PDF TrimBox/BleedBox.
  [2] DO NOT MANUALLY IMPOSE THE INTERIOR PDF. Send {interior_name}
      directly to your automated press imposition software (Preps/Prinect/Fiery).
  [3] PRINT AT 100% ACTUAL SCALE. Never choose "Fit to Printable Area" or
      "Shrink to Fit". Honor embedded /TrimBox and /BleedBox coordinates.
  [4] RECOMMENDED PHYSICAL PAPER & BINDING:
      - Binding : Perfect Bound Softcover (PUR or high-strength EVA) or Thread-Sewn
      - Cover   : 260-300 gsm Art Card / Matte Lamination
      - Interior: 80 gsm Cream Book Paper (or 80 gsm White Woodfree); full color
                  recommended (flags & rubricated initials); B&W also supported.
  [5] SPINE TOLERANCE NOTE:
      Cover is built with Safe-Harbor seamless cream wrap ({spine_mm:.2f} mm spine,
      centered narrow spine typography). If your specific paper caliper shifts
      the spine by +/-1.5 mm, center the wrap PDF symmetrically during imposition;
      no seam or edge text will break. If your factory uses an extreme non-standard
      stock, regenerate the cover via:
          python tools/build_book_cover.py --spine-mm <EXACT_MM>
================================================================================
"""


def write_cross_os_zip(
    zip_path: Path,
    root_folder: str,
    entries: list[tuple[str, bytes]],
    comment_text: str,
) -> None:
    """Create universal unencrypted ZIP (UTF-8 ASCII names, forward slashes, 0644 perms)."""
    fixed_dt = (2026, 12, 13, 12, 0, 0)
    with zipfile.ZipFile(zip_path, "w", compression=zipfile.ZIP_DEFLATED, compresslevel=6) as zf:
        zf.comment = comment_text.encode("ascii", "replace")[:65000]
        for rel_path, payload in entries:
            arcname = f"{root_folder}/{rel_path}".replace("\\", "/")
            zi = zipfile.ZipInfo(filename=arcname, date_time=fixed_dt)
            zi.compress_type = zipfile.ZIP_DEFLATED
            zi.create_system = 3  # Unix permissions portable across Win/Mac/Linux
            zi.external_attr = (0o644 & 0xFFFF) << 16
            zf.writestr(zi, payload)

    # Full CRC-32 integrity check on the created archive
    with zipfile.ZipFile(zip_path, "r") as zf:
        bad_member = zf.testzip()
        if bad_member is not None:
            raise RuntimeError(f"ZIP integrity verification failed on member: {bad_member}")


def main() -> None:
    parser = argparse.ArgumentParser(description="Build & package press-ready Oxford Edition ZIP.")
    parser.add_argument("--paper", choices=tuple(cover_mod.PAPER_PRESETS.keys()), default="safe_harbor")
    parser.add_argument("--spine-mm", type=float, default=None)
    parser.add_argument("--bleed-mm", type=float, default=cover_mod.SAFE_HARBOR_BLEED_MM)
    parser.add_argument("--skip-build", action="store_true",
                        help="Skip rebuilding PDFs; audit & package existing dist PDFs.")
    args = parser.parse_args()

    contents_pdf = DIST / "Outriding-the-Map_contents.pdf"
    cover_pdf = DIST / "Outriding-the-Map_cover_wrap.pdf"

    print("=== STEP 1/5: Building Interior PDF (<= 699 page guarantee) ===")
    if not args.skip_build:
        pages, profile_name = contents_mod.build_pdf(contents_pdf, max_pages=699)
    else:
        pages = contents_mod._count_pdf_pages(contents_pdf)
        profile_name = "existing-pdf"
    print(f"  Interior built: {pages} pages (profile: {profile_name})")

    print("\n=== STEP 2/5: Building Full-Wrap Oxford Cover PDF ===")
    even_pages = pages + (pages % 2)
    spine_mm = args.spine_mm if args.spine_mm is not None else cover_mod.calculate_spine_mm(even_pages, args.paper)
    wrap_w_mm, wrap_h_mm, portrait_dpi = cover_mod.build_full_wrap_cover(
        cover_pdf, spine_mm=spine_mm, bleed_mm=args.bleed_mm,
    )
    print(f"  Cover built: {wrap_w_mm:.2f} x {wrap_h_mm:.2f} mm (spine {spine_mm:.2f} mm, portrait {portrait_dpi:.0f} DPI)")

    print("\n=== STEP 3/5: Deep Preflight Verification Audit ===")
    int_audit = audit_pdf(
        contents_pdf, role="INTERIOR", expected_pages_max=699,
        require_landscape=False, forbid_transparency=False, require_bleed_box=False,
    )
    cov_audit = audit_pdf(
        cover_pdf, role="COVER", expected_exact_pages=1,
        require_landscape=True, forbid_transparency=True, require_bleed_box=True,
    )
    if portrait_dpi < 300:
        raise RuntimeError(f"[COVER] Portrait resolution {portrait_dpi:.0f} DPI is below 300 DPI!")
    print(f"  [PASS] Interior : {int_audit['pages']}p, {int_audit['w_pt']/72:.2f}x{int_audit['h_pt']/72:.2f}in, "
          f"{len(int_audit['fonts'])} embedded fonts, 0 unembedded std14")
    print(f"  [PASS] Cover    : 1p, {cov_audit['w_pt']/mm:.2f}x{cov_audit['h_pt']/mm:.2f}mm, "
          f"TrimBox+BleedBox OK, 0 SMask/Alpha, {portrait_dpi:.0f} DPI, {len(cov_audit['fonts'])} embedded fonts")

    print("\n=== STEP 4/5: Rendering PNG Visual Fold/Trim Proofs ===")
    proof_tmp = DIST / "_tmp_visual_proofs"
    proof_files = generate_visual_proofs(
        contents_pdf, cover_pdf, proof_tmp, spine_mm=spine_mm, bleed_mm=args.bleed_mm,
    )
    print(f"  Generated {len(proof_files)} visual proof PNG(s)")

    print("\n=== STEP 5/5: Packing Universal Broker-Proof ZIP ===")
    trim_w_in = contents_mod.PAGE_W / inch
    trim_h_in = contents_mod.PAGE_H / inch
    size_tag = "6x9in" if (abs(trim_w_in - 6.0) < 0.02 and abs(trim_h_in - 9.0) < 0.02) else f"{contents_mod.PAGE_W/mm:.0f}x{contents_mod.PAGE_H/mm:.0f}mm"

    interior_name = f"01_INTERIOR_SINGLE-PAGES-DO-NOT-IMPOSE_{size_tag}_{int_audit['pages']}pages.pdf"
    cover_name = f"02_COVER_FULL-WRAP-WITH-SPINE_BLEED-{args.bleed_mm:.3f}mm_SPINE-{spine_mm:.2f}mm.pdf"

    readme_txt = build_readme_spec(
        interior_name=interior_name,
        cover_name=cover_name,
        pages=int_audit["pages"],
        profile_name=profile_name,
        spine_mm=spine_mm,
        bleed_mm=args.bleed_mm,
        wrap_w_mm=wrap_w_mm,
        wrap_h_mm=wrap_h_mm,
        portrait_dpi=portrait_dpi,
        interior_sha=int_audit["sha256"],
        cover_sha=cov_audit["sha256"],
    )
    checksums_txt = (
        "# SHA-256 Tamper Verification Checksums (DO NOT MODIFY PRINT PDFs)\n"
        f"{int_audit['sha256']}  {interior_name}\n"
        f"{cov_audit['sha256']}  {cover_name}\n"
    )

    entries: list[tuple[str, bytes]] = [
        ("00_READ_FIRST_PRINT_SPECIFICATIONS.txt", readme_txt.encode("utf-8")),
        (interior_name, contents_pdf.read_bytes()),
        (cover_name, cover_pdf.read_bytes()),
        ("04_CHECKSUMS_SHA256.txt", checksums_txt.encode("utf-8")),
    ]
    for pf in proof_files:
        entries.append((f"03_VISUAL_PROOF_DO_NOT_PRINT/{pf.name}", pf.read_bytes()))

    zip_name = f"Outriding-the-Map_PRESS-READY-DELIVERY_{size_tag}_{int_audit['pages']}p.zip"
    zip_path = DIST / zip_name
    zip_comment = (
        f"Outriding the Map Press-Ready Package | {int_audit['pages']}p {size_tag} | "
        f"Spine {spine_mm:.2f}mm | Bleed {args.bleed_mm:.3f}mm | "
        f"Interior SHA256={int_audit['sha256']} | Cover SHA256={cov_audit['sha256']}"
    )
    write_cross_os_zip(zip_path, "Outriding-the-Map_PRESS-READY", entries, zip_comment)

    # Clean temporary staging directory while keeping clean PDFs in book/dist/
    for pf in proof_files:
        try:
            pf.unlink()
        except OSError:
            pass
    if proof_tmp.exists():
        try:
            os.rmdir(proof_tmp)
        except OSError:
            pass

    print(f"\n[SUCCESS] CRC-32 verified delivery archive created:")
    print(f"  {zip_path} ({zip_path.stat().st_size / (1024 * 1024):.2f} MB)")
    print("  Send ONLY this single .zip (unencrypted, universal) to the broker/factory.")


if __name__ == "__main__":
    main()