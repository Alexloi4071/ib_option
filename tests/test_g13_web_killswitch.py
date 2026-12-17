import subprocess
import sys
from pathlib import Path


def test_web_entries_refuse_to_start_by_default():
    root = Path(__file__).resolve().parents[1]
    for relative in ('web_layer/app.py', 'web_ui/web_app.py'):
        result = subprocess.run(
            [sys.executable, str(root / relative)],
            cwd=root,
            capture_output=True,
            text=True,
            encoding='utf-8',
            timeout=30,
        )
        assert result.returncode != 0
        assert 'disabled by default' in (result.stderr + result.stdout)


def test_web_sources_have_no_mock_recommendation_or_debug_bind():
    for relative in ('web_layer/app.py', 'web_ui/web_app.py'):
        text = (Path(__file__).resolve().parents[1] / relative).read_text(encoding='utf-8')
        assert 'MOCK_DATA' not in text
        assert '_generate_strategy_recommendations' not in text
        assert '0.0.0.0' not in text
        assert 'debug=True' not in text
