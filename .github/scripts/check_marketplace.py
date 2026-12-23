#!/usr/bin/env python3
"""The Marketplace annotations of Chart.yaml are values of the closed vocabulary (PUBLISHING.md rules 17, 18, 19, 24, 25).

usage: check_marketplace.py CHART_YAML VOCABULARY_YAML [RENDER_YAML]
       check_marketplace.py --self-test
VOCABULARY_YAML is vocabulary/marketplace.yaml of krateo-blueprints/charts; CI fetches it at a pinned commit, never from a
branch. RENDER_YAML is the chart's `helm template --include-crds` output; with it the operator annotations are held to the
render (rule 25). Exit 0 when the chart is right; exit 1 with one ::error:: line per fault; a warning is a ::warning:: line
and does not change the exit code.
An outcome (krateo.io/kind: outcome) must carry a category, a maturity and a runs-on, each from the vocabulary.
An operator (krateo.io/kind: operator) is held to rule 25: manages (the runsOn ids), provides-component (held to the
render's Deployment labels), definitions-chart and setup. A definitions chart (krateo.io/kind: definitions) must render at
least one CustomResourceDefinition and no Deployment, StatefulSet or DaemonSet, and carry krateo.io/definitions-version equal to
its appVersion on every CRD. Rule 25 looks at these two kinds only: a chart with another kind, or none, gets nothing from it.
"""
import re
import sys

import yaml

NAME = re.compile(r"^[A-Za-z0-9]([-A-Za-z0-9_.]{0,61}[A-Za-z0-9])?$")  # a Kubernetes label value
CHART_NAME = re.compile(r"^[a-z0-9]([-a-z0-9]{0,61}[a-z0-9])?$")
VERSION = re.compile(r"^[0-9]+\.[0-9]+\.[0-9]+$")
WORKLOADS = ("Deployment", "StatefulSet", "DaemonSet")
SETUP_MAX = 200
# Characters and line starts that Markdown would render: setup is plain text.
MARKDOWN = re.compile(r"[`*\[\]<>]|^\s*(#|>|[-+] |[0-9]+[.)] )|__|\]\(")


def docs(render):
    return [d for d in yaml.safe_load_all(render or "") if isinstance(d, dict)]


def names(value):
    return [n for n in str(value).split(",")]


def check_operator(a, vocab, render, errs, warns):
    m = a.get("krateo.io/manages")
    if m is None or str(m) == "":
        warns.append("krateo.io/manages is missing: the Marketplace cannot say what this operator manages (allowed ids: %s)"
                     % ", ".join(vocab["runsOn"]))
    else:
        ids = names(m)
        for i in ids:
            if i not in vocab["runsOn"]:
                errs.append("krateo.io/manages has %r, allowed: %s (ids of rule 24, separated by commas, no spaces)"
                            % (i, ", ".join(vocab["runsOn"])))
        if len(set(ids)) != len(ids):
            errs.append("krateo.io/manages names an id twice: %r" % m)
    p = a.get("krateo.io/provides-component")
    if p is None or str(p) == "":
        warns.append("krateo.io/provides-component is missing: no blueprint's requires-<name> can be met by this operator")
    else:
        comps = names(p)
        for c in comps:
            if not NAME.match(c):
                errs.append("krateo.io/provides-component has %r: not a value of app.kubernetes.io/name "
                            "(names separated by commas, no spaces)" % c)
        if len(set(comps)) != len(comps):
            errs.append("krateo.io/provides-component names a component twice: %r" % p)
        if render is not None:
            found = sorted({((d.get("metadata") or {}).get("labels") or {}).get("app.kubernetes.io/name")
                            for d in docs(render) if d.get("kind") == "Deployment"} - {None})
            if not found:
                errs.append("krateo.io/provides-component is declared and the render has no Deployment with an "
                            "app.kubernetes.io/name label: nothing to hold it to")
            for c in comps:
                if NAME.match(c) and found and c not in found:
                    errs.append("krateo.io/provides-component %r is not the app.kubernetes.io/name of any Deployment in "
                                "the render (the render has: %s)" % (c, ", ".join(found)))
    d = a.get("krateo.io/definitions-chart")
    if d is not None and not (isinstance(d, str) and CHART_NAME.match(d)):
        errs.append("krateo.io/definitions-chart is %r: want one chart name of our index (lowercase letters, digits, '-')" % (d,))
    s = a.get("krateo.io/setup")
    if s is not None:
        if not isinstance(s, str) or not s.strip():
            errs.append("krateo.io/setup is %r: want one sentence of plain text" % (s,))
        else:
            if len(s) > SETUP_MAX:
                errs.append("krateo.io/setup has %d characters, at most %d" % (len(s), SETUP_MAX))
            if "\n" in s.strip():
                errs.append("krateo.io/setup has more than one line: one sentence of plain text")
            if MARKDOWN.search(s):
                errs.append("krateo.io/setup holds Markdown (a backtick, *, [, ], <, >, __ or a heading, quote or list "
                            "start): plain text only")


def check_definitions(chart, render, errs):
    """A chart of kind definitions (rule 25): a pack of CRDs, each carrying its appVersion. Only for that kind."""
    if render is None:
        errs.append("krateo.io/kind is definitions and no render was given: the CRDs cannot be checked "
                    "(usage: check_marketplace.py CHART_YAML VOCABULARY_YAML RENDER_YAML)")
        return
    ds = docs(render)
    crds = [d for d in ds if d.get("kind") == "CustomResourceDefinition"]
    if not crds:
        errs.append("krateo.io/kind is definitions and the render holds no CustomResourceDefinition")
    for w in sorted({d.get("kind") for d in ds if d.get("kind") in WORKLOADS}):
        errs.append("krateo.io/kind is definitions and the render holds a %s: a pack of definitions ships no workload; "
                    "a chart that runs a controller is kind operator" % w)
    app = str((chart or {}).get("appVersion") or "")
    if not VERSION.match(app):
        errs.append("a definitions chart's appVersion is %r: want major.minor.patch without v, it is the version of its CRDs"
                    % app)
        return
    for d in crds:
        n = (d.get("metadata") or {}).get("name", "?")
        v = (((d.get("metadata") or {}).get("annotations")) or {}).get("krateo.io/definitions-version")
        if v is None:
            errs.append("CRD %s has no krateo.io/definitions-version: every CRD of a definitions chart carries its "
                        "appVersion (%s)" % (n, app))
        elif str(v) != app:
            errs.append("CRD %s has krateo.io/definitions-version %r, the chart's appVersion is %r" % (n, v, app))


def check(chart, vocab, render=None):
    """(errors, warnings)."""
    a = (chart or {}).get("annotations") or {}
    errs, warns = [], []
    kind = a.get("krateo.io/kind")
    if kind not in vocab["kind"]:
        errs.append("krateo.io/kind is %r, allowed: %s" % (kind, ", ".join(vocab["kind"])))
    # Rule 25 applies to a chart that says so with its kind, and to no other: a chart with neither value gets nothing from it.
    if kind == "definitions":
        check_definitions(chart, render, errs)
    if kind == "operator":
        check_operator(a, vocab, render, errs, warns)
    if kind != "outcome":
        return errs, warns
    for key, voc in (("krateo.io/category", "category"), ("krateo.io/maturity", "maturity")):
        v = a.get(key)
        if v not in vocab[voc]:
            errs.append("%s is %r, allowed: %s" % (key, v, ", ".join(vocab[voc])))
    r = a.get("krateo.io/runs-on")
    if not r:
        errs.append("krateo.io/runs-on is missing (allowed: %s)" % ", ".join(vocab["runsOn"]))
    else:
        ids = str(r).split(",")
        for i in ids:
            if i not in vocab["runsOn"]:
                errs.append("krateo.io/runs-on has %r, allowed: %s (ids separated by commas, no spaces)" % (i, ", ".join(vocab["runsOn"])))
        if len(set(ids)) != len(ids):
            errs.append("krateo.io/runs-on names an id twice: %r" % r)
    return errs, warns


def self_test():
    vocab = {"kind": ["page-set", "outcome", "operator", "definitions"], "category": ["network", "environment"],
             "maturity": ["alpha", "beta"], "runsOn": ["github", "any-cluster"]}
    good = {"annotations": {"krateo.io/kind": "outcome", "krateo.io/category": "environment",
                            "krateo.io/maturity": "alpha", "krateo.io/runs-on": "any-cluster"}}
    assert check(good, vocab) == ([], []), "the good chart must pass"
    for key, bad in (("krateo.io/kind", "blueprint"), ("krateo.io/category", "security"), ("krateo.io/maturity", "stable"),
                     ("krateo.io/runs-on", "any-cluster, github"), ("krateo.io/runs-on", "github,github"),
                     ("krateo.io/runs-on", None)):
        c = {"annotations": dict(good["annotations"])}
        if bad is None:
            del c["annotations"][key]
        else:
            c["annotations"][key] = bad
        assert check(c, vocab)[0], "a planted fault must fail: %s=%r" % (key, bad)
    op = {"annotations": {"krateo.io/kind": "operator", "krateo.io/manages": "github,any-cluster",
                          "krateo.io/provides-component": "my-op", "krateo.io/setup": "Create the credentials Secret first."}}
    render = "kind: Deployment\nmetadata:\n  labels:\n    app.kubernetes.io/name: my-op\n"
    assert check(op, vocab, render) == ([], []), "the good operator must pass"
    assert check(op, vocab, render.replace("my-op", "other"))[0], "a wrong component name must fail against the render"
    assert check({"annotations": {"krateo.io/kind": "operator"}}, vocab)[1], "a missing manages must warn"
    assert not check({"annotations": {"krateo.io/kind": "operator"}}, vocab)[0], "a missing manages must not fail"
    for key, bad in (("krateo.io/manages", "ovh"), ("krateo.io/manages", "github,github"), ("krateo.io/setup", "a" * 201),
                     ("krateo.io/setup", "Use `kubectl`."), ("krateo.io/setup", "one\ntwo"),
                     ("krateo.io/definitions-chart", "Not A Name")):
        c = {"annotations": dict(op["annotations"])}
        c["annotations"][key] = bad
        assert check(c, vocab)[0], "a planted fault must fail: %s=%r" % (key, bad)
    pack = {"appVersion": "1.4.2", "annotations": {"krateo.io/kind": "definitions"}}
    crd = "kind: CustomResourceDefinition\nmetadata:\n  name: a.example.io\n  annotations:\n    krateo.io/definitions-version: %s\n"
    assert check(pack, vocab, crd % "1.4.2")[0] == [], "a right definitions chart must pass"
    assert any("1.3.0" in e for e in check(pack, vocab, crd % "1.3.0")[0]), "another version must fail"
    assert any("no krateo.io/definitions-version" in e for e in
               check(pack, vocab, "kind: CustomResourceDefinition\nmetadata:\n  name: a.example.io\n")[0]), "none must fail"
    assert check(pack, vocab, "kind: ConfigMap\n")[0], "no CRD must fail"
    assert check(pack, vocab, crd % "1.4.2" + "---\nkind: Deployment\n")[0], "a workload must fail"
    old = {"appVersion": "1.0.0", "annotations": {"krateo.io/kind": "page-set"}}
    assert check(old, vocab, "kind: CustomResourceDefinition\nmetadata:\n  name: a.example.io\n") == ([], []), \
        "a chart of another kind is not looked at by rule 25"
    print("check_marketplace self-test ok")


if __name__ == "__main__":
    if sys.argv[1:] == ["--self-test"]:
        self_test()
        sys.exit(0)
    if len(sys.argv) not in (3, 4):
        sys.exit(__doc__)
    chart = yaml.safe_load(open(sys.argv[1]))
    render = open(sys.argv[3]).read() if len(sys.argv) == 4 else None
    try:
        errs, warns = check(chart, yaml.safe_load(open(sys.argv[2])), render)
    except yaml.YAMLError as e:  # an unreadable render is a failure, never a pass
        print("::error::the render cannot be read as YAML: " + str(e).splitlines()[0])
        sys.exit(1)
    for w in warns:
        print("::warning::" + w)
    for e in errs:
        print("::error::" + e)
    sys.exit(1 if errs else 0)
