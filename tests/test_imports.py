"""Exercise the installed packages in CI and in the image without test dependencies."""

from contextlib import chdir
from importlib import import_module
from pkgutil import walk_packages
from tempfile import TemporaryDirectory


def test_imports():
    # plot_average_line writes an example figure on import.
    with TemporaryDirectory() as work, chdir(work):
        for name in ("cj_process", "emulation", "helpers"):
            package = import_module(name)
            for module in walk_packages(package.__path__, name + "."):
                import_module(module.name)


if __name__ == "__main__":
    test_imports()
