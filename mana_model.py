#!/usr/bin/env python3
"""Entry point. The tool now lives in mtg_utils/; this file stays so that
commands keep their old spelling:

    python3 mana_model.py audit deck.txt --cache scry.json

`python -m mtg_utils` does the same thing. `import mana_model` also still works
as a library import, because mtg_utils re-exports its public names. What has been
removed, and what replaces it, is in KNOWN_ISSUES.md #28, #30 and #31.

The banner `--help` prints is mtg_utils.__doc__, not this docstring.
"""
from mtg_utils import *          # noqa: F401,F403  -- library compatibility
from mtg_utils.cli import main, run   # noqa: F401


def __getattr__(name):
    """Delegate an unknown attribute to mtg_utils, for its error message.

    `from mtg_utils import *` copies names into this module at import time,
    so mtg_utils' own module-level __getattr__ is never consulted for a
    `mana_model.<name>` lookup. Without this, a renamed function gives a bare
    AttributeError here while the package next door has an explanation of the
    rename ready to hand -- and this file exists precisely so that scripts
    calling the old single-file API keep getting sensible answers.
    """
    import mtg_utils
    return getattr(mtg_utils, name)

if __name__ == "__main__":
    run()
