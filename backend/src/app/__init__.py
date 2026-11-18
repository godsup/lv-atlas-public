"""lv-atlas backend: public API, admin API and background worker."""

from importlib.metadata import PackageNotFoundError, version

try:
    __version__ = version("lv-atlas-backend")
except PackageNotFoundError:  # running from a source tree that was never installed
    __version__ = "0.0.0"
