from __future__ import annotations

import ast
import importlib
import py_compile
import re
import sys
from pathlib import Path
from typing import List, Tuple

ROOT = Path(__file__).resolve().parents[1]
MAIN_FILE = ROOT / 'main.py'
CALC_DIR = ROOT / 'calculation_layer'


def collect_main_imports() -> List[str]:
    tree = ast.parse(MAIN_FILE.read_text(encoding='utf-8'), filename=str(MAIN_FILE))
    modules = []
    for node in ast.walk(tree):
        if isinstance(node, ast.ImportFrom) and node.module:
            if node.module.startswith(('calculation_layer.', 'output_layer.', 'data_layer.', 'utils.')):
                modules.append(node.module)
    return sorted(set(modules))


def scan_duplicate_module_numbers() -> List[Tuple[int, List[str]]]:
    mapping = {}
    for path in CALC_DIR.glob('module*.py'):
        match = re.match(r'module(\\d+)_', path.name)
        if not match:
            continue
        mapping.setdefault(int(match.group(1)), []).append(path.name)
    duplicates = [(num, sorted(files)) for num, files in sorted(mapping.items()) if len(files) > 1]
    return duplicates


def compile_modules(module_names: List[str]) -> List[str]:
    failures = []
    for module_name in module_names:
        file_path = ROOT / Path(*module_name.split('.')).with_suffix('.py')
        try:
            py_compile.compile(str(file_path), doraise=True)
        except Exception as exc:
            failures.append(f'compile failed: {module_name} -> {exc}')
    return failures


def import_modules(module_names: List[str]) -> List[str]:
    failures = []
    sys.path.insert(0, str(ROOT))
    for module_name in module_names:
        try:
            importlib.import_module(module_name)
        except Exception as exc:
            failures.append(f'import failed: {module_name} -> {exc}')
    return failures


def main() -> int:
    module_names = collect_main_imports()
    duplicates = scan_duplicate_module_numbers()
    compile_failures = compile_modules(module_names)
    import_failures = import_modules(module_names)

    print(f'main imports checked: {len(module_names)}')
    print(f'duplicate numbered modules: {len(duplicates)}')
    for num, files in duplicates:
        print(f'  duplicate module{num}: {files}')

    if compile_failures:
        print('compile failures:')
        for item in compile_failures:
            print(f'  {item}')

    if import_failures:
        print('import failures:')
        for item in import_failures:
            print(f'  {item}')

    if duplicates or compile_failures or import_failures:
        return 1

    print('main pipeline health check passed')
    return 0


if __name__ == '__main__':
    raise SystemExit(main())
