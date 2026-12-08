"""Test fixtures: the package modules under their usual fixture names.

The suite was written against module fixtures (``core``, ``renderer``, ...); they now point at
the installed ``a2ui_blockkit`` package (``pip install -e .`` or ``PYTHONPATH=src``).
"""
import importlib
import sys
from pathlib import Path

import pytest

SRC = Path(__file__).resolve().parent.parent / "src"
if str(SRC) not in sys.path:
    sys.path.insert(0, str(SRC))


@pytest.fixture(scope="session")
def pkg():
    return importlib.import_module("a2ui_blockkit")


@pytest.fixture(scope="session")
def renderer(pkg):
    return importlib.import_module("a2ui_blockkit.renderer")


@pytest.fixture(scope="session")
def core(pkg):
    return importlib.import_module("a2ui_blockkit.core")


@pytest.fixture(scope="session")
def functions(pkg):
    return importlib.import_module("a2ui_blockkit.functions")


@pytest.fixture(scope="session")
def catalog(pkg):
    return importlib.import_module("a2ui_blockkit.catalog")


@pytest.fixture(scope="session")
def validate(pkg):
    return importlib.import_module("a2ui_blockkit.validate")


@pytest.fixture(scope="session")
def tools(pkg):
    return importlib.import_module("a2ui_blockkit.tools")


@pytest.fixture(scope="session")
def manager_mod(pkg):
    return importlib.import_module("a2ui_blockkit.manager")
