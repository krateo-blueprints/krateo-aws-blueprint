#!/usr/bin/env python3
"""Checks Chart.yaml's krateo.io/creates against a rendered manifest (PUBLISHING.md rule 20).

usage: check_creates.py CHART_YAML RENDER_YAML     |     check_creates.py --self-test

The declared value is rule 20's grammar: one line per distinct group/Kind, `<count> <group>/<Kind>` (the core group is written
`core`), sorted by group/Kind, bytewise. It must equal what the render makes, counted the same way, except documents that carry
a helm.sh/hook annotation. Drift fails and names each side. A malformed, duplicate or unsorted line, and an empty render,
fail too: a check that found nothing must not read as a match.
"""
import re
import sys

import yaml

LINE = re.compile(r"^([0-9]+) ([^ /]+)/([^ /]+)$")


def declared(chart_text):
    chart = yaml.safe_load(chart_text)
    raw = (chart.get("annotations") or {}).get("krateo.io/creates")
    errors, kinds, order = [], {}, []
    if not raw:
        return kinds, ["Chart.yaml declares no krateo.io/creates"]
    for line in str(raw).splitlines():
        if not line.strip():
            continue
        m = LINE.match(line)
        if not m or int(m.group(1)) < 1:
            errors.append(f"malformed line (want '<count> <group>/<Kind>', count at least 1): {line!r}")
            continue
        key = f"{m.group(2)}/{m.group(3)}"
        if key in kinds:
            errors.append(f"duplicate: {key}")
        kinds[key] = int(m.group(1))
        order.append(key)
    if order != sorted(order, key=lambda k: k.encode()):
        errors.append("lines are not sorted by group/Kind (bytewise)")
    return kinds, errors


def rendered(render_text):
    counts = {}
    for doc in yaml.safe_load_all(render_text):
        if not doc:
            continue
        if "helm.sh/hook" in ((doc.get("metadata") or {}).get("annotations") or {}):
            continue
        group = doc["apiVersion"].split("/")[0] if "/" in doc["apiVersion"] else "core"
        key = f"{group}/{doc['kind']}"
        counts[key] = counts.get(key, 0) + 1
    return counts


def check(chart_text, render_text):
    want, errors = declared(chart_text)
    got = rendered(render_text)
    if not got:
        errors.append("the render holds no documents")
    for k in sorted(set(want) | set(got)):
        if k not in got:
            errors.append(f"declared, not rendered: {k}")
        elif k not in want:
            errors.append(f"rendered, not declared: {k}")
        elif want[k] != got[k]:
            errors.append(f"count differs for {k}: declared {want[k]}, rendered {got[k]}")
    return errors


def self_test():
    chart = "annotations:\n  krateo.io/creates: |-\n    1 apps/Deployment\n    2 core/Service\n"
    render = "apiVersion: apps/v1\nkind: Deployment\n---\napiVersion: v1\nkind: Service\n---\napiVersion: v1\nkind: Service\n"
    assert check(chart, render) == [], "a matching declaration must pass"
    assert check(chart, render + "---\napiVersion: v1\nkind: Secret\n") == ["rendered, not declared: core/Secret"]
    assert check(chart, "apiVersion: apps/v1\nkind: Deployment\n") == ["declared, not rendered: core/Service"]
    assert check(chart.replace("2 core", "1 core"), render) == ["count differs for core/Service: declared 1, rendered 2"]
    hooked = "---\napiVersion: v1\nkind: Secret\nmetadata:\n  annotations:\n    helm.sh/hook: pre-install\n"
    assert check(chart, render + hooked) == [], "a hook is not what an install leaves behind"
    assert check(chart, "")[0] == "the render holds no documents"
    assert check(chart.replace("2 core/Service", "1 apps/Deployment"), render)[0].startswith("duplicate")
    assert check(chart.replace("2 core/Service", "core/Service: An address"), render)[0].startswith("malformed")
    unsorted = "annotations:\n  krateo.io/creates: |-\n    2 core/Service\n    1 apps/Deployment\n"
    assert "lines are not sorted by group/Kind (bytewise)" in check(unsorted, render)
    assert check("annotations: {}\n", render)[0] == "Chart.yaml declares no krateo.io/creates"
    print("check_creates self-test ok")


if __name__ == "__main__":
    if sys.argv[1:] == ["--self-test"]:
        self_test()
        sys.exit(0)
    if len(sys.argv) != 3:
        sys.exit(__doc__)
    errs = check(open(sys.argv[1]).read(), open(sys.argv[2]).read())
    for e in errs:
        print(f"::error::{e}")
    if errs:
        sys.exit(1)
    print("krateo.io/creates equals the render")
