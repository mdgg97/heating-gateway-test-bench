"""Rückverfolgbarkeit: Testplan, FMEA und Testcode müssen zusammenpassen."""

import ast
import re
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
TEST_REF = re.compile(r"`(test_\w+)`")


def _test_functions() -> set[str]:
    names = set()
    for path in (ROOT / "tests").glob("test_*.py"):
        for node in ast.walk(ast.parse(path.read_text(encoding="utf-8"))):
            if isinstance(node, ast.FunctionDef) and node.name.startswith("test_"):
                names.add(node.name)
    return names


def test_every_test_is_in_testplan_and_vice_versa():
    documented = set(TEST_REF.findall((ROOT / "docs" / "testplan.md").read_text(encoding="utf-8")))
    actual = _test_functions()
    assert not actual - documented, f"nicht im Testplan: {sorted(actual - documented)}"
    assert not documented - actual, f"im Testplan, aber nicht vorhanden: {sorted(documented - actual)}"


def test_fmea_rpn_is_consistent_and_high_risks_are_tested():
    actual = _test_functions()
    rows = [line for line in (ROOT / "docs" / "fmea.md").read_text(encoding="utf-8").splitlines()
            if re.match(r"\| F\d+ ", line)]
    assert len(rows) >= 20
    for row in rows:
        cells = [c.strip() for c in row.strip("|").split("|")]
        fid, s, o, d, rpn, tests = cells[0], *map(int, cells[4:8]), cells[8]
        assert rpn == s * o * d, f"{fid}: RPZ {rpn} != {s}*{o}*{d}"
        refs = TEST_REF.findall(tests)
        assert set(refs) <= actual, f"{fid}: unbekannte Tests {set(refs) - actual}"
        if rpn >= 100 or s >= 9:
            assert refs or "nicht in SIL automatisierbar" in tests, f"{fid}: hohes Risiko ohne Test"
