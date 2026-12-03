"""Offline file acceptance for the first release slice (#100) runs in CI."""

import importlib.util
import json
import sys
from pathlib import Path

import pytest

pytest.importorskip("pptx")
pytest.importorskip("docx")
pytest.importorskip("reportlab")

SCRIPT = Path(__file__).resolve().parents[1] / "docs/verification/issue-100/artifacts.py"


def harness():
    spec = importlib.util.spec_from_file_location("issue_100_artifacts", SCRIPT)
    module = importlib.util.module_from_spec(spec)
    sys.modules[spec.name] = module
    spec.loader.exec_module(module)
    return module


async def test_every_report_file_opens_and_agrees_with_report_json(tmp_path):
    output = tmp_path / "acceptance"
    results = await harness().accept(output)
    assert json.loads((output / "acceptance.json").read_text()) == results
    for language in ("tr", "en"):
        files = results[language]["files"]
        deck, brief, pdf = files["report.pptx"], files["report.docx"], files["report.pdf"]
        assert deck["slides"] == 6 and deck["table_rows"] == 5 and deck["minimum_font_pt"] >= 12
        assert all(chart["embedded_data"] for chart in deck["native_charts"])
        assert brief["header_rows_repeat"] and brief["official_links"] >= 1
        assert pdf["searchable_values"] and pdf["pages"] >= 1
