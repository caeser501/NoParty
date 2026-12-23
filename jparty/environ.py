import os
import sys

if getattr(sys, "frozen", False):
    root = getattr(sys, "_MEIPASS", ".")  # os.path.dirname(sys.executable)
else:
    # in development, resources (buzzer templates/static) live inside the package
    root = os.path.dirname(os.path.abspath(__file__))


def resource_path(relative_path):
    """Get absolute path to a bundled asset in ``data/``, works for dev and PyInstaller.

    In development, assets live in ``<package>/data`` (the same layout the
    PyInstaller spec bundles); in a frozen build they are in ``_MEIPASS``.
    """
    return os.path.join(root, "data", relative_path)


def get_template_path():
    """Absolute path to the buzzer HTML templates directory."""
    return os.path.join(root, "buzzer", "templates")


def get_static_path():
    """Absolute path to the buzzer static assets directory."""
    return os.path.join(root, "buzzer", "static")
