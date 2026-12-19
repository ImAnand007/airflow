import os
from collections.abc import Mapping

PREFIX = "FREEFALL_"
LEGACY_PREFIX = "CHE_"


def variable(name: str, environ: Mapping[str, str] | None = None) -> str | None:
    """The value of `FREEFALL_<name>`, else of the older `CHE_<name>`, else None.

    The new name wins whenever it is set, even to an empty value, as in the Mac client.

    Args:
        name: The variable's name without its prefix, such as `"BRAIN"`.
        environ: The variables to read; the process environment when None.
    """
    variables = os.environ if environ is None else environ
    if PREFIX + name in variables:
        return variables[PREFIX + name]

    return variables.get(LEGACY_PREFIX + name)
