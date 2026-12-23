#!/usr/bin/env bash
# Would the shared publisher accept every chart of this repository? Packages them as a release does and runs the publisher's own
# rules on the packages, taken from the version release-tag.yaml pins. Writes nothing outside the runner.
#
# Why: in 0.5.0 the publisher refused the blueprints after the operators and all packages were already out.
#
# usage: publisher_trial.sh [--owners]   needs helm, yq, GNU tar; --owners also needs gh with a token (GH_TOKEN) and takes minutes
set -euo pipefail
cd "$(dirname "$0")/../.."
SRC="${GITHUB_REPOSITORY:-krateo-blueprints/krateo-aws-blueprint}"; export SRC
VERSION=999.0.0        # never published; the publisher accepts only a plain X.Y.Z
work="$(mktemp -d)"
raw=https://raw.githubusercontent.com/krateo-blueprints/charts

pin="$(grep -oE 'publish-chart\.yaml@[0-9a-f]{40}' .github/workflows/release-tag.yaml | sort -u)"
[ "$(wc -l <<< "$pin")" = 1 ] || { echo "::error::release-tag.yaml must pin publish-chart.yaml once, found: ${pin}"; exit 1; }
curl -fsSL --retry 3 "${raw}/${pin#*@}/.github/workflows/publish-chart.yaml" -o "$work/publish-chart.yaml"
gate="$(grep -oE 'index-gate@[0-9a-f]{40}' "$work/publish-chart.yaml" | sort -u)"
[ "$(wc -l <<< "$gate")" = 1 ] && [ -n "$gate" ] || { echo "::error::the publisher's index gate was not found"; exit 1; }
curl -fsSL --retry 3 "${raw}/${gate#*@}/.github/actions/index-gate/gate.sh" -o "$work/gate.sh"

cp -R blueprints operator "$work/"
find "$work/blueprints" "$work/operator" \( -name Chart.yaml -o -name compositiondefinition.yaml \) -not -path '*/charts/*' \
  -exec sed -i "s/CHART_VERSION/${VERSION}/g" {} +
mkdir -p "$work/dist-blueprints" "$work/dist-operators"
for c in "$work"/blueprints/*/*/chart; do helm package "$c" -d "$work/dist-blueprints" > /dev/null; done
for c in "$work"/operator/*/; do helm package "$c" -d "$work/dist-operators" > /dev/null; done

rc=0
for channel in operators blueprints; do
  CHANNEL="$channel" bash "$work/gate.sh" "$work/dist-${channel}" > "$work/gate.log" 2>&1 || { rc=1; grep '::error' "$work/gate.log" || cat "$work/gate.log"; }
  tail -n 1 "$work/gate.log"
done

if [ "${1:-}" = --owners ]; then
  yq -r '.jobs.publish.steps[] | select(.name == "Ownership guard") | .run' "$work/publish-chart.yaml" > "$work/owners.sh"
  [ -s "$work/owners.sh" ] || { echo "::error::the publisher's ownership guard was not found"; exit 1; }
  for channel in operators blueprints; do
    run="$work/run-${channel}"; mkdir -p "$run/gh-pages/${channel}"; ln -s "$work/dist-${channel}" "$run/dist"
    curl -fsSL --retry 3 "https://krateo-blueprints.github.io/charts/${channel}/index.yaml" -o "$run/gh-pages/${channel}/index.yaml"
    if (cd "$run" && CHANNEL="$channel" bash "$work/owners.sh"); then echo "owners (${channel}): accepted"; else echo "::error::owners (${channel}): refused"; rc=1; fi
  done
fi
exit "$rc"
