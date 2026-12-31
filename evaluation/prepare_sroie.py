"""Download a fixed local sample of the public SROIE test split; no ML dependencies."""
import argparse
from datetime import datetime
from decimal import Decimal, InvalidOperation
import hashlib
import io
import json
from pathlib import Path
import random
import re
from urllib.parse import urlencode
from urllib.request import Request, urlopen

from PIL import Image

ROOT = Path(__file__).resolve().parent / "sroie"
DATASET = "jsdnrs/ICDAR2019-SROIE"
API = "https://datasets-server.huggingface.co/rows"
SOURCE = "https://huggingface.co/datasets/" + DATASET
SEED = 42
PAGE_SIZE = 100


def download(url):
    with urlopen(Request(url, headers={"User-Agent": "Reimburse-AI-evaluation/1.0"}), timeout=90) as response:
        return response.read()


def get_rows(offset, length):
    query = urlencode({"dataset": DATASET, "config": "default", "split": "test",
                       "offset": offset, "length": length})
    return json.loads(download(API + "?" + query))


def parse_date(value):
    """SROIE annotations use day-first dates. Skip unparseable labels."""
    value = str(value or "").strip()
    for fmt in ("%d/%m/%Y", "%d-%m-%Y", "%d.%m.%Y", "%d/%m/%y", "%d-%m-%y",
                "%d.%m.%y", "%Y-%m-%d", "%Y/%m/%d", "%d %b %Y", "%d %B %Y",
                "%d-%b-%Y", "%d/%b/%Y", "%d-%b-%y"):
        try:
            return datetime.strptime(value, fmt).date().isoformat()
        except ValueError:
            pass
    return None


def parse_total(value):
    value = re.sub(r"^(RM|MYR)\s*", "", str(value or "").strip(), flags=re.I)
    if not re.fullmatch(r"(?:\d+|\d{1,3}(?:,\d{3})+)(?:\.\d{1,2})?", value):
        return None
    try:
        return float(Decimal(value.replace(",", "")))
    except InvalidOperation:
        return None


def ground_truth(row):
    entities = row["entities"]
    result = {"merchant": str(entities.get("company") or "").strip() or None,
              "date": parse_date(entities.get("date")),
              "total": parse_total(entities.get("total"))}
    # A missing/unsupported annotation is not evidence that the field is absent.
    return {k: v for k, v in result.items() if v is not None}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--count", type=int, default=50)
    args = parser.parse_args()
    manifest_path = ROOT / "ground_truth.json"
    if manifest_path.exists():
        old = json.loads(manifest_path.read_text(encoding="utf-8"))
        if len(old["cases"]) != args.count:
            parser.error("Existing sample has a different count. Keep it for reproducible comparison.")
        for case in old["cases"]:
            p = ROOT / case["image_path"]
            if not p.is_file() or hashlib.sha256(p.read_bytes()).hexdigest() != case["sha256"]:
                parser.error(f"Cached sample is missing or changed: {p}")
        print("Existing verified sample:", manifest_path)
        return

    first = get_rows(0, 1)
    total = first["num_rows_total"]
    if not 1 <= args.count <= total:
        parser.error(f"--count must be 1–{total}")
    selected = sorted(random.Random(SEED).sample(range(total), args.count))
    ROOT.mkdir(parents=True, exist_ok=True)
    (ROOT / "images").mkdir(exist_ok=True)
    cases = []
    revisions = set()
    for offset in sorted({(n // PAGE_SIZE) * PAGE_SIZE for n in selected}):
        page = get_rows(offset, min(PAGE_SIZE, total - offset))
        if page["num_rows_total"] != total:
            raise RuntimeError("Dataset changed during sampling.")
        for entry in page["rows"]:
            index = entry["row_idx"]
            if index not in selected:
                continue
            row = entry["row"]
            src = row["image"]["src"]
            match = re.search(r"/--/([0-9a-f]{40})/--/", src)
            if match:
                revisions.add(match.group(1))
            filename = f"images/sroie_{index:04d}.png"
            raw = download(src)
            with Image.open(io.BytesIO(raw)) as im:
                im.convert("RGB").save(ROOT / filename)
            case = {
                "id": row["key"], "row_index": index, "image_path": filename,
                "sha256": hashlib.sha256((ROOT / filename).read_bytes()).hexdigest(),
                "expected": ground_truth(row),
            }
            cases.append(case)
            print(f"Downloaded {len(cases)}/{args.count}: {case['id']}", flush=True)
    if len(cases) != args.count or len(revisions) > 1:
        raise RuntimeError("Incomplete sample or inconsistent source revisions; no manifest saved.")
    manifest = {"source": SOURCE, "dataset": DATASET, "split": "test", "seed": SEED,
                "source_revision": next(iter(revisions), None), "population": total,
                "license": "CC BY 4.0", "cases": cases}
    manifest_path.write_text(json.dumps(manifest, indent=2)+"\n", encoding="utf-8")
    print("Saved:", manifest_path)
    print("Keep the SROIE images and detailed results local; some receipts contain personal data.")


if __name__ == "__main__":
    main()
