"""Run deterministic web classifier (and optional local ONNX MobileBERT) over the multi-domain benchmark."""
import json
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
CASES = json.loads((ROOT / "tests/eval_benchmark.json").read_text(encoding="utf-8"))

js_script = (
    "import { readFileSync } from 'node:fs';"
    "import { deterministicClassify } from './web/client.mjs';"
    "const cases = JSON.parse(readFileSync('./tests/eval_benchmark.json', 'utf8'));"
    "const out = cases.map(([exp, quote]) => ({ expected: exp, predicted: deterministicClassify({ quote }).label, quote }));"
    "console.log(JSON.stringify(out));"
)
res = subprocess.run(["node", "--input-type=module", "-e", js_script], cwd=ROOT, capture_output=True, text=True, check=True)
static_rows = json.loads(res.stdout)

summary = {"total": len(CASES), "static_rules": {"correct": 0, "by_class": {}, "errors": []}}
for r in static_rows:
    exp, pred = r["expected"], r["predicted"]
    b = summary["static_rules"]["by_class"].setdefault(exp, {"total": 0, "correct": 0})
    b["total"] += 1
    if exp == pred:
        b["correct"] += 1
        summary["static_rules"]["correct"] += 1
    else:
        summary["static_rules"]["errors"].append(r)

if "--local" in sys.argv:
    sys.path.insert(0, str(ROOT))
    from marginmolt.model import Reader
    reader = Reader()
    loc = {"correct": 0, "by_class": {}, "errors": []}
    for exp, quote in CASES:
        pred, scores = reader.assess(quote)
        b = loc["by_class"].setdefault(exp, {"total": 0, "correct": 0})
        b["total"] += 1
        if exp == pred:
            b["correct"] += 1
            loc["correct"] += 1
        else:
            loc["errors"].append({"expected": exp, "predicted": pred, "scores": scores, "quote": quote})
    summary["local_mobilebert"] = loc

print(json.dumps(summary, indent=2))
