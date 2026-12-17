#!/usr/bin/env bash
set -euo pipefail

ROOT_DIR="$(cd -- "$(dirname -- "${BASH_SOURCE[0]}")/.." && pwd)"

case "${1:-block-http}" in
    block-http|allow-http|allow-required-services|invalid-syntax)
        CANDIDATE="$ROOT_DIR/config/candidates/${1:-block-http}.nft"
        ;;
    *)
        echo "Usage: sudo bash scripts/test-candidate.sh [block-http|allow-http|allow-required-services|invalid-syntax]" >&2
        exit 2
        ;;
esac

if [[ $EUID -ne 0 || $(hostname) != "debian-control" ]]; then
    echo "Run with sudo on debian-control." >&2
    exit 2
fi

for tool in ip nft curl python3; do
    command -v "$tool" >/dev/null || {
        echo "Missing command: $tool" >&2
        exit 2
    }
done

# Read one configuration snapshot for the entire experiment.
if [[ -t 0 ]]; then
    REQUIREMENTS_JSON=$(cat "$ROOT_DIR/config/requirements.json")
else
    REQUIREMENTS_JSON=$(cat)
fi

if [[ -z "$REQUIREMENTS_JSON" ]]; then
    echo "REQUIREMENTS ERROR: empty configuration." >&2
    exit 2
fi

ip netns exec ica-client true
ip netns exec ica-lab nft list ruleset >/dev/null

if ip netns exec ica-lab nft list table inet ica_candidate >/dev/null 2>&1; then
    echo "Candidate table already exists; inspect it first." >&2
    exit 2
fi

required_services_ok() {
    local phase="$1"

    printf '%s\n' "$REQUIREMENTS_JSON" |
        python3 "$ROOT_DIR/src/probe_services.py" "$phase"
}

cleanup_needed=0

cleanup() {
    if (( cleanup_needed )); then
        if ip netns exec ica-lab nft delete table inet ica_candidate; then
            cleanup_needed=0
        else
            echo "CLEANUP FAILED: inspect ica-lab rules." >&2
            return 1
        fi
    fi
}

trap 'cleanup || true' EXIT
trap 'exit 130' INT
trap 'exit 143' TERM

emit_stage() {
    printf 'ICA_EVENT {"stage":"%s","status":"%s"}\n' "$1" "$2"
}

echo "1. Checking lab baseline"

if required_services_ok baseline; then
    emit_stage baseline passed
else
    emit_stage baseline failed
    echo "ERROR: baseline or probe unhealthy; candidate not applied."
    exit 2
fi

echo "2. Validating candidate syntax"

if ! ip netns exec ica-lab nft -c -f "$CANDIDATE"; then
    emit_stage validation failed
    exit 2
fi

emit_stage validation passed

echo "3. Applying candidate inside ica-lab"

cleanup_needed=1

if ! ip netns exec ica-lab nft -f "$CANDIDATE"; then
    emit_stage apply failed
    exit 2
fi

emit_stage apply passed

echo "4. Checking candidate impact"

impact_code=0

required_services_ok impact || impact_code=$?

if (( impact_code == 0 )); then
    emit_stage impact passed
else
    emit_stage impact failed
fi

ip netns exec ica-lab nft list table inet ica_candidate

echo "5. Removing candidate"

if ! cleanup; then
    emit_stage cleanup failed
    exit 3
fi

emit_stage cleanup passed

echo "6. Checking recovery"

if ! required_services_ok recovery; then
    emit_stage recovery failed
    echo "RECOVERY FAILED"
    exit 3
fi

emit_stage recovery passed

case "$impact_code" in
    0)
        echo "CANDIDATE PASSED: required lab HTTP services preserved."
        exit 0
        ;;
    1)
        echo "CANDIDATE BLOCKED: a required lab HTTP service check failed; recovery verified."
        exit 1
        ;;
    *)
        echo "PROBE ERROR: impact assessment incomplete; recovery verified."
        exit 2
        ;;
esac
