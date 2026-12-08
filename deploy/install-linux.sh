#!/usr/bin/env bash
set -euo pipefail

if [[ $# != 1 || $(id -u) != 0 ]]; then
    printf 'Usage: sudo bash install-linux.sh /path/to/smitharness-server\n' >&2
    exit 2
fi

binary=$1
deploy_dir=$(cd -- "$(dirname -- "$0")" && pwd)
install -d -m 0755 /opt/smitharness/bin
install -d -m 0700 /etc/smitharness

if ! id smitharness >/dev/null 2>&1; then
    adduser --system --group --no-create-home smitharness
fi
if ! runuser -u postgres -- psql -Atqc "SELECT 1 FROM pg_roles WHERE rolname='smitharness'" | grep -qx 1; then
    runuser -u postgres -- createuser smitharness
fi
if ! runuser -u postgres -- psql -Atqc "SELECT 1 FROM pg_database WHERE datname='smitharness'" | grep -qx 1; then
    runuser -u postgres -- createdb -O smitharness smitharness
fi

if [[ ! -f /etc/smitharness/server.env ]]; then
    umask 077
    {
        printf '%s\n' 'SMITHARNESS_DATABASE_URL=postgresql:///smitharness?host=/var/run/postgresql&user=smitharness'
        printf 'SMITHARNESS_OPERATOR_TOKEN=%s\n' "$(openssl rand -hex 32)"
    } > /etc/smitharness/server.env
fi

install -m 0755 "$binary" /opt/smitharness/bin/smitharness-server.new
mv -f /opt/smitharness/bin/smitharness-server.new /opt/smitharness/bin/smitharness-server
install -m 0644 "$deploy_dir/smitharness.service" /etc/systemd/system/smitharness.service
install -D -m 0644 "$deploy_dir/nginx.conf" /etc/nginx/snippets/smitharness.conf
install -D -m 0644 "$deploy_dir/nginx-play.conf" /etc/nginx/snippets/smitharness-play.conf
systemctl daemon-reload
systemctl enable smitharness.service
systemctl restart smitharness.service
