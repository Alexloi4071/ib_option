from __future__ import annotations

import ast
import os
import re
import subprocess
import sys
from pathlib import Path

from output_layer.csv_exporter import CSVExporter
from output_layer.report_generator import ReportGenerator


REPOSITORY_ROOT = Path(__file__).resolve().parents[1]


def test_environment_example_covers_runtime_and_optional_secret_settings():
    content = (REPOSITORY_ROOT / ".env.example").read_text(encoding="utf-8")
    configured_names = {
        line.split("=", 1)[0]
        for line in content.splitlines()
        if line.strip() and not line.lstrip().startswith("#") and "=" in line
    }
    required_names = {
        "FINNHUB_API_KEY",
        "FRED_API_KEY",
        "ALPHA_VANTAGE_API_KEY",
        "MASSIVE_API_KEY",
        "RAPIDAPI_KEY",
        "RAPIDAPI_HOST",
        "RAPIDAPI_ENABLED",
        "RAPIDAPI_MONTHLY_LIMIT",
        "NVIDIA_API_KEY",
        "NVIDIA_MODEL",
        "WOLFRAM_APP_ID",
        "SUPABASE_URL",
        "SUPABASE_KEY",
        "IBKR_ENABLED",
        "IBKR_HOST",
        "IBKR_PORT_PAPER",
        "IBKR_PORT_LIVE",
        "IBKR_CLIENT_ID",
        "IBKR_ACCOUNT_ID",
        "IBKR_TICK_TAG_CATEGORIES",
        "IBKR_GREEKS_TIMEOUT",
        "IBKR_GREEKS_STABILIZATION",
        "IBKR_REJECT_OUTSIDE_RTH",
        "IBKR_IV_SPIKE_THRESHOLD",
        "IBKR_PRICE_MISMATCH_THRESHOLD",
        "RUN_IBKR_INTEGRATION_TESTS",
        "IBKR_SMOKE_MODE",
        "IBKR_SMOKE_HOST",
        "IBKR_SMOKE_PORT",
        "IBKR_SMOKE_CLIENT_ID",
        "OPTION_WEB_ENABLE",
        "MAX_REALTIME_AGE_SECONDS",
        "REQUIRE_SOURCE_TIMESTAMP_FOR_EXTERNAL_QUOTES",
        "ENABLE_FINVIZ",
        "ENABLE_ENHANCED_FINVIZ",
        "FINVIZ_CACHE_DIR",
        "TECHNICAL_INTRADAY_RESOLUTION",
        "PHASE8_INTRADAY_BAR_SIZE",
        "PHASE8_INTRADAY_FALLBACK_BAR_SIZES",
        "PHASE8_INTRADAY_DURATION",
        "PHASE8_ORB_MINUTES",
        "DEBUG",
        "REQUEST_DELAY",
        "MAX_RETRIES",
        "RETRY_DELAY",
        "MAX_API_FAILURE_RECORDS",
        "API_FAILURE_RETENTION_HOURS",
        "CACHE_DURATION_STOCK_INFO",
        "CACHE_DURATION_OPTION_CHAIN",
        "CACHE_DURATION_HISTORICAL",
        "CACHE_DURATION_EARNINGS",
        "CACHE_DURATION_DIVIDEND",
        "CACHE_DURATION_VIX",
        "CACHE_DURATION_RISK_FREE_RATE",
        "CACHE_DURATION_FUNDAMENTALS",
    }

    settings_tree = ast.parse(
        (REPOSITORY_ROOT / "config" / "settings.py").read_text(encoding="utf-8")
    )
    settings_environment_names = {
        node.args[0].value
        for node in ast.walk(settings_tree)
        if isinstance(node, ast.Call)
        and isinstance(node.func, ast.Attribute)
        and node.func.attr == "getenv"
        and node.args
        and isinstance(node.args[0], ast.Constant)
        and isinstance(node.args[0].value, str)
    }

    assert required_names <= configured_names
    assert settings_environment_names <= configured_names
    assert not any("your_" in value.lower() and "_key" in name.lower()
                   for name, value in (line.split("=", 1) for line in content.splitlines()
                                       if line.strip() and not line.lstrip().startswith("#") and "=" in line))
    assert ".env" in (REPOSITORY_ROOT / ".gitignore").read_text(encoding="utf-8")


def test_help_snapshot_matches_current_cli_and_is_utf8_without_bom():
    environment = dict(os.environ)
    environment["IBKR_ENABLED"] = "False"
    environment["RUN_IBKR_INTEGRATION_TESTS"] = "0"
    result = subprocess.run(
        [sys.executable, "main.py", "--help"],
        cwd=REPOSITORY_ROOT,
        capture_output=True,
        text=True,
        encoding="utf-8",
        env=environment,
        check=True,
    )
    help_bytes = (REPOSITORY_ROOT / "help.txt").read_bytes()

    assert not help_bytes.startswith(b"\xef\xbb\xbf")
    assert help_bytes.decode("utf-8") == result.stdout
    assert "--paper" in result.stdout
    assert "--live" in result.stdout


def test_report_generator_writes_utf8_without_bom(tmp_path):
    artifacts = ReportGenerator(output_dir=tmp_path).generate(
        "AAPL", "2026-12-17", {}, {}, timestamp="20261217_120000"
    )

    text_path = Path(artifacts["text_file"])
    json_path = Path(artifacts["json_file"])
    for path in (text_path, json_path):
        content = path.read_bytes()
        assert not content.startswith(b"\xef\xbb\xbf")
        content.decode("utf-8")


def test_csv_export_uses_utf8_without_bom(tmp_path):
    exporter = CSVExporter(output_dir=str(tmp_path))

    assert exporter.export_results(
        [{"ticker": "NVDA", "comment": "期權分析"}], filename="greek.csv"
    )

    content = (tmp_path / "greek.csv").read_bytes()
    assert not content.startswith(b"\xef\xbb\xbf")
    assert "期權分析" in content.decode("utf-8")


def _sql_table_columns(schema: str, table_name: str) -> set[str]:
    match = re.search(
        rf"CREATE TABLE IF NOT EXISTS public\.{table_name} \((.*?)\n\);",
        schema,
        flags=re.DOTALL,
    )
    assert match is not None, table_name
    columns = set()
    for line in match.group(1).splitlines():
        stripped = line.strip().rstrip(",")
        if not stripped or stripped.startswith("CONSTRAINT "):
            continue
        columns.add(stripped.split(None, 1)[0])
    return columns


def test_supabase_schema_forces_rls_revokes_public_roles_and_has_guardrails():
    schema = (REPOSITORY_ROOT / "supabase_schema.sql").read_text(encoding="utf-8")

    for table in (
        "iv_surface_history",
        "module_run_log",
        "ibkr_scanner_alerts",
        "trade_decisions",
    ):
        assert f"ALTER TABLE public.{table} ENABLE ROW LEVEL SECURITY" in schema
        assert f"ALTER TABLE public.{table} FORCE ROW LEVEL SECURITY" in schema
    assert "FROM PUBLIC, anon, authenticated" in schema
    assert "GRANT INSERT ON TABLE" in schema
    assert "TO service_role" in schema
    assert "CREATE POLICY" not in schema
    assert "uq_iv_surface_identity" in schema
    assert "UNIQUE" in schema
    assert "LOCK TABLE public.iv_surface_history IN SHARE ROW EXCLUSIVE MODE" in schema
    assert "DROP INDEX IF EXISTS public.uq_iv_surface_identity" in schema
    assert schema.count("WHEN upper(option_type) IN ('C', 'CALL') THEN 'C'") == 2
    assert "ck_iv_surface_strike_positive" in schema
    assert "ck_iv_surface_iv_nonnegative" in schema
    assert "ck_iv_surface_delta_range" in schema
    assert "ck_trade_confidence_range" in schema
    assert "set_trade_decision_updated_at" in schema
    assert "CREATE TRIGGER trg_trade_decisions_updated_at" in schema


def test_database_client_payload_columns_exist_in_schema():
    schema = (REPOSITORY_ROOT / "supabase_schema.sql").read_text(encoding="utf-8")
    database_source = (REPOSITORY_ROOT / "data_layer" / "database_manager.py").read_text(encoding="utf-8")
    module = ast.parse(database_source)
    database_class = next(
        node for node in module.body
        if isinstance(node, ast.ClassDef) and node.name == "DatabaseManager"
    )
    field_node = next(
        node.value for node in database_class.body
        if isinstance(node, ast.Assign)
        and any(isinstance(target, ast.Name) and target.id == "TABLE_FIELDS" for target in node.targets)
    )
    table_fields = ast.literal_eval(field_node)

    for table, fields in table_fields.items():
        assert set(fields) <= _sql_table_columns(schema, table)


def test_greeks_reference_documents_local_units_and_does_not_call_delta_win_rate():
    reference = (REPOSITORY_ROOT / "docs" / "greeks_reference.md").read_text(encoding="utf-8")

    assert "實際/365" in reference
    assert "美元／IV 百分點" in reference
    assert "不是扣除權利金後的勝率" in reference
    assert "完整勝率" not in reference


def test_targeted_utf8_documents_decode_without_replacement_or_nul_characters():
    paths = (
        REPOSITORY_ROOT / "docs" / "DATA_SOURCES_AND_FRESHNESS.md",
        REPOSITORY_ROOT / "docs" / "FINNHUB_SETUP.md",
        REPOSITORY_ROOT / "docs" / "P1C_OFFLINE_AUDIT_2026-11-17.md",
        REPOSITORY_ROOT / "docs" / "book_option_knowledge_audit.md",
        REPOSITORY_ROOT / "docs" / "book_option_knowledge_audit.txt",
        REPOSITORY_ROOT / "help.txt",
    )

    for path in paths:
        text = path.read_text(encoding="utf-8")
        assert "\ufffd" not in text
        assert "\x00" not in text
        assert not path.read_bytes().startswith(b"\xef\xbb\xbf")

    knowledge_text = (REPOSITORY_ROOT / "docs" / "book_option_knowledge_audit.txt").read_text(encoding="utf-8")
    assert knowledge_text == (REPOSITORY_ROOT / "docs" / "book_option_knowledge_audit.md").read_text(encoding="utf-8")
    assert not re.search(r"^#{1,6} [?#�]", knowledge_text, flags=re.MULTILINE)


def test_current_output_layer_writers_do_not_emit_utf8_bom():
    source_files = (
        REPOSITORY_ROOT / "output_layer" / "report_generator.py",
        REPOSITORY_ROOT / "output_layer" / "csv_exporter.py",
        REPOSITORY_ROOT / "scripts" / "run_cross_ticker_rank_scan.py",
        REPOSITORY_ROOT / "scripts" / "revalue_saved_option_snapshot.py",
        REPOSITORY_ROOT / "scripts" / "validate_price_forecasts.py",
    )

    for path in source_files:
        tree = ast.parse(path.read_text(encoding="utf-8-sig"), filename=str(path))
        for node in ast.walk(tree):
            if not isinstance(node, ast.Call):
                continue
            function_name = (
                node.func.attr if isinstance(node.func, ast.Attribute)
                else node.func.id if isinstance(node.func, ast.Name)
                else ""
            )
            if function_name not in {"open", "write_text"}:
                continue
            if function_name == "open" and len(node.args) > 1:
                mode = node.args[1]
                if isinstance(mode, ast.Constant) and isinstance(mode.value, str) and "w" not in mode.value:
                    continue
            encoding = next(
                (keyword.value for keyword in node.keywords if keyword.arg == "encoding"),
                None,
            )
            assert not (
                isinstance(encoding, ast.Constant)
                and encoding.value == "utf-8-sig"
            ), f"UTF-8 BOM writer in {path}:{node.lineno}"


def test_pytest_discovery_skips_local_vendor_and_scratch_directories():
    config = (REPOSITORY_ROOT / "pytest.ini").read_text(encoding="utf-8")

    assert "testpaths = tests" in config
    norecursedirs = next(
        line.split("=", 1)[1]
        for line in config.splitlines()
        if line.startswith("norecursedirs =")
    )
    assert ".*" in norecursedirs
    assert "option" in norecursedirs
    assert "venv*" in norecursedirs
    assert "codex_tmp*" in norecursedirs
