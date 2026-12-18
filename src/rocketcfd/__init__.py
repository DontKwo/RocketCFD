"""RocketCFD public application entrypoint."""
from __future__ import annotations


def main(argv: list[str] | None = None) -> int:  # noqa: 21
    """Launch the RocketCFD WebView Studio or self-test probe."""
    from rocketcfd.gui.web_app import launch_cli  # noqa: 13 (lazy CLI import avoids eager heavy dependency load)

    return launch_cli(argv)
