"""Standalone Argus engine CLI."""

import typer

cli = typer.Typer(add_completion=False)


@cli.callback()
def root() -> None:
    """Inspect the standalone analysis engine."""


@cli.command()
def status() -> None:
    """Report the current scaffold status."""
    typer.echo("Argus engine scaffold available.")


if __name__ == "__main__":
    cli()
