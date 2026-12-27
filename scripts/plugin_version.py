"""Use the version of the running package, independent of the catalog on disk."""

import json
import re
from pathlib import Path

PLUGIN = "creditclub-analytics"
VERSION_HEADER = "X-CreditClub-Analytics-Version"
CLIENT_HEADER = "X-CreditClub-Analytics-Client"
STABLE = re.compile(r"(?:0|[1-9][0-9]{0,8})(?:\.(?:0|[1-9][0-9]{0,8})){2}")


def version_headers(client, version):
    if not isinstance(version, str) or not STABLE.fullmatch(version):
        raise ValueError("Expected a stable Analytics release version")
    return {VERSION_HEADER: version, CLIENT_HEADER: client}


def codex_headers():
    manifest = Path(__file__).resolve().parents[1] / ".codex-plugin/plugin.json"
    try:
        data = json.loads(manifest.read_text(encoding="utf-8"))
        if data["name"] == PLUGIN:
            return version_headers("codex", data["version"])
    except (OSError, ValueError, TypeError, KeyError):
        # Optional usage metadata must never prevent access to reports.
        pass
    return {}
