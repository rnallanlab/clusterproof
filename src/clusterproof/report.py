"""HTML report: one self-contained file a person can open, read in a minute and forward."""

from __future__ import annotations

import re
from pathlib import Path

from jinja2 import Environment, PackageLoader, select_autoescape
from markupsafe import Markup, escape

from clusterproof import __version__
from clusterproof.models import ClusterReport, Status

_env = Environment(
    loader=PackageLoader("clusterproof", "templates"),
    autoescape=select_autoescape(["html", "j2"]),
    trim_blocks=True,
    lstrip_blocks=True,
)


def codeify(text: str) -> Markup:
    """Escape text, then turn `backtick spans` into <code> elements."""
    return Markup(re.sub(r"`([^`]+)`", r"<code>\1</code>", str(escape(text))))


_env.filters["codeify"] = codeify


def render_html(report: ClusterReport) -> str:
    template = _env.get_template("report.html.j2")
    return template.render(
        r=report,
        Status=Status,
        version=__version__,
        headline=headline(report),
    )


def _plural(n: int, word: str) -> str:
    return f"{n} {word}" if n == 1 else f"{n} {word}s"


def headline(report: ClusterReport) -> str:
    confirmed = report.count(Status.CONFIRMED)
    total = len(report.nodes)
    if confirmed:
        where = ""
        if total > 1:
            bad = len({f.node for f in report.findings if f.status is Status.CONFIRMED})
            where = f" on {bad} of {total} nodes"
        return (
            f"Not ready: {_plural(confirmed, 'confirmed problem')}{where} must be fixed "
            "before real work runs."
        )
    if report.findings:
        return "Usable, but review the findings below before trusting it with real work."
    on_nodes = f" on {total} nodes" if total > 1 else ""
    return f"Ready: all {report.gpu_count} GPUs{on_nodes} passed every check."


def write_html(report: ClusterReport, out_dir: Path) -> Path:
    out_dir.mkdir(parents=True, exist_ok=True)
    stamp = report.started_at.strftime("%Y%m%d-%H%M%S")
    safe_name = "".join(c if c.isalnum() or c in "-." else "_" for c in report.name)
    path = out_dir / f"clusterproof-{safe_name}-{stamp}.html"
    path.write_text(render_html(report), encoding="utf-8")
    return path
