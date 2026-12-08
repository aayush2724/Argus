"""Independent worker entry point for the M0 scaffold."""

import argparse


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--check", action="store_true", help="Check the entry point without claiming work."
    )
    args = parser.parse_args()
    if not args.check:
        parser.error("Job processing requires the M4 durable worker.")
    print("Argus worker entry point available.")


if __name__ == "__main__":
    main()
