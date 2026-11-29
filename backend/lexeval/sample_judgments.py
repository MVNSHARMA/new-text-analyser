#!/usr/bin/env python3
"""
sample_judgments.py - draw a reproducible random sample of judgment PDFs from a public S3 bucket
(e.g. the AWS Open Data copies of Indian Supreme Court / High Court judgments) and download them.

Why this design (for your paper's methods section):
  * It lists the PDF keys under each prefix you give it (no need to download whole tar files),
  * stratifies by file size (small / medium / large terciles, a rough proxy for judgment length),
  * samples with a FIXED SEED so anyone can regenerate the same set,
  * saves files as doc_001.pdf, doc_002.pdf ... and writes manifest.csv (source key, size, date, seed)
    so every document can be traced back to its source and cited.

Setup:   pip install boto3            (optional for --check-text: pip install pdfplumber)
Usage examples (anonymous access, no AWS account needed):

  # Supreme Court: 20 English judgments from 2025, 20 from 2024
  python sample_judgments.py --bucket indian-supreme-court-judgments \
      --prefix data/pdf/year=2025/english/ --prefix data/pdf/year=2024/english/ \
      --n-per-prefix 20 --seed 42 --out eval_data/docs

  # High Courts: first run  `aws s3 ls s3://indian-high-court-judgments/ --no-sign-request`  (and go deeper with
  # more `aws s3 ls` calls) to find where the PDFs live, then pass those prefixes the same way.

Always check the dataset's license/terms (CC-BY-4.0 per the AWS registry listing) and cite the source.
"""
from __future__ import annotations

import argparse
import csv
import datetime as dt
import os
import random
import sys
from typing import Callable, Dict, List, Optional


def make_s3_client():
    try:
        import boto3
        from botocore import UNSIGNED
        from botocore.config import Config
    except ImportError:
        sys.exit("boto3 is required: pip install boto3")
    # Region of the Dattam Labs buckets per the AWS registry: ap-south-1. Anonymous (unsigned) requests.
    return boto3.client("s3", region_name="ap-south-1", config=Config(signature_version=UNSIGNED))


def list_pdfs(s3, bucket: str, prefix: str, max_keys: int) -> List[Dict]:
    """Return [{'key':..., 'size':...}] for .pdf objects under prefix (stops after max_keys objects listed)."""
    out, seen = [], 0
    paginator = s3.get_paginator("list_objects_v2")
    for page in paginator.paginate(Bucket=bucket, Prefix=prefix):
        for obj in page.get("Contents", []):
            seen += 1
            if obj["Key"].lower().endswith(".pdf"):
                out.append({"key": obj["Key"], "size": int(obj["Size"])})
            if seen >= max_keys:
                print(f"  WARNING: stopped listing {prefix!r} after {max_keys} objects; "
                      f"sample is then NOT uniform over the prefix.", file=sys.stderr)
                return out
    return out


def stratified_sample(items: List[Dict], n: int, rng: random.Random) -> List[Dict]:
    """Split by size into 3 equal-count strata (small/medium/large) and sample ~n/3 from each."""
    if len(items) <= n:
        return [dict(i, stratum="all") for i in items]
    items = sorted(items, key=lambda d: (d["size"], d["key"]))
    third = len(items) // 3
    strata = {"small": items[:third], "medium": items[third:2 * third], "large": items[2 * third:]}
    base, extra = divmod(n, 3)
    picked: List[Dict] = []
    for idx, (name, pool) in enumerate(strata.items()):
        k = min(len(pool), base + (1 if idx < extra else 0))
        picked += [dict(i, stratum=name) for i in rng.sample(pool, k)]
    return picked


def text_layer_chars(path: str) -> Optional[int]:
    """Total extractable characters (None if pdfplumber is not installed). Under ~500 => probably scanned."""
    try:
        import pdfplumber
    except ImportError:
        return None
    try:
        with pdfplumber.open(path) as pdf:
            return sum(len(p.extract_text() or "") for p in pdf.pages)
    except Exception:
        return -1


def run(args, s3=None, download: Optional[Callable[[str, str, str], None]] = None) -> List[Dict]:
    s3 = s3 or make_s3_client()
    download = download or (lambda bucket, key, dest: s3.download_file(bucket, key, dest))
    rng = random.Random(args.seed)
    os.makedirs(args.out, exist_ok=True)
    rows: List[Dict] = []
    for prefix in args.prefix:
        print(f"Listing s3://{args.bucket}/{prefix} ...")
        items = list_pdfs(s3, args.bucket, prefix, args.max_keys)
        print(f"  {len(items)} PDFs found")
        for it in stratified_sample(items, args.n_per_prefix, rng):
            it["prefix"] = prefix
            rows.append(it)

    today = dt.date.today().isoformat()
    for i, r in enumerate(rows, start=1):
        r["doc_id"] = f"doc_{i:03d}"
        dest = os.path.join(args.out, r["doc_id"] + ".pdf")
        print(f"Downloading {r['key']} -> {dest}")
        download(args.bucket, r["key"], dest)
        r.update(bucket=args.bucket, seed=args.seed, accessed=today)
        if args.check_text:
            r["text_chars"] = text_layer_chars(dest)

    fields = ["doc_id", "bucket", "key", "prefix", "size", "stratum", "seed", "accessed"]
    if args.check_text:
        fields.append("text_chars")
    manifest = os.path.join(args.out, "manifest.csv")
    with open(manifest, "w", newline="", encoding="utf-8") as f:
        w = csv.DictWriter(f, fieldnames=fields, extrasaction="ignore")
        w.writeheader()
        w.writerows(rows)
    print(f"Done: {len(rows)} documents. Manifest: {manifest}")
    return rows


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--bucket", required=True)
    ap.add_argument("--prefix", action="append", required=True, help="S3 prefix holding PDFs (repeatable)")
    ap.add_argument("--n-per-prefix", type=int, default=15)
    ap.add_argument("--seed", type=int, default=42)
    ap.add_argument("--out", default="eval_data/docs")
    ap.add_argument("--max-keys", type=int, default=200000, help="cap on objects listed per prefix")
    ap.add_argument("--check-text", action="store_true", help="count extractable text chars (flags scanned PDFs)")
    run(ap.parse_args())


if __name__ == "__main__":
    main()
