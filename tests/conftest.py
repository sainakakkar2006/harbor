"""Runs before any test module imports harbor, so the audit db path is set first."""

import os

os.environ["HARBOR_DB"] = "/tmp/harbor_test.db"
