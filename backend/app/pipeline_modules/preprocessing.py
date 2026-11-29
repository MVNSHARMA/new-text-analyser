import re
from collections import Counter
from typing import List


def _remove_boilerplate_lines(lines: List[str], min_repetitions: int = 3) -> List[str]:
    """
    Remove lines that repeat too often across the document – typical of headers/footers.
    """
    counter = Counter(line.strip() for line in lines if line.strip())
    boilerplate = {line for line, cnt in counter.items() if cnt >= min_repetitions}
    if not boilerplate:
        return lines
    cleaned = [ln for ln in lines if ln.strip() not in boilerplate]
    return cleaned


def clean_extracted_text(text: str) -> str:
    """
    Basic cleaning:
    - remove obvious page numbers (e.g., 'Page 1 of 12', '12')
    - collapse multiple blank lines
    - drop repeated boilerplate lines (headers/footers)
    """
    if not text:
        return ""

    lines = text.splitlines()
    cleaned_lines: List[str] = []

    page_number_pattern = re.compile(
        r"^\s*(page\s+\d+(\s+of\s+\d+)?.*|\d{1,3})\s*$",
        re.IGNORECASE,
    )

    for line in lines:
        # Skip pure page numbers and trivial markers
        if page_number_pattern.match(line.strip()):
            continue
        cleaned_lines.append(line)

    cleaned_lines = _remove_boilerplate_lines(cleaned_lines)

    cleaned_text = "\n".join(cleaned_lines)
    # Normalize multiple blank lines
    cleaned_text = re.sub(r"\n\s*\n\s*\n+", "\n\n", cleaned_text)

    return cleaned_text.strip()




def clean_pages(pages: List[str], min_pages_for_boilerplate: int = 3) -> List[str]:
    """Page-aware cleaning: removes page-number lines, and removes a line as a running header/footer only if the same
    line appears on at least `min_pages_for_boilerplate` DIFFERENT pages (so a legitimately repeated line inside one
    page is kept). Page boundaries are preserved so chunks can cite page numbers."""
    page_number_pattern = re.compile(r"^\s*(page\s+\d+(\s+of\s+\d+)?.*|\d{1,3})\s*$", re.IGNORECASE)
    per_page = [[ln for ln in (pg or "").splitlines() if not page_number_pattern.match(ln.strip())] for pg in pages]
    page_hits: Counter = Counter()
    for lines in per_page:
        for ln in {l.strip() for l in lines if l.strip()}:
            page_hits[ln] += 1
    boiler = {ln for ln, n in page_hits.items() if n >= min_pages_for_boilerplate and len(pages) >= min_pages_for_boilerplate}
    out = []
    for lines in per_page:
        kept = [l for l in lines if l.strip() not in boiler]
        out.append(re.sub(r"\n\s*\n\s*\n+", "\n\n", "\n".join(kept)).strip())
    return out
