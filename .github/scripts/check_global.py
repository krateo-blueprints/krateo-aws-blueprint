#!/usr/bin/env python3
"""Every chart whose form is closed must allow `global`.

Krateo adds `global` to the values of every installation. A values.schema.json with
"additionalProperties": false and no `global` property refuses it, so the CompositionDefinition
becomes Ready and accepts objects, but nothing is ever installed.
"""
import json
import pathlib
import sys


def refuses_global(schema):
    return schema.get("additionalProperties") is False and "global" not in schema.get("properties", {})


def self_test():
    assert refuses_global({"additionalProperties": False, "properties": {"a": {}}})
    assert refuses_global({"additionalProperties": False})
    assert not refuses_global({"additionalProperties": False, "properties": {"global": {}}})
    assert not refuses_global({"properties": {"a": {}}})
    print("self-test passed")


def main(root):
    charts = [c.parent for c in sorted(root.rglob("Chart.yaml")) if ".git" not in c.parts and "charts" not in c.relative_to(root).parts[:-2]]
    if not charts:
        sys.exit("no Chart.yaml found: the check looked in the wrong place")
    with_schema = [c for c in charts if (c / "values.schema.json").is_file()]
    bad = [c for c in with_schema if refuses_global(json.loads((c / "values.schema.json").read_text()))]
    for c in bad:
        print(f"::error file={(c / 'values.schema.json').relative_to(root)}::closed form without `global`: Krateo cannot install this chart")
    print(f"{len(charts)} charts, {len(with_schema)} with a form, {len(bad)} refuse `global`")
    return 1 if bad else 0


if __name__ == "__main__":
    if "--self-test" in sys.argv:
        self_test()
    else:
        sys.exit(main(pathlib.Path(sys.argv[1] if len(sys.argv) > 1 else ".").resolve()))
