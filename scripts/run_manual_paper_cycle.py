"""On-demand manual Paper/offline cycle runner for non-24/7 local machines (S6P-3).

Replaces background cron schedules when the PC is powered off between sessions:
- `--offline` (default): refreshes `output/feature_store/` from saved snapshots
  and regenerates calibration/attribution review report + protected candidate
  weights JSON under `output/review_proposals/`.
- `--paper`: runs a strict read-only Paper port validation and connectivity
  smoke probe first, optionally collects RTH evidence if `--tickers` is passed,
  then executes the offline export and review steps.

Never submits orders and never overwrites active baseline weights.
"""

from __future__ import annotations

import argparse
import json
import subprocess
import sys
from datetime import datetime, timezone
from pathlib import Path
from typing import List

REPO_ROOT = Path(__file__).resolve().parents[1]
if str(REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(REPO_ROOT))


def _run_step(name: str, cmd: List[str]) -> dict:
    proc = subprocess.run(cmd, cwd=str(REPO_ROOT), capture_output=True, text=True, check=False)
    return {
        "step": name,
        "returncode": proc.returncode,
        "stdout_tail": proc.stdout.strip()[-400:],
        "stderr_tail": proc.stderr.strip()[-400:],
    }


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    mode = parser.add_mutually_exclusive_group()
    mode.add_argument("--offline", action="store_true", help="Offline export + review only (default)")
    mode.add_argument("--paper", action="store_true", help="Validate Paper Gateway (read-only) before export + review")
    parser.add_argument("--source-dir", type=Path, default=Path("output"))
    parser.add_argument("--store-dir", type=Path, default=Path("output/feature_store"))
    parser.add_argument("--proposal-dir", type=Path, default=Path("output/review_proposals"))
    parser.add_argument("--ibkr-host", default="127.0.0.1")
    parser.add_argument("--ibkr-port", type=int, default=4002)
    args = parser.parse_args()

    stamp = datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%SZ")
    steps: List[dict] = []

    if args.paper:
        from data_layer.ibkr_client import validate_ibkr_session_target
        try:
            validate_ibkr_session_target(mode="paper", host=args.ibkr_host, port=args.ibkr_port)
        except ValueError as exc:
            print(f"ERROR: {exc}", file=sys.stderr)
            return 2
        probe_out = args.proposal_dir / f"paper_probe_{stamp}.json"
        probe_out.parent.mkdir(parents=True, exist_ok=True)
        steps.append(_run_step("paper_probe", [
            sys.executable, "scripts/probe_provider_connectivity.py",
            "--ibkr-mode", "paper",
            "--ibkr-host", args.ibkr_host,
            "--ibkr-port", str(args.ibkr_port),
            "--output", str(probe_out),
        ]))

    steps.append(_run_step("export_feature_store", [
        sys.executable, "scripts/export_feature_store_index.py",
        "--source-dir", str(args.source_dir),
        "--dest-dir", str(args.store_dir),
    ]))

    args.proposal_dir.mkdir(parents=True, exist_ok=True)
    steps.append(_run_step("review_proposal", [
        sys.executable, "scripts/generate_ai_review_proposal.py",
        "--records", str(args.store_dir),
        "--proposed-version", f"v2_candidate_{stamp}",
        "--output-weights", str(args.proposal_dir / f"weights_proposal_{stamp}.json"),
        "--output-report", str(args.proposal_dir / f"review_report_{stamp}.md"),
    ]))

    failed = [s for s in steps if s["returncode"] != 0]
    summary = {
        "status": "error" if failed else "ok",
        "mode": "paper" if args.paper else "offline",
        "timestamp_utc": stamp,
        "steps": steps,
    }
    print(json.dumps(summary, ensure_ascii=False, indent=2))
    return 1 if failed else 0


if __name__ == "__main__":
    raise SystemExit(main())
