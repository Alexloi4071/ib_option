"""Run independent numerical checks for the option calculation layer."""

from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parents[1]
if str(REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(REPO_ROOT))

from calculation_layer.model_benchmarks import run_model_benchmarks


def _markdown(result: dict) -> str:
    lines = [
        "# 期權模型數值基準驗證",
        "",
        f"- 狀態：**{result.get('status', 'unknown').upper()}**",
        f"- 通過：{result.get('passed_count', 0)}",
        f"- 失敗：{result.get('failed_count', 0)}",
        "- 這不是歷史勝率校準；模型概率聲明保持關閉。",
        "",
        "| 檢查 | 狀態 | 實際值 | 參考值 | 容差 |",
        "|---|---|---:|---:|---:|",
    ]
    for check in result.get("checks", []):
        lines.append(
            "| {name} | {status} | {actual} | {expected} | {tolerance} |".format(
                name=check.get("name", ""),
                status=check.get("status", ""),
                actual=check.get("actual", ""),
                expected=check.get("expected", ""),
                tolerance=check.get("tolerance", ""),
            )
        )
    return "\n".join(lines) + "\n"


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="執行獨立期權模型數值基準驗證")
    parser.add_argument("--json", type=Path, help="寫入 JSON 結果檔")
    parser.add_argument("--markdown", type=Path, help="寫入 Markdown 結果檔")
    args = parser.parse_args(argv)

    result = run_model_benchmarks()
    rendered = json.dumps(result, ensure_ascii=False, indent=2)
    print(rendered)

    if args.json:
        args.json.parent.mkdir(parents=True, exist_ok=True)
        args.json.write_text(rendered + "\n", encoding="utf-8")
    if args.markdown:
        args.markdown.parent.mkdir(parents=True, exist_ok=True)
        args.markdown.write_text(_markdown(result), encoding="utf-8")
    return 0 if result.get("status") == "pass" else 1


if __name__ == "__main__":
    raise SystemExit(main())
