from __future__ import annotations

from pathlib import Path

import click

from .reader import InputValidationError, generate_template, read_input
from .solver import solve
from .writer import write_schedule


@click.group()
def main():
    """Dianome - Music school recital scheduler."""


@main.command()
@click.argument("output_file", type=click.Path())
@click.option(
    "--from-roster", "-r",
    type=click.Path(exists=True),
    default=None,
    help="Path to a roster CSV to pre-fill student data.",
)
def template(output_file: str, from_roster: str | None):
    """Generate a blank input template workbook."""
    roster_path = Path(from_roster) if from_roster else None
    output_path = Path(output_file)
    generate_template(output_path, roster_path)
    click.echo(f"Template written to {output_path}")
    if roster_path:
        click.echo(f"Pre-filled with roster data from {roster_path}")
    click.echo("Fill in the pieces, duration_min, accompanist, and room/settings sheets, then run 'dianome schedule'.")


@main.command()
@click.argument("input_file", type=click.Path(exists=True))
@click.option(
    "--output", "-o",
    type=click.Path(),
    default=None,
    help="Output Excel path (default: <input>_schedule.xlsx).",
)
@click.option(
    "--time-limit", "-t",
    type=int,
    default=None,
    help="Override solver time limit in seconds.",
)
@click.option("--verbose", "-v", is_flag=True, help="Print solver progress.")
def schedule(input_file: str, output: str | None, time_limit: int | None, verbose: bool):
    """Generate an optimized recital schedule from INPUT_FILE."""
    input_path = Path(input_file)
    if output:
        output_path = Path(output)
    else:
        output_path = input_path.with_name(input_path.stem + "_schedule.xlsx")

    click.echo(f"Reading input from {input_path}...")
    try:
        data = read_input(input_path)
    except InputValidationError as e:
        click.echo(f"Input validation failed:\n{e}", err=True)
        raise SystemExit(1)

    click.echo(f"  {len(data.performances)} performances, {len(data.rooms)} rooms, {len(data.families)} families")

    if time_limit is not None:
        data.settings.max_solver_time_sec = time_limit

    if not verbose:
        data.settings.max_solver_time_sec = data.settings.max_solver_time_sec  # keep as-is

    click.echo("Solving...")
    result = solve(data)

    if not result.entries:
        click.echo(f"No schedule produced. Status: {result.solver_status}", err=True)
        for w in result.warnings:
            click.echo(f"  {w}", err=True)
        raise SystemExit(1)

    click.echo(f"Writing schedule to {output_path}...")
    write_schedule(result, output_path)

    click.echo(f"\nDone! Status: {result.solver_status}")
    for key, val in result.stats.items():
        click.echo(f"  {key}: {val}")
    if result.warnings:
        click.echo(f"\nWarnings ({len(result.warnings)}):")
        for w in result.warnings:
            click.echo(f"  - {w}")


if __name__ == "__main__":
    main()
