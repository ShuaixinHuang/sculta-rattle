#!/bin/sh
# SPDX-License-Identifier: GPL-3.0-or-later
set -eu
bin=$(CDPATH= cd -P "$(dirname "$0")" && pwd)
case "${1-}" in
  box|frustum) exec "$bin/sculta-rattle" "$@" ;;
  mcp|server) service=$1; shift; exec "$bin/forma-$service" "$@" ;;
  -h|--help)
    printf '%s\n' 'Sculta: box W D H | frustum W D TOP_W TOP_D H | mcp | server' 'Forma commands:'
    exec "$bin/forma" "$@" ;;
  *) exec "$bin/forma" "$@" ;;
esac
