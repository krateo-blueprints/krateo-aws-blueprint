#!/usr/bin/env bash
# Download the upstream ACK chart of every operator wrapper into its charts/ directory, before anything uses or publishes one.
#
# public.ecr.aws limits downloads per address, and GitHub's runners share theirs: "429 toomanyrequests: Data limit exceeded".
# In the middle of a release that would leave half of the charts published. Here it fails first, and running the job again
# is safe. One at a time on purpose: parallel requests to this registry get empty answers instead of errors.
set -euo pipefail
cd "$(dirname "$0")/../.."
have=0; got=0
for chart in operator/*/; do
  chart="${chart%/}"
  # An older cache can bring back the packages of an operator that no longer exists here.
  [ -f "${chart}/Chart.yaml" ] || { rm -rf "${chart}"; continue; }
  dep="$(awk '/^dependencies:/{d=1} d && /- name:/{print $3; exit}' "${chart}/Chart.yaml")"
  [ -n "${dep}" ] || continue
  ver="$(awk '/^dependencies:/{d=1} d && /^    version:/{gsub(/"/,"",$2); print $2; exit}' "${chart}/Chart.yaml")"
  repo="$(awk '/^dependencies:/{d=1} d && /^    repository:/{print $2; exit}' "${chart}/Chart.yaml")"
  file="${chart}/charts/${dep}-${ver}.tgz"
  if [ -s "${file}" ] && tar tzf "${file}" >/dev/null 2>&1; then have=$((have+1)); continue; fi
  rm -rf "${chart}/charts"; mkdir -p "${chart}/charts"
  for wait in 5 15 45 90 0; do
    helm pull "${repo}/${dep}" --version "${ver}" -d "${chart}/charts" >/dev/null 2>/tmp/pull.err && break
    [ "${wait}" != 0 ] || { echo "::error::${dep} ${ver} could not be downloaded: $(tail -1 /tmp/pull.err)"; exit 1; }
    sleep "${wait}"
  done
  tar tzf "${file}" >/dev/null || { echo "::error::${file} is not a readable package"; exit 1; }
  got=$((got+1))
done
echo "upstream charts: ${have} from the cache, ${got} downloaded"
[ $((have+got)) -gt 0 ] || { echo "::error::no operator wrapper found"; exit 1; }
