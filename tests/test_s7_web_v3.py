import re
from pathlib import Path

from fastapi.testclient import TestClient

from web_v3.app import app


def test_s7_index_security_headers_and_csp_nonce():
    client = TestClient(app)
    resp = client.get("/")
    assert resp.status_code == 200
    assert resp.headers["x-content-type-options"] == "nosniff"
    assert resp.headers["x-frame-options"] == "DENY"
    assert resp.headers["cross-origin-resource-policy"] == "same-origin"
    csp = resp.headers["content-security-policy"]
    assert "require-trusted-types-for 'script'" in csp
    assert "object-src 'none'" in csp
    assert "frame-ancestors 'none'" in csp
    match = re.search(r"'nonce-([^']+)'", csp)
    assert match is not None
    nonce = match.group(1)
    assert f'<script nonce="{nonce}" src="/static/app.js"></script>' in resp.text
    assert '<meta name="color-scheme" content="light dark">' in resp.text
    # Ensure a fresh nonce is generated per request
    resp2 = client.get("/")
    assert resp2.headers["content-security-policy"] != csp


def test_s7_fetch_metadata_blocks_cross_site_api_post():
    client = TestClient(app)
    resp = client.post(
        "/api/tools/environment",
        json={"trend": "bullish"},
        headers={"Sec-Fetch-Site": "cross-site", "Sec-Fetch-Mode": "cors", "Sec-Fetch-Dest": "empty"},
    )
    assert resp.status_code == 403


def test_s7_overview_weights_archive_and_read_only():
    client = TestClient(app)
    ov = client.get("/api/overview")
    assert ov.status_code == 200
    body = ov.json()
    assert body["mode"] == "read_only"
    assert body["order_placement_enabled"] is False
    assert body["active_weights_version"] == "v1"
    assert body["followup_log_count"] >= 18

    wt = client.get("/api/weights")
    assert wt.status_code == 200
    assert any(c["filename"] == "scoring_weights_v1.json" for c in wt.json()["configs"])

    arc = client.get("/api/archive")
    assert arc.status_code == 200
    assert arc.json()["calibration"]["calibration_verdict"] == "not_calibrated"


def test_s7_live_calculation_endpoints():
    client = TestClient(app)
    r1 = client.post("/api/tools/range-anchor", json={
        "stock_price": 100.0, "implied_volatility_pct": 30.0,
        "days_to_expiration": 365, "target_price": 110.0,
    })
    assert r1.status_code == 200
    assert "68%" in r1.json()["ranges"]["results"]
    assert r1.json()["target_anchor"]["within_68_pct"] is True

    r2 = client.post("/api/tools/tp-sl-translate", json={
        "strike": 100.0, "option_type": "call", "strategy_type": "long_call",
        "entry_premium": 4.5, "remaining_days_at_exit": 20,
        "implied_volatility_pct": 30.0,
        "underlying_target_price": 112.0, "underlying_stop_price": 94.0,
    })
    assert r2.status_code == 200
    assert r2.json()["status"] == "available"
    assert r2.json()["take_profit"]["pnl_per_contract"] > 0
    assert r2.json()["stop_loss"]["pnl_per_contract"] < 0

    r3 = client.post("/api/tools/environment", json={
        "fundamental_health_score": 78.0, "trend": "bullish",
        "momentum_score": 70.0, "iv_hv_ratio": 1.3, "iv_rank": 60.0, "days_to_event": 5,
    })
    assert r3.status_code == 200
    assert r3.json()["posture"] == "bullish_short_premium"
    assert r3.json()["components"]["event_risk"] == "elevated"


def test_s7_frontend_has_no_dangerous_dom_sinks():
    js_path = Path(__file__).resolve().parents[1] / "web_v3" / "static" / "app.js"
    js_src = js_path.read_text(encoding="utf-8")
    for sink in ("innerHTML", "outerHTML", "document.write", "eval("):
        assert sink not in js_src


def test_s7_auto_analyze_console_and_validation():
    import subprocess, sys
    client = TestClient(app)
    html = client.get("/").text
    assert 'id="tab-auto" aria-selected="true"' in html
    assert 'id="form-auto-analyze"' in html
    assert 'id="btn-load-expiries"' in html

    assert client.get("/api/analyze/expirations", params={"ticker": "BAD TICKER!"}).status_code == 400
    assert client.post("/api/analyze/run", json={"ticker": "BAD!"}).status_code == 400
    assert client.post("/api/analyze/run", json={"ticker": "AAPL", "expiration": "not-a-date"}).status_code == 400
    assert client.get("/api/analyze/status/not-hex").status_code == 400
    assert client.get("/api/analyze/status/deadbeef1234").status_code == 404

    proc = subprocess.run(
        [sys.executable, "scripts/run_web_v3_analysis.py", "--help"],
        capture_output=True, text=True, timeout=10, check=False,
    )
    assert proc.returncode == 0
    assert "--ticker" in proc.stdout
