from __future__ import annotations

import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "tournament"))
import dashboard_page

TOKENS = [
    "TITLE", "EYEBROW", "H1", "SUB", "HEADER_TAIL", "BANNER", "SEC01",
    "CRITERIA", "RESULTS", "VERDICT", "ANALYSIS", "INPUTS", "NOTES",
    "FOOTER", "SCRIPT_OPEN",
]


def _stage_dir(tmp_path: Path, blocks: dict[str, str], script: str = "const DATA = __DATA__;") -> Path:
    fragments = "\n".join(f"<!--{k}-->{v}<!--/{k}-->" for k, v in blocks.items())
    (tmp_path / "page.html").write_text(fragments + "\n", encoding="utf-8")
    (tmp_path / "page.js").write_text(script, encoding="utf-8")
    return tmp_path


def _full_blocks() -> dict[str, str]:
    return {k: f"<{k}>" for k in TOKENS}


def test_parse_fragments_handles_digits_in_names() -> None:
    text = "<!--H1-->שלום<!--/H1-->\n<!--SEC01-->גוף<!--/SEC01-->"
    assert dashboard_page.parse_fragments(text) == {"H1": "שלום", "SEC01": "גוף"}


def test_render_page_fills_shell_assets_and_data(tmp_path: Path) -> None:
    stage = _stage_dir(tmp_path, _full_blocks())
    page = dashboard_page.render_page(stage, '{"x":"<b>"}', {"__GATE_TEST__": "7"})
    tour = Path(__file__).resolve().parents[1] / "tournament"
    assert (tour / "dashboard.css").read_text(encoding="utf-8")[:200] in page
    assert "function initCandMatrix" in page  # shared PAGE_JS by default
    assert '{"x":"\\u003cb>"}' in page  # DATA escaped like the builders always did
    assert "__TITLE__" not in page and "__DATA__" not in page
    assert "<TITLE>" in page


def test_render_page_page_js_opt_out(tmp_path: Path) -> None:
    blocks = _full_blocks()
    blocks["PAGE_JS"] = ""
    # __GATE_TEST__ is not a shell token; include it in a fragment instead.
    blocks["TITLE"] = "__GATE_TEST__"
    stage = _stage_dir(tmp_path, blocks)
    page = dashboard_page.render_page(stage, "{}", {"__GATE_TEST__": "7"})
    assert "function initCandMatrix" not in page
    assert "<title>7</title>" in page


def test_render_page_missing_fragment_raises(tmp_path: Path) -> None:
    blocks = _full_blocks()
    del blocks["RESULTS"]
    stage = _stage_dir(tmp_path, blocks)
    with pytest.raises(ValueError, match="__RESULTS__"):
        dashboard_page.render_page(stage, "{}")
