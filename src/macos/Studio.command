#!/bin/bash
set -eu
cd -P -- "$(dirname -- "$0")"
exec /bin/bash ./Launch.sh studio "$@"
