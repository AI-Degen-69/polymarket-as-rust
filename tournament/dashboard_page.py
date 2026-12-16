"""One page module for every stage dashboard (architecture review C5).

The page structure lives once in dashboard-page.html (the shell). Everything
stage-specific lives in the stage dashboard folder as configuration:

- page.html: copy blocks between <!--TOKEN--> markers (title, hero, criteria,
  results head, analysis, inputs, notes, footer). The markers name the shell
  token they fill, for example <!--TITLE-->...<!--/TITLE--> fills __TITLE__.
- page.js: the stage script (KPIs, verdict logic, section 04 charts). It may
  contain the __DATA__ token, replaced last like the shared assets.

Builders assemble the DATA payload (rows, meta, gates) and call render_page.
A new stage writes page.html + page.js and a builder; it does not copy a
template. See tournament/dashboard-standard.md section 8.
"""
import pathlib
import re

_FRAGMENT = re.compile(r"<!--([A-Z0-9_]+)-->(.*?)<!--/\1-->", re.DOTALL)
_TOKENS = (
    "__TITLE__", "__EYEBROW__", "__H1__", "__SUB__", "__HEADER_TAIL__",
    "__BANNER__", "__SEC01__", "__CRITERIA__", "__RESULTS__", "__VERDICT__",
    "__ANALYSIS__", "__INPUTS__", "__NOTES__", "__FOOTER__", "__SCRIPT_OPEN__",
    "__STAGE_SCRIPT__", "__PAGE_JS__", "__SHARED_CSS__", "__CHARTS_JS__",
    "__TABLE_SORT__", "__DATA__",
)


def parse_fragments(text):
    """Return {TOKEN_NAME: block} from a stage page.html file."""
    return {name: body for name, body in _FRAGMENT.findall(text)}


def render_page(stage_dir, data_js, extra_tokens=None):
    """Render one stage page: shell + stage fragments + shared assets + DATA.

    extra_tokens maps additional __TOKEN__ strings to values, applied after
    the standard substitutions (Stage 6 gate thresholds use this).
    """
    stage_dir = pathlib.Path(stage_dir)
    tournament = pathlib.Path(__file__).resolve().parent
    page = (tournament / "dashboard-page.html").read_text(encoding="utf-8")
    fragments = parse_fragments((stage_dir / "page.html").read_text(encoding="utf-8"))
    fragments["STAGE_SCRIPT"] = (stage_dir / "page.js").read_text(encoding="utf-8")
    # Stages share dashboard-page.js unless their page.html opts out with an
    # empty PAGE_JS fragment (Stage 1, whose script is bespoke).
    fragments.setdefault("PAGE_JS", (tournament / "dashboard-page.js").read_text(encoding="utf-8"))
    for name, text in fragments.items():
        page = page.replace(f"__{name}__", text)
    page = (
        page.replace("__SHARED_CSS__", (tournament / "dashboard.css").read_text(encoding="utf-8"))
        .replace("__CHARTS_JS__", (tournament / "dashboard-charts.js").read_text(encoding="utf-8"))
        .replace("__TABLE_SORT__", (tournament / "dashboard-table-sort.js").read_text(encoding="utf-8"))
        .replace("__DATA__", data_js.replace("<", "\\u003c"))
    )
    if extra_tokens:
        for token, value in extra_tokens.items():
            page = page.replace(token, value)
    leftover = [token for token in _TOKENS if token in page]
    if leftover:
        raise ValueError(f"unfilled page token(s) for {stage_dir}: {leftover}")
    return page
