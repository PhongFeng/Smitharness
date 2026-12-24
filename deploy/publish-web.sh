#!/usr/bin/env bash
# Atomic web publisher for site/ (/) and console/dist (/console/) with bounded retention.
set -euo pipefail

if [[ $# -lt 1 || $# -gt 3 || $(id -u) != 0 ]]; then
    printf 'Usage: sudo bash publish-web.sh <repo-dir> [console-dist.tgz] [keep=3]\n' >&2
    exit 2
fi

repo=$1
console_tgz=${2:-}
keep=${3:-3}

webroot=/var/www/smitharness
console_releases=/var/www/smitharness-console-releases
ts=$(date +%Y%m%d-%H%M%S)

install -d -m 0755 "$webroot" "$console_releases"

tr -d '\r' < "$repo/site/index.html" > "$webroot/.next-index.html"
tr -d '\r' < "$repo/site/favicon.svg" > "$webroot/.next-favicon.svg"
chmod 0644 "$webroot/.next-index.html" "$webroot/.next-favicon.svg"
mv -Tf "$webroot/.next-index.html" "$webroot/index.html"
mv -Tf "$webroot/.next-favicon.svg" "$webroot/favicon.svg"

active=""
if [[ -n $console_tgz ]]; then
    rel="$console_releases/console-$ts"
    install -d -m 0755 "$rel"
    tar -xzf "$console_tgz" -C "$rel" --no-same-owner --no-same-permissions
    if [[ ! -s $rel/index.html ]]; then
        printf 'console archive missing index.html\n' >&2
        exit 2
    fi
    chmod -R a+rX "$rel"
    ln -s "$rel" "$webroot/.next-console"
    mv -Tf "$webroot/.next-console" "$webroot/console"
    active=$rel
fi

ls -1dt "$console_releases"/console-* 2>/dev/null | tail -n +"$((keep + 1))" | while read -r old; do
    [[ $old == "$active" ]] && continue
    rm -rf -- "$old"
done

for path in /healthz / /console/; do
    code=$(curl -sS -o /dev/null -w '%{http_code}' --resolve smitharness.agentrib.com:443:127.0.0.1 "https://smitharness.agentrib.com$path")
    if [[ $code != 200 ]]; then
        printf 'verification failed: %s returned %s\n' "$path" "$code" >&2
        exit 1
    fi
done
printf 'Published site & console (%s)\n' "$ts"
