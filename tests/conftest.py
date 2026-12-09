"""Every test runs with its own data folder, so nothing ever touches your real notes,
settings or backup folder (Desktop\\Archief)."""
import os
import tempfile

os.environ.setdefault("KEEPENGINE_HOME", os.path.join(tempfile.gettempdir(), "keepengine-test-home"))
# the app's own Google / Microsoft keys next to build.bat must not change what the tests check
os.environ["UNDERLAY_IGNORE_BUILT_IN_KEYS"] = "1"
