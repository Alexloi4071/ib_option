"""Stage 7: Modern, read-only Option Trading System Web UI backend (web_v3).

Strictly read-only decision-support dashboard replacing the sealed legacy
web_layer/ (Flask) and web_ui/ (FastAPI) prototypes. Zero mock data, zero
order placement, hardened CSP (per-request nonce) & Fetch Metadata headers.
"""

from __future__ import annotations

import base64
import json
import os
import re
import subprocess
import sys
import threading
import uuid
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Dict, List, Optional

from fastapi import FastAPI, HTTPException, Query, Request
from fastapi.responses import HTMLResponse, JSONResponse
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel, Field

REPO_ROOT = Path(__file__).resolve().parents[1]
if str(REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(REPO_ROOT))

from calculation_layer.module1_support_resistance import SupportResistanceCalculator
from calculation_layer.module28_position_calculator import PositionCalculator
from calculation_layer.module63_feature_store import RecommendationFeatureStore
from calculation_layer.module66_probability_calibration import ProbabilityCalibrator
from calculation_layer.pnl_error_attribution import (
    attribute_trade_outcome,
    summarize_error_attribution,
)
from calculation_layer.strategy_recommendation import StrategyRecommender
from utils.provenance import current_git_commit
from utils.scoring_weights import DEFAULT_WEIGHTS_PATH, load_scoring_weights

WEB_V3_DIR = Path(__file__).resolve().parent
TEMPLATE_PATH = WEB_V3_DIR / "templates" / "index.html"
STATIC_DIR = WEB_V3_DIR / "static"

app = FastAPI(
    title="Option Trading System v3 (Read-Only)",
    version="3.0.0",
    docs_url=None,
    redoc_url=None,
)
app.mount("/static", StaticFiles(directory=str(STATIC_DIR)), name="static")

_ANALYSIS_SEMAPHORE = threading.Semaphore(2)


def _is_web_v3_enabled() -> bool:
    """Enforce OPTION_WEB_ENABLE inside web_v3.app so direct uvicorn launch cannot bypass gate (H-05)."""
    if os.environ.get("OPTION_WEB_ENABLE", "").strip() == "1":
        return True
    # Allow explicit in-process pytest TestClient runs unless explicitly disabled
    if os.environ.get("PYTEST_CURRENT_TEST") and os.environ.get("OPTION_WEB_ENABLE", "").strip() != "0":
        return True
    return False


def _new_nonce() -> str:
    return base64.b64encode(os.urandom(16)).decode("ascii")


@app.middleware("http")
async def security_headers_and_fetch_metadata(request: Request, call_next):
    if not _is_web_v3_enabled():
        return JSONResponse(
            {"detail": "Web UI is disabled by default (H-05). Set OPTION_WEB_ENABLE=1 to enable."},
            status_code=503,
        )
    # Fetch Metadata resource isolation (blocks cross-site non-navigate API requests)
    site = request.headers.get("sec-fetch-site")
    mode = request.headers.get("sec-fetch-mode")
    dest = request.headers.get("sec-fetch-dest")
    if site and site not in {"same-origin", "same-site", "none"}:
        if not (site == "cross-site" and mode == "navigate" and request.method == "GET" and dest not in {"object", "embed"}):
            return JSONResponse({"detail": "cross-site request blocked"}, status_code=403)

    nonce = _new_nonce()
    request.state.csp_nonce = nonce
    response = await call_next(request)
    response.headers["Vary"] = "Sec-Fetch-Dest, Sec-Fetch-Mode, Sec-Fetch-Site"
    response.headers["X-Content-Type-Options"] = "nosniff"
    response.headers["X-Frame-Options"] = "DENY"
    response.headers["Referrer-Policy"] = "strict-origin-when-cross-origin"
    response.headers["Cross-Origin-Opener-Policy"] = "same-origin-allow-popups"
    response.headers["Cross-Origin-Resource-Policy"] = "same-origin"
    response.headers["Permissions-Policy"] = "camera=(), geolocation=(), microphone=()"
    response.headers["Content-Security-Policy"] = "; ".join([
        f"script-src 'nonce-{nonce}' 'strict-dynamic' 'report-sample'",
        "style-src 'self'",
        "img-src 'self' data:",
        "connect-src 'self'",
        "object-src 'none'",
        "base-uri 'none'",
        "frame-ancestors 'none'",
        "form-action 'self'",
        "require-trusted-types-for 'script'",
    ])
    return response


def _read_json_if_exists(path: Path) -> Optional[Dict[str, Any]]:
    if not path.is_file():
        return None
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
        return data if isinstance(data, dict) else None
    except Exception:
        return None


def _load_archive_records(archive_dir: Optional[Path] = None) -> List[Dict[str, Any]]:
    root = archive_dir or (REPO_ROOT / "output" / "feature_store")
    if not root.is_dir():
        return []
    records: List[Dict[str, Any]] = []
    for path in sorted(root.rglob("*.json")):
        obj = _read_json_if_exists(path)
        if isinstance(obj, dict) and obj.get("schema_version") == "recommendation_feature_v1":
            records.append(obj)
    return records


def _list_weight_configs() -> List[Dict[str, Any]]:
    cfg_dir = REPO_ROOT / "config"
    items: List[Dict[str, Any]] = []
    if not cfg_dir.is_dir():
        return items
    for path in sorted(cfg_dir.glob("scoring_weights_*.json")):
        payload = _read_json_if_exists(path)
        if not payload:
            continue
        items.append({
            "filename": path.name,
            "weights_version": payload.get("weights_version"),
            "status": payload.get("status"),
            "parent_version": payload.get("parent_version"),
            "approved_by": payload.get("approved_by"),
            "requires_oos_brier_improvement": payload.get("requires_oos_brier_improvement"),
            "delta_profiles": payload.get("delta_profiles"),
            "environment_thresholds": payload.get("environment_thresholds"),
            "proposal_notes": payload.get("proposal_notes") or [],
        })
    return items


@app.get("/", response_class=HTMLResponse)
async def index(request: Request):
    html = TEMPLATE_PATH.read_text(encoding="utf-8")
    nonce = getattr(request.state, "csp_nonce", "")
    rendered = html.replace("__CSP_NONCE__", nonce)
    return HTMLResponse(content=rendered)


@app.get("/api/overview")
async def api_overview():
    weights = load_scoring_weights(DEFAULT_WEIGHTS_PATH)
    followup_dir = REPO_ROOT / "output" / "verify" / "followup"
    logs: List[Dict[str, str]] = []
    if followup_dir.is_dir():
        for path in sorted(followup_dir.glob("*.log")):
            first_line = path.read_text(encoding="utf-8", errors="replace").splitlines()[:1]
            logs.append({
                "name": path.stem,
                "file": path.name,
                "summary": first_line[0].replace("Task: ", "").strip() if first_line else "",
            })
    paper_smoke = _read_json_if_exists(followup_dir / "paper_smoke_20261220.json")
    archive_records = _load_archive_records()
    _, paper_port = _resolve_ibkr_paper_target()
    return {
        "mode": "read_only",
        "order_placement_enabled": False,
        "ibkr_default_target": f"paper_{paper_port}",
        "head_commit": current_git_commit(REPO_ROOT),
        "active_weights_version": weights.get("weights_version"),
        "active_weights_status": weights.get("status"),
        "followup_log_count": len(logs),
        "followup_logs": logs,
        "paper_smoke": paper_smoke,
        "archive_record_count": len(archive_records),
    }


@app.get("/api/weights")
async def api_weights():
    return {
        "active_file": DEFAULT_WEIGHTS_PATH.name,
        "configs": _list_weight_configs(),
    }


@app.get("/api/archive")
async def api_archive(
    ticker: Optional[str] = Query(default=None),
    strategy: Optional[str] = Query(default=None),
    iv_regime: Optional[str] = Query(default=None),
    dte_bucket: Optional[str] = Query(default=None),
    event_flag: Optional[str] = Query(default=None),
):
    records = _load_archive_records()
    filtered = RecommendationFeatureStore.query_records(
        records,
        ticker=ticker.upper() if ticker else None,
        strategy=strategy.lower() if strategy else None,
        iv_regime=iv_regime.lower() if iv_regime else None,
        dte_bucket=dte_bucket.lower() if dte_bucket else None,
        event_flag=event_flag.lower() if event_flag else None,
    )
    calibration = ProbabilityCalibrator().fit(filtered) if filtered else {
        "status": "unavailable",
        "labeled_sample_count": 0,
        "diagnostics": {"status": "unavailable", "calibration_verdict": "not_calibrated", "brier_score": None},
    }
    attributions = []
    for rec in filtered:
        outcome = rec.get("outcome") or {}
        if outcome.get("status") != "labeled":
            continue
        tags = rec.get("tags") or {}
        # ADD-03: Align holding_days with calendar-day theta_daily_entry instead of trading days.
        _holding_cal_days = outcome.get("horizon_calendar_days")
        if _holding_cal_days is None and outcome.get("horizon_trading_days") is not None:
            try:
                _holding_cal_days = round(float(outcome.get("horizon_trading_days")) * (365.0 / 252.0), 4)
            except (TypeError, ValueError):
                _holding_cal_days = None
        attributions.append(attribute_trade_outcome(
            strategy=tags.get("strategy") or rec.get("selected_strategy") or "",
            entry_underlying=outcome.get("entry_underlying_price"),
            exit_underlying=outcome.get("exit_underlying_price"),
            entry_option_premium=outcome.get("entry_option_price"),
            exit_option_premium=outcome.get("exit_option_price"),
            delta_entry=outcome.get("delta_entry"),
            gamma_entry=outcome.get("gamma_entry"),
            vega_entry=outcome.get("vega_entry"),
            theta_daily_entry=outcome.get("theta_daily_entry"),
            holding_days=_holding_cal_days,
            entry_iv_decimal=outcome.get("entry_iv_decimal"),
            exit_iv_decimal=outcome.get("exit_iv_decimal"),
            slippage_per_contract=outcome.get("slippage_per_contract"),
            commission_per_contract=outcome.get("commission_per_contract"),
            tags=tags,
        ))
    return {
        "total_records": len(records),
        "matched_count": len(filtered),
        "records": [
            {
                "ticker": r.get("ticker"),
                "analysis_timestamp": r.get("analysis_timestamp"),
                "selected_strategy": r.get("selected_strategy"),
                "selected_expiry": r.get("selected_expiry"),
                "selected_strike": r.get("selected_strike"),
                "tags": r.get("tags") or {},
                "outcome_status": (r.get("outcome") or {}).get("status", "unlabeled"),
            }
            for r in filtered[:200]
        ],
        "calibration": calibration.get("diagnostics") or {},
        "error_attribution": summarize_error_attribution(attributions),
    }


class EnvironmentRequest(BaseModel):
    fundamental_health_score: Optional[float] = Field(default=None, ge=0, le=100)
    trend: Optional[str] = None
    momentum_score: Optional[float] = Field(default=None, ge=0, le=100)
    iv_hv_ratio: Optional[float] = Field(default=None, gt=0)
    iv_rank: Optional[float] = Field(default=None, ge=0, le=100)
    days_to_event: Optional[float] = Field(default=None, ge=0)


@app.post("/api/tools/environment")
async def api_tool_environment(payload: EnvironmentRequest):
    rec = StrategyRecommender()
    return rec.synthesize_market_environment(
        fundamental_health_score=payload.fundamental_health_score,
        trend=payload.trend,
        momentum_score=payload.momentum_score,
        iv_hv_ratio=payload.iv_hv_ratio,
        iv_rank=payload.iv_rank,
        days_to_event=payload.days_to_event,
    )


class RangeAnchorRequest(BaseModel):
    stock_price: float = Field(gt=0)
    implied_volatility_pct: float = Field(gt=0, le=200)
    days_to_expiration: int = Field(gt=0, le=1825)
    target_price: Optional[float] = Field(default=None, gt=0)


@app.post("/api/tools/range-anchor")
async def api_tool_range_anchor(payload: RangeAnchorRequest):
    calc = SupportResistanceCalculator()
    try:
        multi = calc.calculate_multi_confidence(
            stock_price=payload.stock_price,
            implied_volatility=payload.implied_volatility_pct,
            days_to_expiration=payload.days_to_expiration,
            confidence_levels=["68%", "80%", "90%", "95%"],
        )
        anchor = None
        if payload.target_price is not None:
            single = calc.calculate(
                stock_price=payload.stock_price,
                implied_volatility=payload.implied_volatility_pct,
                days_to_expiration=payload.days_to_expiration,
                z_score=1.0,
            )
            anchor = single.anchor_price(payload.target_price)
        return {"status": "available", "ranges": multi, "target_anchor": anchor}
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc


class TpSlRequest(BaseModel):
    strike: float = Field(gt=0)
    option_type: str
    strategy_type: str
    entry_premium: float = Field(gt=0)
    remaining_days_at_exit: float = Field(ge=0)
    implied_volatility_pct: float = Field(gt=0, le=500)
    underlying_target_price: Optional[float] = Field(default=None, gt=0)
    underlying_stop_price: Optional[float] = Field(default=None, gt=0)
    risk_free_rate_pct: float = Field(default=0.0, ge=-5, le=25)
    iv_shift_pct: float = Field(default=0.0, ge=-100, le=200)
    dividend_yield_pct: float = Field(default=0.0, ge=0, le=50)
    use_american: bool = False


@app.post("/api/tools/tp-sl-translate")
async def api_tool_tp_sl_translate(payload: TpSlRequest):
    return PositionCalculator.translate_underlying_tp_sl_to_option_premium(
        strike=payload.strike,
        option_type=payload.option_type,
        strategy_type=payload.strategy_type,
        entry_premium=payload.entry_premium,
        remaining_days_at_exit=payload.remaining_days_at_exit,
        implied_volatility=payload.implied_volatility_pct / 100.0,
        underlying_target_price=payload.underlying_target_price,
        underlying_stop_price=payload.underlying_stop_price,
        risk_free_rate=payload.risk_free_rate_pct / 100.0,
        iv_shift_decimal=payload.iv_shift_pct / 100.0,
        dividend_yield=payload.dividend_yield_pct / 100.0,
        use_american=payload.use_american,
    )


# ---------------------------------------------------------------------------
# Automated Ticker + Expiration Analysis (isolated Paper read-only subprocess)
# ---------------------------------------------------------------------------
_TICKER_RE = re.compile(r"^[A-Z0-9.\-^]{1,15}$")
_EXPIRY_RE = re.compile(r"^\d{4}-\d{2}-\d{2}$")
_ANALYSIS_JOBS: Dict[str, Dict[str, Any]] = {}
_MAX_ANALYSIS_JOBS = 100
_JOBS_LOCK = threading.Lock()
_CLIENT_ID_SEQ = 2810


def _resolve_ibkr_paper_target() -> tuple[str, int]:
    try:
        from config.settings import settings
        host = str(getattr(settings, "IBKR_HOST", "127.0.0.1") or "127.0.0.1")
        port = int(
            getattr(
                settings,
                "IBKR_PORT_PAPER",
                getattr(settings, "IBKR_PAPER_PORT", getattr(settings, "IBKR_PORT", 4002)),
            )
            or 4002
        )
        return host, port
    except Exception:
        return "127.0.0.1", 4002


def _next_client_id() -> int:
    global _CLIENT_ID_SEQ
    with _JOBS_LOCK:
        cid = _CLIENT_ID_SEQ
        _CLIENT_ID_SEQ = 2810 if _CLIENT_ID_SEQ >= 2899 else _CLIENT_ID_SEQ + 1
        return cid


class AutoAnalyzeRequest(BaseModel):
    ticker: str
    expiration: Optional[str] = None
    use_ibkr: bool = True


@app.get("/api/analyze/expirations")
def api_analyze_expirations(ticker: str = Query(..., min_length=1, max_length=15)):
    symbol = ticker.strip().upper()
    if not _TICKER_RE.match(symbol):
        raise HTTPException(status_code=400, detail="股票代碼格式無效")
    exp_cid = _next_client_id()
    ib_host, ib_port = _resolve_ibkr_paper_target()
    code = "\n".join([
        "import json, logging, sys",
        "logging.disable(logging.CRITICAL)",
        "sys.path.insert(0, '.')",
        "from data_layer.ibkr_client import IBKRClient",
        f"c = IBKRClient(mode='paper', host={ib_host!r}, port={ib_port}, client_id={exp_cid})",
        "exps = []",
        "try:",
        "    if not c.connect(timeout=6):",
        f"        raise RuntimeError('IBKR Paper {ib_port} 連線失敗')",
        f"    exps = list(c.get_option_expirations({symbol!r}) or [])",
        "finally:",
        "    c.disconnect()",
        "print(json.dumps({'status': 'ok', 'expirations': exps}))",
    ])
    try:
        proc = subprocess.run(
            [sys.executable, "-c", code],
            cwd=str(REPO_ROOT),
            capture_output=True,
            text=True,
            timeout=20,
            check=False,
        )
    except subprocess.TimeoutExpired as exc:
        raise HTTPException(status_code=504, detail=f"IBKR Paper ({ib_port}) 查詢到期日逾時（20 秒）") from exc
    if proc.returncode != 0:
        detail = (proc.stderr or proc.stdout or f"無法連線至 IBKR Paper ({ib_port})").strip().splitlines()[-1]
        raise HTTPException(status_code=503, detail=detail)
    try:
        payload = json.loads(proc.stdout.strip().splitlines()[-1])
        return {"ticker": symbol, "expirations": payload.get("expirations", []), "source": f"ibkr_paper_{ib_port}"}
    except Exception as exc:
        raise HTTPException(status_code=502, detail=f"解析到期日失敗: {type(exc).__name__}") from exc


def _execute_analysis_job(job_id: str, ticker: str, expiration: Optional[str], use_ibkr: bool) -> None:
    job_dir = REPO_ROOT / "output" / "web_v3_jobs"
    job_dir.mkdir(parents=True, exist_ok=True)
    out_json = job_dir / f"{job_id}.json"
    job_cid = _next_client_id()
    paper_host, paper_port = _resolve_ibkr_paper_target()
    cmd = [
        sys.executable,
        "scripts/run_web_v3_analysis.py",
        "--ticker", ticker,
        "--ibkr-host", paper_host,
        "--ibkr-port", str(paper_port),
        "--ibkr-client-id", str(job_cid),
        "--output-json", str(out_json),
    ]
    if expiration:
        cmd.extend(["--expiration", expiration])
    if use_ibkr:
        cmd.append("--use-ibkr")

    with _ANALYSIS_SEMAPHORE:
        with _JOBS_LOCK:
            job_entry = _ANALYSIS_JOBS.get(job_id)
            if job_entry is None:
                return
            job_entry["status"] = "running"
            job_entry["started_at"] = datetime.now(timezone.utc).isoformat(timespec="seconds")

        try:
            proc = subprocess.run(cmd, cwd=str(REPO_ROOT), capture_output=True, text=True, timeout=240, check=False)
            result = _read_json_if_exists(out_json)
            with _JOBS_LOCK:
                job_entry = _ANALYSIS_JOBS.get(job_id)
                if job_entry is None:
                    return
                job_entry["finished_at"] = datetime.now(timezone.utc).isoformat(timespec="seconds")
                job_entry["returncode"] = proc.returncode
                if result is not None:
                    job_entry["result"] = result
                    job_entry["status"] = "completed" if proc.returncode == 0 else "error"
                    if proc.returncode != 0:
                        job_entry["error"] = result.get("message") or "分析執行失敗"
                else:
                    job_entry["status"] = "error"
                    job_entry["error"] = (proc.stderr or proc.stdout or "未知錯誤").strip()[-400:]
        except Exception as exc:
            with _JOBS_LOCK:
                job_entry = _ANALYSIS_JOBS.get(job_id)
                if job_entry is None:
                    return
                job_entry["status"] = "error"
                job_entry["error"] = f"{type(exc).__name__}: {exc}"
                job_entry["finished_at"] = datetime.now(timezone.utc).isoformat(timespec="seconds")


@app.post("/api/analyze/run")
def api_analyze_run(payload: AutoAnalyzeRequest):
    symbol = payload.ticker.strip().upper()
    if not _TICKER_RE.match(symbol):
        raise HTTPException(status_code=400, detail="股票代碼格式無效")
    exp = payload.expiration.strip() if payload.expiration else None
    if exp and not _EXPIRY_RE.match(exp):
        raise HTTPException(status_code=400, detail="到期日格式須為 YYYY-MM-DD")

    job_id = uuid.uuid4().hex[:12]
    with _JOBS_LOCK:
        # H-05: Evict ONLY terminal (completed/error) jobs; never evict queued/running jobs (return 429 instead).
        while len(_ANALYSIS_JOBS) >= _MAX_ANALYSIS_JOBS:
            oldest_terminal = next(
                (k for k, v in _ANALYSIS_JOBS.items() if v.get("status") in {"completed", "error"}),
                None,
            )
            if oldest_terminal is None:
                raise HTTPException(
                    status_code=429,
                    detail="分析佇列已滿（活動任務達上限），請稍後再試",
                )
            _ANALYSIS_JOBS.pop(oldest_terminal, None)
        _ANALYSIS_JOBS[job_id] = {
            "job_id": job_id,
            "ticker": symbol,
            "expiration": exp,
            "use_ibkr": bool(payload.use_ibkr),
            "status": "queued",
            "created_at": datetime.now(timezone.utc).isoformat(timespec="seconds"),
            "result": None,
            "error": None,
        }
    worker = threading.Thread(
        target=_execute_analysis_job,
        args=(job_id, symbol, exp, bool(payload.use_ibkr)),
        daemon=True,
    )
    worker.start()
    return {"job_id": job_id, "status": "queued", "ticker": symbol, "expiration": exp}


@app.get("/api/analyze/status/{job_id}")
def api_analyze_status(job_id: str):
    if not re.fullmatch(r"[a-f0-9]{12}", job_id):
        raise HTTPException(status_code=400, detail="無效的任務 ID")
    with _JOBS_LOCK:
        job = _ANALYSIS_JOBS.get(job_id)
        if not job:
            raise HTTPException(status_code=404, detail="找不到該分析任務")
        return dict(job)
