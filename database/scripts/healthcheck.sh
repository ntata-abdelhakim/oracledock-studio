#!/usr/bin/env bash
# OracleDock Studio - operator-facing health wrapper.
#
# Runs inside the container (the read-only database/scripts mount) and
# delegates to the probe that the compose healthcheck uses, so operators and
# Docker always evaluate the same criteria.
set -u

PROBE="/opt/oracle/scripts/healthcheck/healthcheck.sh"

[ -f "$PROBE" ] || { echo "healthcheck: missing ${PROBE} (is config/oracle mounted?)"; exit 1; }

exec /bin/bash "$PROBE"
