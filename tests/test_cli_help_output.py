from pathlib import Path
import subprocess
import sys


ROOT = Path(__file__).resolve().parents[1]


def test_cli_help_output_is_clean():
    result = subprocess.run(
        [sys.executable, 'main.py', '--help'],
        cwd=ROOT,
        capture_output=True,
        text=True,
        encoding='utf-8',
    )

    assert result.returncode == 0

    text = result.stdout
    assert text.startswith('usage: main.py')
    assert '[OK]' not in text
    assert 'NumExpr defaulting' not in text
    assert '美股期權分析系統' in text
    assert 'Live Trading via IB Gateway' in text
    assert '127.0.0.1:4001' in text
    assert '127.0.0.1:4002' in text


def test_help_snapshot_is_utf8_and_matches_current_cli_shape():
    help_text = (ROOT / 'help.txt').read_text(encoding='utf-8')

    assert help_text.startswith('usage: main.py')
    assert '[OK]' not in help_text
    assert 'NumExpr defaulting' not in help_text
    assert '美股期權分析系統' in help_text
    assert 'Live Trading via IB Gateway' in help_text
    assert 'Paper Trading via IB Gateway' in help_text
