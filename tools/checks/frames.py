from __future__ import annotations

import os
import sys

if not __package__:
    sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__)))))

from runtime.frames.measure import measure_all, render_table


def main() -> int:
    """Print the offline picture pipeline timings for the synthetic window sizes."""
    print(render_table(measure_all()))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
