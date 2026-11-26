"""Command-line interface. Thin: parse options, pick a backend, run, print, write the report."""

from __future__ import annotations

import webbrowser
from enum import StrEnum
from pathlib import Path

import typer
from rich.console import Console
from rich.table import Table

from clusterproof import __version__
from clusterproof.backends import BackendError, GpuBackend
from clusterproof.backends.fake import (
    FakeBackend,
    available_clusters,
    available_scenarios,
    load_cluster,
)
from clusterproof.backends.real import NvidiaSmiBackend, nvidia_smi_available
from clusterproof.models import ClusterReport, Status, Verdict
from clusterproof.profiles import load_profile
from clusterproof.report import headline, write_html
from clusterproof.runner import check_cluster

app = typer.Typer(
    help="Prove a GPU cluster is healthy before real work runs on it.", no_args_is_help=True
)
console = Console()
err = Console(stderr=True)

LOCAL_NODES = {"localhost", "127.0.0.1", "::1"}
STATUS_STYLE = {Status.CONFIRMED: "bold red", Status.LIKELY: "yellow", Status.OPEN: "dim"}
VERDICT_STYLE = {
    Verdict.PASS: "bold green",
    Verdict.REVIEW: "bold yellow",
    Verdict.FAIL: "bold red",
}


class BackendChoice(StrEnum):
    AUTO = "auto"
    REAL = "real"
    FAKE = "fake"


def _version(value: bool) -> None:
    if value:
        console.print(f"clusterproof {__version__}")
        raise typer.Exit()


@app.callback()
def main(
    version: bool = typer.Option(
        False, "--version", callback=_version, is_eager=True, help="Show the version and exit."
    ),
) -> None:
    """ClusterProof checks GPU nodes against a hardware profile and writes a report."""


def _pick_backend(choice: BackendChoice, scenario: str) -> GpuBackend:
    if choice is BackendChoice.REAL or (choice is BackendChoice.AUTO and nvidia_smi_available()):
        return NvidiaSmiBackend()
    if choice is BackendChoice.AUTO:
        err.print("[yellow]nvidia-smi not found: using the fake backend with simulated data.[/]")
    return FakeBackend(scenario)


def _print_summary(report: ClusterReport, path: Path | None) -> None:
    sim = " [yellow](simulated)[/]" if report.simulated else ""
    nodes = f"{len(report.nodes)} nodes · " if len(report.nodes) > 1 else ""
    console.print(
        f"\n[bold]{report.name}[/]{sim} · {nodes}{report.gpu_count} GPUs · profile {report.profile}"
    )
    console.print(
        f"[{VERDICT_STYLE[report.verdict]}]{report.verdict.value.upper()}[/]  {headline(report)}\n"
    )
    if len(report.nodes) > 1:
        nodes_table = Table(show_header=True, header_style="bold", box=None, pad_edge=False)
        for col in ("Node", "GPUs", "Verdict", "Confirmed", "Likely", "Open"):
            nodes_table.add_column(col)
        for n in report.nodes:
            nodes_table.add_row(
                n.node,
                str(len(n.gpus)),
                f"[{VERDICT_STYLE[n.verdict]}]{n.verdict.value}[/]",
                str(n.count(Status.CONFIRMED)),
                str(n.count(Status.LIKELY)),
                str(n.count(Status.OPEN)),
            )
        console.print(nodes_table)
        console.print()
    if report.findings:
        table = Table(show_header=True, header_style="bold", box=None, pad_edge=False)
        table.add_column("Status")
        if len(report.nodes) > 1:
            table.add_column("Node")
        table.add_column("Finding")
        table.add_column("Next step", overflow="fold")
        for f in report.sorted_findings():
            cells = [f"[{STATUS_STYLE[f.status]}]{f.status.value}[/]"]
            if len(report.nodes) > 1:
                cells.append(f.node)
            table.add_row(*cells, f.title, f.next_step)
        console.print(table)
    if path:
        console.print(f"\nReport: [link=file://{path.resolve()}]{path}[/link]")


@app.command()
def check(
    node: str = typer.Option(
        "localhost", "--node", "-n", help="Node to check. Only localhost for now."
    ),
    cluster: str | None = typer.Option(
        None,
        "--cluster",
        "-c",
        help=f"Check a simulated cluster instead of one node: {', '.join(available_clusters())}.",
    ),
    backend: BackendChoice = typer.Option(
        BackendChoice.AUTO,
        "--backend",
        "-b",
        help="Where GPU data comes from. auto = real nvidia-smi if installed, otherwise fake.",
    ),
    scenario: str = typer.Option(
        "healthy",
        "--scenario",
        "-s",
        help=f"Fake backend scenario for a single node: {', '.join(available_scenarios())}.",
    ),
    profile: str = typer.Option(
        "h100-sxm-8", "--profile", "-p", help="Hardware profile to check against."
    ),
    out: Path = typer.Option(Path("reports"), "--out", "-o", help="Folder for the HTML report."),
    open_report: bool = typer.Option(
        True, "--open/--no-open", help="Open the report in the browser."
    ),
    json_out: bool = typer.Option(False, "--json", help="Print the full result as JSON instead."),
) -> None:
    """Check GPUs and write an HTML report. Exits 1 if anything is confirmed broken."""
    try:
        prof = load_profile(profile)
        if cluster is not None:
            if backend is BackendChoice.REAL:
                err.print(
                    "[red]Real multi-node runs need the SSH dispatcher, which isn't built yet. "
                    "Use --backend fake with --cluster.[/]"
                )
                raise typer.Exit(2)
            fake = load_cluster(cluster)
            report = check_cluster(list(fake.backends()), prof, name=fake.name)
        else:
            if node not in LOCAL_NODES:
                err.print(
                    f"[red]Remote nodes are not supported yet ('{node}'). Use --node localhost.[/]"
                )
                raise typer.Exit(2)
            report = check_cluster([(node, _pick_backend(backend, scenario))], prof)
    except (BackendError, ValueError) as e:
        err.print(f"[red]{e}[/]")
        raise typer.Exit(2) from e

    if json_out:
        print(report.model_dump_json(indent=2))
    else:
        path = write_html(report, out)
        _print_summary(report, path)
        if open_report:
            webbrowser.open(path.resolve().as_uri())

    if report.verdict is Verdict.FAIL:
        raise typer.Exit(1)
