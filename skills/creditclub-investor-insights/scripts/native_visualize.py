"""Embed the two pinned Visualize modules for network-independent file preview."""

import base64
import gzip
import json
from pathlib import Path

VENDOR = Path(__file__).resolve().parents[1] / "assets" / "visualize"
BASE = "https://persistent.oaistatic.com/plugins/visualize/charts/"
RELEASE = "4f0917bb6b04d2a66330a984e928d18fa5e5fc65d8312efc14b5f50d99cce179"


def module_uri(contents):
    return "data:text/javascript;base64," + base64.b64encode(contents).decode("ascii")


def import_map():
    element = gzip.decompress((VENDOR / "element.js.gz").read_bytes()).decode()
    runtime = gzip.decompress((VENDOR / "runtime.js.gz").read_bytes())
    # Keep numeric labels, scales and tooltips Russian even in an English-language client.
    # Scope the locale to this module so the host's Intl and source data stay untouched.
    runtime = (
        b"const ReportNumberFormat = class extends Intl.NumberFormat {"
        b'constructor(locale, options) { super(locale ?? "ru-RU", options); }};\n'
        + runtime.replace(b"new Intl.NumberFormat(", b"new ReportNumberFormat(")
    )
    # A relocated module needs its original release URL for build-ID validation.
    # Network preload hints are redundant when both modules are in the document.
    location = BASE + RELEASE + "/element.js"
    hints = 'preloads:Object.fromEntries(_.map(e=>[e,["runtime.js"]]))'
    if element.count("import.meta.url") != 1 or element.count(hints) != 1:
        raise ValueError("Unexpected Visualize module layout")
    element = element.replace("import.meta.url", json.dumps(location)).replace(
        hints, "preloads:{}"
    )
    modules = {
        BASE + "1.8.1/element.js": module_uri(element.encode()),
        BASE + RELEASE + "/runtime.js": module_uri(runtime),
    }
    return '<script type="importmap">' + json.dumps({"imports": modules}) + "</script>"
