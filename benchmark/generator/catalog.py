from __future__ import annotations

import os

import yaml

from benchmark.generator.schema import Catalog, parse_catalog
from runtime import lang as L

GENERATOR_PATH = os.path.join(L.ROOT, "data", "eval", "generator.yaml")


def read(path: str = GENERATOR_PATH) -> Catalog:
    """Read and validate a generator data file."""
    with open(path, encoding="utf-8") as file:
        raw = yaml.safe_load(file)

    return parse_catalog(raw)