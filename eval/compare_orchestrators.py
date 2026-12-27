"""配对比较手动与图编排报告；只比较双方实际采用模型的共同样本。"""

import argparse
import json
from pathlib import Path


def compare(manual, graph):
    if manual.get("mode") != "manual-model" or graph.get("mode") != "graph-model":
        raise ValueError("需要手动与图模型报告")
    for key in ("seed", "cases_sha256", "selected_case_ids", "planning_start", "catalog_sha256", "model_identity"):
        if key not in manual or manual[key] is None or manual[key] != graph.get(key):
            raise ValueError(f"报告比较条件缺失或不一致：{key}")
    if not manual["model_identity"].get("model"):
        raise ValueError("模型身份未知，不能比较")
    def index(report):
        rows = report["results"]
        result = {r["id"]: r for r in rows}
        if len(result) != len(rows) or set(result) != set(report["selected_case_ids"]):
            raise ValueError("报告用例不完整或重复")
        return result
    a, b = index(manual), index(graph)
    paired = []
    excluded = []
    for key in manual["selected_case_ids"]:
        left, right = a[key], b[key]
        if left.get("proposal_status") != "applied" or right.get("proposal_status") != "applied":
            excluded.append({"id": key, "manual": left.get("proposal_status"), "graph": right.get("proposal_status")})
            continue
        if any(not isinstance(row.get("proposal_overlap"), dict)
               or row["proposal_overlap"].get("matched_meal_slots", 0) <= 0 for row in (left, right)):
            excluded.append({"id": key, "reason": "missing_or_zero_candidate_overlap"})
            continue
        metrics = {}
        for name in left["counts"].keys() & right["counts"].keys():
            x, y = left["counts"][name], right["counts"][name]
            metrics[name] = {"manual": x, "graph": y,
                             "rate_delta": round(y[0] / y[1] - x[0] / x[1], 4) if x[1] and y[1] else None}
        paired.append({"id": key, "manual_seconds": left["seconds"], "graph_seconds": right["seconds"],
                       "manual_tokens": left["tokens"], "graph_tokens": right["tokens"], "metrics": metrics,
                       "manual_proposal_overlap": left.get("proposal_overlap"),
                       "graph_proposal_overlap": right.get("proposal_overlap")})
    return {"paired_applied": paired, "excluded": excluded,
            "note": "仅比较双方有候选交集的样本；交集不证明因果，模型随机性和筛选偏差仍存在。"}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("manual", type=Path)
    parser.add_argument("graph", type=Path)
    args = parser.parse_args()
    try:
        result = compare(*(json.loads(path.read_text(encoding="utf-8")) for path in (args.manual, args.graph)))
    except (ValueError, KeyError) as exc:
        raise SystemExit(str(exc)) from exc
    print(json.dumps(result, ensure_ascii=False, indent=2))


if __name__ == "__main__":
    main()
