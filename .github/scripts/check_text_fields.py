#!/usr/bin/env python3
"""Order one operator with text the upstream chart can't take on one line, and with text it can. Only the first must be refused.

    python3 -I .github/scripts/check_text_fields.py operator/krateo-aws-ack-acm [...]     (after fetch-operator-charts.sh)
"""
import json
import subprocess
import sys

BAD = ["a\nb", "a\rb", "a\u0085b", "a\u2028b", "a\u2029b", "a\u007fb"]
# Listed in the form, forwarded without being listed, inside a list, and as a name. What the upstream chart's own form refuses is not here.
FIELDS = [
    "aws.region", "aws.endpoint_url", "aws.credentials.secretName", "aws.credentials.secretKey", "aws.credentials.profile",
    "watchNamespace", "watchSelectors", "image.repository", "image.tag", "image.pullSecrets[]", "deployment.priorityClassName",
    "deployment.dnsPolicy", "leaderElection.namespace", "serviceAccount.name", "nameOverride",
    "serviceAccount.annotations{}", "deployment.labels{}", "deployment.annotations{}", "role.labels{}",
    "reconcile.resourceResyncPeriods{}", "featureGates{}",
]
GOOD = [
    ("aws.region", "eu-west-1"), ("aws.endpoint_url", "https://vpce-1.example.com"), ("aws.credentials.secretName", "aws-credentials"),
    ("aws.credentials.profile", "my profile"), ("serviceAccount.annotations", {"eks.amazonaws.com/role-arn": "arn:aws:iam::111122223333:role/a"}),
    ("deployment.annotations", {"note": "two\nlines"}), ("deployment.extraEnvVars", [{"name": "A", "value": "two\nlines"}]),
    ("deployment.nodeSelector", {"kubernetes.io/os": "linux"}), ("deployment.tolerations", [{"key": "a", "operator": "Exists"}]),
    ("reconcile.resourceResyncPeriods", {"Certificate": 60}), ("image.pullSecrets", ["registry"]), ("deployment.replicas", 2),
]


def order(chart, path, value):
    if path.endswith("[]"):
        path, value = path[:-2], [value]
    elif path.endswith("{}"):
        path, value = path[:-2], {value: "1"}
    for key in reversed(("ack." + path).split(".")):
        value = {key: value}
    return subprocess.run(["helm", "template", "demo", chart, "-n", "ack-system", "-f", "-"], input=json.dumps(value), capture_output=True, text=True)


def reason(got):
    return " ".join(line for line in got.stderr.splitlines() if not line.startswith("coalesce.go"))[:300]


def main(charts):
    wrong = 0
    for chart in charts:
        for path in FIELDS:
            for text in BAD:
                got = order(chart, path, text)
                if not got.returncode or not ("does not match pattern" in got.stderr.lower() or "on one line" in got.stderr):
                    wrong += 1
                    print(f"{chart}: {path} with {ascii(text)} was not refused for its text: {reason(got)}")
        for path, value in GOOD:
            got = order(chart, path, value)
            if got.returncode:
                wrong += 1
                print(f"{chart}: {path} = {value!r} must work: {reason(got)}")
    print(f"{len(charts)} operators, {len(FIELDS) * len(BAD)} refused and {len(GOOD)} accepted orders each, {wrong} wrong")
    return bool(wrong)


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
