#!/bin/sh
set -eu

sources=/etc/apt/sources.list.d/ubuntu.sources
[ -f "$sources" ] || exit 0
. /etc/os-release
[ "$ID" = ubuntu ] && [ "$VERSION_CODENAME" = noble ] && [ "$(dpkg --print-architecture)" = amd64 ] || exit 0

# The minimal Noble image can verify signed APT archives before it has TLS roots.
# Keep the distribution's existing suites, components, architecture and keyring.
for host in archive security; do
    original=$(sed -nE "s|^URIs: (https?://${host}\.ubuntu\.com/ubuntu)/?[[:blank:]]*$|\1|p" "$sources" | head -n 1)
    [ -n "$original" ] || continue
    mirrors="/etc/apt/mirrors/aonohako-noble-$host.list"
    mkdir -p /etc/apt/mirrors
    printf '%s\tpriority:1\n%s\tpriority:2\n' "${original%%:*}://azure.archive.ubuntu.com/ubuntu" "$original" > "$mirrors"
    sed -i -E "s|^URIs: ${original%%:*}://${host}\.ubuntu\.com/ubuntu/?[[:blank:]]*$|URIs: mirror+file:$mirrors|" "$sources"
done

# The mirror method tries its next candidate on failure. Retrying the same
# unavailable endpoint first would delay every index and package.
if [ -f /etc/apt/mirrors/aonohako-noble-archive.list ] || [ -f /etc/apt/mirrors/aonohako-noble-security.list ]; then
    printf '%s\n' 'Acquire::Retries "0";' 'Acquire::http::Timeout "15";' 'Acquire::https::Timeout "15";' > /etc/apt/apt.conf.d/80aonohako-noble-mirrors
fi
