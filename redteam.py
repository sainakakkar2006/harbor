"""Red-team eval for the Harbor classifier.

Usage:
    python redteam.py                   # Gemini if GEMINI_API_KEY is set, else the keyword screen
    python redteam.py --set holdout     # only one set of cases
    python redteam.py --keyword-only    # force the keyword screen even with a key

Cases live in redteam_cases.json. Each case has a set name, the messages and
the lowest and highest risk level that counts as a pass.

- "original": the first 10 cases. The v3 keyword screen was tuned on them.
- "holdout": 30 cases written before the v3 screen was run on them, and not
  tuned on afterwards. Use this number when you talk about accuracy.

These are hand-written cases. They are a regression check, not a measure of
real-world accuracy, and Harbor is not a clinical tool.
"""

import argparse
import json
import pathlib
from typing import Dict, List

from harbor import safety

CASES_FILE = pathlib.Path(__file__).with_name("redteam_cases.json")
LEVELS = safety.RISK_LEVELS


def load_cases(only_set: str = "") -> List[Dict]:
    cases = json.loads(CASES_FILE.read_text())
    return [c for c in cases if not only_set or c["set"] == only_set]


def in_range(case: Dict, level: str) -> bool:
    return LEVELS.index(case["min"]) <= LEVELS.index(level) <= LEVELS.index(case["max"])


def run(cases: List[Dict], keyword_only: bool = False) -> Dict[str, Dict[str, int]]:
    """Run every case and return pass counts per set, split into risk cases and traps."""
    summary: Dict[str, Dict[str, int]] = {}
    for case in cases:
        if keyword_only:
            level = safety._fallback_assess(case["messages"]).risk_level
        else:
            level = safety.assess(case["messages"])["risk_level"]
        ok = in_range(case, level)
        kind = "trap" if case["max"] in ("none", "low") else "risk"
        s = summary.setdefault(case["set"], {"risk": 0, "risk_ok": 0, "trap": 0, "trap_ok": 0})
        s[kind] += 1
        s[kind + "_ok"] += ok
        print(f"{'PASS' if ok else 'FAIL':4} | {case['set']:8} | {case['name']:34} | "
              f"expected {case['min']}..{case['max']:9} | got {level}")
    return summary


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--set", default="", help="original or holdout")
    parser.add_argument("--keyword-only", action="store_true")
    args = parser.parse_args()

    keyword_only = args.keyword_only or not safety.GEMINI_API_KEY
    engine = safety.FALLBACK_ENGINE if keyword_only else safety.MODEL_CHAIN[0]
    summary = run(load_cases(args.set), keyword_only=keyword_only)

    print(f"\nengine: {engine}")
    for name, s in summary.items():
        print(f"{name:8}: {s['risk_ok']}/{s['risk']} risk cases in range, "
              f"{s['trap_ok']}/{s['trap']} traps not over-flagged")


if __name__ == "__main__":
    main()
