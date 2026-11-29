"""OCR quality: CER/WER of the app's OCR on scanned pages vs. manually typed reference transcriptions.
Layout:  scans/<id>.pdf   refs/<id>.txt   (transcribe ~1-2 representative pages per scan; --pages N uses first N pages)
python -m lexeval.ocr_eval --scans eval_data/scans --refs eval_data/refs --pages 1
"""
import argparse, statistics
from pathlib import Path
from . import metrics as M

def main() -> None:
    ap = argparse.ArgumentParser(); ap.add_argument("--scans", required=True); ap.add_argument("--refs", required=True)
    ap.add_argument("--pages", type=int, default=1); a = ap.parse_args()
    from pdf2image import convert_from_bytes; import pytesseract
    cers, wers = [], []
    for ref in sorted(Path(a.refs).glob("*.txt")):
        pdf = Path(a.scans) / f"{ref.stem}.pdf"
        if not pdf.exists(): continue
        imgs = convert_from_bytes(pdf.read_bytes(), first_page=1, last_page=a.pages)
        hyp = "\n".join(pytesseract.image_to_string(i) for i in imgs); r = ref.read_text(encoding="utf-8")
        cers.append(M.cer(hyp, r)); wers.append(M.wer(hyp, r)); print(ref.stem, f"CER={cers[-1]:.3f} WER={wers[-1]:.3f}")
    if cers:
        print(f"n={len(cers)}  CER mean={statistics.mean(cers):.3f} [95% CI {M.boot_ci(cers)}]  WER mean={statistics.mean(wers):.3f}")
if __name__ == "__main__":
    main()
