#!/usr/bin/env bash
# Mac side of the port-443 access path to AutoDL nodes (see scripts/autodl_tunnel_node.sh for the node side).
# Only these SSH connections go through Cloudflare; the Mac's other traffic, routes and public IP are unchanged.
#
#   autodl_tunnel.sh ssh  NAME.trycloudflare.com [command...]
#       a node that runs its own tunnel
#   autodl_tunnel.sh ssh  nXXX.<domain> [command...]
#       a node by its fixed name (the account's named tunnel, carried by any running replica; see
#       autodl_tunnel_node.sh). These names sit behind Cloudflare Access: the Mac presents its service token from the
#       login keychain (service $AUTODL_CF_ACCESS_SERVICE, default autodl-cf-access; accounts client-id /
#       client-secret), passed to cloudflared in the environment, never printed, and only for names under
#       $AUTODL_CF_ACCESS_DOMAIN (else the same service's keychain account domain)
#   autodl_tunnel.sh jump NAME.trycloudflare.com GATEWAY PORT [command...]
#       any other AutoDL node, through a tunnelled one: AutoDL's SSH gateways (connect.<region>.seetacloud.com:PORT)
#       are reachable from inside China, so one tunnelled node opens the way to all others, including a fresh
#       instance's first login (to run autodl_tunnel_node.sh install there)
#   autodl_tunnel.sh name OWNER/REPO CONTAINER_HOSTNAME
#       the tunnel name a node published after its last start (autodl_tunnel_node.sh report-setup), via gh
# Environment: CLOUDFLARED (path to cloudflared, else PATH), AUTODL_CF_ACCESS_SERVICE, AUTODL_CF_ACCESS_DOMAIN, AUTODL_TUNNEL_KNOWN_HOSTS; the SSH key is the one that already logs into the
# nodes. Host keys of tunnel names go to a separate known_hosts file (names change at every tunnel start).
set -uo pipefail
if [ "${1:-}" = name ]; then
    gh api "repos/${2:?OWNER/REPO}/contents/host.txt?ref=tunnel-${3:?container hostname}" --jq .content | base64 -d
    exit
fi
CF=${CLOUDFLARED:-$(command -v cloudflared || true)}
[ -x "$CF" ] || { echo "cloudflared not found (brew install cloudflared, or set CLOUDFLARED)" >&2; exit 2; }
KH=${AUTODL_TUNNEL_KNOWN_HOSTS:-$HOME/.ssh/known_hosts_autodl_tunnel}
OPTS=(-o BatchMode=yes -o StrictHostKeyChecking=accept-new -o "UserKnownHostsFile=$KH" -o ConnectTimeout=60
      -o ServerAliveInterval=15 -o ServerAliveCountMax=8)
mode=${1:-}; shift || true
# ssh runs ProxyCommand through a shell after expanding %: names are checked and this script's own path is quoted
valid() { [[ $1 =~ ^[A-Za-z0-9]([A-Za-z0-9.-]*[A-Za-z0-9])?$ ]] || { echo "autodl_tunnel: not a host name: $1" >&2; exit 2; }; }
self=$(printf %q "$0"); self=${self//\%/%%}
case $mode in
ssh)
    host=${1:?tunnel name}; host=${host#https://}; shift; valid "$host"
    exec ssh "${OPTS[@]}" -o "ProxyCommand=bash $self _p %h" "root@$host" "$@" ;;
jump)
    host=${1:?tunnel name}; gw=${2:?gateway}; port=${3:?port}; shift 3; host=${host#https://}
    valid "$host"; valid "$gw"; [[ $port =~ ^[0-9]+$ ]] || { echo "autodl_tunnel: not a port: $port" >&2; exit 2; }
    exec ssh "${OPTS[@]}" -o "ProxyCommand=bash $self _w $host %h %p" -p "$port" "root@$gw" "$@" ;;
_w)
    exec ssh "${OPTS[@]}" -o "ProxyCommand=bash $self _p %h" -W "$2:$3" "root@$1" ;;
_p)  # the Cloudflare leg of one connection; a service token, from the keychain or already in the environment,
     # goes only to names under the account's own domain
    svc=${AUTODL_CF_ACCESS_SERVICE:-autodl-cf-access}
    h=$(printf %s "$1" | tr '[:upper:]' '[:lower:]'); h=${h%.}
    dom=${AUTODL_CF_ACCESS_DOMAIN:-$(security find-generic-password -s "$svc" -a domain -w 2> /dev/null)}
    dom=$(printf %s "$dom" | tr '[:upper:]' '[:lower:]'); dom=${dom%.}
    if [ -n "$dom" ] && [ "${h%."$dom"}" != "$h" ]; then
        id=$(security find-generic-password -s "$svc" -a client-id -w 2> /dev/null)
        sec=$(security find-generic-password -s "$svc" -a client-secret -w 2> /dev/null)
        [ -n "$id" ] && [ -n "$sec" ] && export TUNNEL_SERVICE_TOKEN_ID=$id TUNNEL_SERVICE_TOKEN_SECRET=$sec
    else
        unset TUNNEL_SERVICE_TOKEN_ID TUNNEL_SERVICE_TOKEN_SECRET
        [ "${h%.trycloudflare.com}" = "$h" ] && echo "autodl_tunnel: $1 is not under the Access domain" \
            "(AUTODL_CF_ACCESS_DOMAIN, or keychain account domain); no service token sent" >&2
    fi
    exec "$CF" access ssh --hostname "$1" ;;
*)
    awk 'NR > 1 && /^set -u/ {exit} NR > 1' "$0"; exit 2 ;;
esac
