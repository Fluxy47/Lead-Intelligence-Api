"""Prints and counts the results of the verify scripts."""

import sys

results: list[bool] = []


def check(name: str, passed: bool, detail: str = "") -> None:
    """Record and print one check."""
    results.append(passed)
    print(f"[{'PASS' if passed else 'FAIL'}] {name}{'  ->  ' + detail if detail else ''}")


def finish(message: str) -> None:
    """Print the total, and exit with an error if any check failed."""
    print(f"\n{sum(results)} of {len(results)} checks passed.")
    if not all(results):
        sys.exit("Something needs fixing. Paste this whole output into the chat.")
    print(message)
