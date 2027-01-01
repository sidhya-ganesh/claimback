"""Labels every seller note once, on my laptop, and saves the labels to data/note_labels.json.
The production server reads that file instead of running DistilBERT. Rerun after the shipment data changes.
Run from the project folder: python classifier/label_notes.py"""
import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import predict

ROOT = Path(__file__).resolve().parent.parent

with open(ROOT / "data" / "shipments.json") as f:
    notes = sorted({(s.get("seller_note") or "").strip() for s in json.load(f)} - {""})

predict._saved_labels.cache_clear()
predict.LABELS_FILE = ROOT / "data" / "no-saved-labels.json"   # ignore any old file: label fresh

labels = {}
for i, note in enumerate(notes, 1):
    result = predict.classify_note(note)           # the same router the app uses: DistilBERT, then the LLM
    labels[note] = {k: result[k] for k in ("label", "confidence", "source")}
    print(f"{i}/{len(notes)} {result['label']:<18} {result['source']:<10} {note[:60]}")

out = ROOT / "data" / "note_labels.json"
out.write_text(json.dumps(labels, indent=2, ensure_ascii=False))
print(f"saved {len(labels)} labels to {out}")
