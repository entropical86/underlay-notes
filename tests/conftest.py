"""Every test runs with its own data folder, so nothing ever touches your real notes,
settings or backup folder (Desktop\\Archief)."""
import os
import tempfile

os.environ.setdefault("KEEPENGINE_HOME", os.path.join(tempfile.gettempdir(), "keepengine-test-home"))
