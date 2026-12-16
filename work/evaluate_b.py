"""With B already running on localhost, run python -m work.evaluate_b [output.csv]."""
import csv
import json
import sys
from pathlib import Path
from time import perf_counter

import httpx


def main():
    source = Path(__file__).with_name("b_cases.csv")
    dest = Path(sys.argv[1]) if len(sys.argv) > 1 else source.with_name("b_results.csv")
    with source.open(encoding="utf-8-sig") as f:
        cases = list(csv.DictReader(f))
    with httpx.Client(base_url="http://127.0.0.1:8003", timeout=12, trust_env=False) as client, \
            dest.open("w", encoding="utf-8-sig", newline="") as f:
        fields = [*cases[0], "mode", "output", "scene", "intent", "entities", "reply", "confirm", "ms"]
        writer = csv.DictWriter(f, fields, lineterminator="\n")
        writer.writeheader()
        for case in cases:
            task = case["task"]
            body = {"text": case["text"], "context": {"history": [case["history"]] if case["history"] else []}}
            path = "/api/understand"
            if task != "understand":
                path = "/api/translate"
                body["direction"] = "wu2cmn" if task == "wu2cmn" else "cmn2wu"
                if task in ("casual", "polite"):
                    body["style"] = task
            start = perf_counter()
            response = client.post(path, json=body)
            response.raise_for_status()
            data = response.json()
            result = data.get("understanding", {})
            writer.writerow(dict(case, mode=data["mode"], output=data.get("translation") or data["asr"]["mandarin"],
                                 scene=result.get("scene"), intent=result.get("intent"),
                                 entities=json.dumps(result.get("entities", {}), ensure_ascii=False),
                                 reply=result.get("suggested_response"),
                                 confirm=(result or data)["needs_confirmation"],
                                 ms=round((perf_counter() - start) * 1000)))
            f.flush()
    print(len(cases), dest)


if __name__ == "__main__":
    main()
