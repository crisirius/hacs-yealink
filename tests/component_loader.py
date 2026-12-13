"""Load integration modules without importing the Home Assistant package."""

from __future__ import annotations

import importlib.util
import sys
import types
from pathlib import Path
from types import ModuleType

COMPONENT_DIR = (
    Path(__file__).parents[1] / "custom_components" / "yealink_t54w"
)

# A synthetic package pointing at the component directory.  Modules are loaded
# as ``<package>.<name>`` so relative imports between the pure modules keep
# working without executing ``__init__.py`` (which needs Home Assistant).
_PACKAGE = "yealink_t54w_test_pkg"


def _ensure_package() -> None:
    if _PACKAGE in sys.modules:
        return
    package = types.ModuleType(_PACKAGE)
    package.__path__ = [str(COMPONENT_DIR)]
    sys.modules[_PACKAGE] = package


def load_module(name: str) -> ModuleType:
    """Load ``custom_components/yealink_t54w/<name>.py`` in isolation.

    Importing the package normally would execute ``__init__.py`` and require
    Home Assistant.  The modules used by the tests are self-contained, so load
    them straight from disk instead.
    """
    _ensure_package()
    module_name = f"{_PACKAGE}.{name}"
    if module_name in sys.modules:
        return sys.modules[module_name]
    spec = importlib.util.spec_from_file_location(
        module_name, COMPONENT_DIR / f"{name}.py"
    )
    if spec is None or spec.loader is None:
        raise ImportError(f"Cannot load {name}.py")
    module = importlib.util.module_from_spec(spec)
    sys.modules[module_name] = module
    spec.loader.exec_module(module)
    return module
