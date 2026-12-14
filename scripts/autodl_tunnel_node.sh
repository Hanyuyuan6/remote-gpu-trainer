#!/usr/bin/env bash
# Node side of the port-443 access path to an AutoDL container: a Cloudflare quick tunnel to its sshd.
#
# Why: some networks (a campus network, measured) pass only ports 22 and 443, while AutoDL exposes SSH on random high ports and
# JupyterLab / custom services on 8443. The node opens an outbound tunnel to Cloudflare (port 7844); the Mac then
# reaches sshd through Cloudflare on 443 with `scripts/autodl_tunnel.sh`. The tunnel needs no account and no secret.
# Measured 2026-11-15 from the campus: ~2 MB/s (the campus downlink), SSH setup ~5 s; after a power-on the tunnel is
# up before sshd, so allow 1-2 minutes before the first login.
#
# Run once per instance as root, through any working SSH path (another tunnelled node, or a hotspot):
#   bash autodl_tunnel_node.sh install [BINARY]   install cloudflared, add the boot hook, start both loops (below)
#   bash autodl_tunnel_node.sh named [BINARY]     refresh the loops and the hook, (re)start only the named connector;
#                                                 the running quick tunnel keeps its name (http2 from its next start)
#   bash autodl_tunnel_node.sh status             current public name (also in /root/.autodl-tunnel/host.txt) and
#                                                 the named connector's registered connections
#   bash autodl_tunnel_node.sh stop               stop both loops (the boot hook starts them again at next power-on)
#   bash autodl_tunnel_node.sh report-setup OWNER/REPO
#                                                 publish each new tunnel name to branch tunnel-<container> of a
#                                                 private repo: makes a node-only SSH key and prints its public half,
#                                                 which goes in as a write deploy key of that one repo (delete the
#                                                 deploy key and the branch when the campaign ends)
#   bash autodl_tunnel_node.sh uninstall          stop it and remove the hook, the loop, the binary and the report key
# Environment: AUTODL_TUNNEL_HOOK (boot hook path), AUTODL_TUNNEL_TOKEN_FILE (named tunnel token); pass the same values
# to status and uninstall.
# BINARY: a local copy of cloudflared-linux-amd64; otherwise it is fetched from GitHub (academic proxy, then
# direct). Either way its SHA-256 must equal the published one below, or nothing is installed.
#
# Boot hook: AutoDL's PID 1 (/init/boot/boot.sh) runs `source /etc/profile` at every power-on, and /etc/profile.d
# lives on the system disk, so it survives power cycles and is kept in saved images. It must not be named zz-*:
# after sourcing /etc/profile, boot.sh runs AutoDL's remote init.py, whose exec_each_time() deletes a list of known
# miner-persistence paths that includes /etc/profile.d/zz-* and /etc/cron.d/zz* (found 2026-12-14: the old hook
# zz-autodl-tunnel.sh fired on a boot and was deleted in the same boot, so no later boot started a tunnel). Verified
# 2026-12-14 on a no-card node: a hook not named zz-* survives a power cycle and fires; each boot appends one line
# (UTC time) to $STATE/boot-receipt.txt, which `status` prints. Process listings inside these containers do not show
# the loops (ps counted 0 cloudflared on a node whose quick tunnel was carrying the SSH session): read the logs. Every start of the tunnel
# gets a new random *.trycloudflare.com name; it is written to /root/.autodl-tunnel/host.txt and, when an
# executable /root/.autodl-tunnel/report.sh exists, passed to it (e.g. to publish the name somewhere reachable).
#
# Named connector (2026-12-04): a second loop runs this container's connector of the account's remotely managed
# tunnel. Its token is read from the shared disk (TOKEN_FILE below; never printed or copied), so a node
# that boots in the same region joins without any manual step. Every container runs the same token, i.e. they are
# replicas of one tunnel; that is safe because each fixed name nXXX.<domain> is routed (dashboard, tunnel routes) to
# that instance's AutoDL SSH gateway port connect.<region>.seetacloud.com:PORT, which any replica can reach, not to
# localhost; only ssh.<domain> -> localhost:22 lands on whichever replica answers. A container joins as a replica only if
# it can reach at least one gateway listed in gateways.txt next to the token: measured 2026-12-04, GPU-mode RTX PRO 6000
# containers reach none (so they keep only their quick tunnel), while a no-card relay and a 4090 container reach all; the
# fixed names therefore work while such a relay runs. A Cloudflare Access app gates every
# name (the owner's e-mail, or the Mac's service token). Both loops use --protocol http2 (file $STATE/protocol
# overrides it): 2026-12-04, one node, back to back, Mac -> node 2 MB took 13 s over http2 and 77 s over QUIC.
set -u
VER=2026.10.7
SHA=1f99fb518b83dec2ba8d870a7cc991d82a77e6196295a3d2754ba17ab9f91872
URL=https://github.com/cloudflare/cloudflared/releases/download/$VER/cloudflared-linux-amd64
BIN=/usr/local/bin/cloudflared
LOOP=/usr/local/bin/autodl-tunnel-loop
NLOOP=/usr/local/bin/autodl-tunnel-named-loop
HOOK=${AUTODL_TUNNEL_HOOK:-/etc/profile.d/autodl-tunnel.sh}
case ${HOOK##*/} in zz-*) echo "the boot hook must not be named zz-* (see the header)" >&2; exit 2 ;; esac
OLD_HOOK=/etc/profile.d/zz-autodl-tunnel.sh  # deleted by AutoDL's boot-time init.py (see the header); removed here too
STATE=/root/.autodl-tunnel
TOKEN_FILE=${AUTODL_TUNNEL_TOKEN_FILE:-/root/autodl-fs/.cf-tunnel/token}  # the named tunnel's token on the shared disk

binary_ok() { [ -x "$BIN" ] && echo "$SHA  $BIN" | sha256sum -c --status; }

fetch() {
    local src=${1:-} tmp=$BIN.part
    if [ -n "$src" ]; then
        cp -f "$src" "$tmp"
    else
        ( source /etc/network_turbo > /dev/null 2>&1; curl -sfL -m 150 -o "$tmp" "$URL" ) ||
            ( unset http_proxy https_proxy; curl -sfL -m 150 -o "$tmp" "$URL" )
    fi
    if echo "$SHA  $tmp" | sha256sum -c --status; then
        chmod 755 "$tmp" && mv -f "$tmp" "$BIN"
    else
        rm -f "$tmp"; echo "cloudflared: SHA-256 mismatch or download failed; nothing installed" >&2; return 1
    fi
}

write_loop() {  # new files are moved into place, so a loop that is running keeps reading its old copy
    cat > "$LOOP.new" <<'EOF'
#!/usr/bin/env bash
# Keeps one Cloudflare quick tunnel to localhost:22 alive; one loop per container (flock).
STATE=/root/.autodl-tunnel
mkdir -p "$STATE"
exec 9> "$STATE/lock"
flock -n 9 || exit 0
unset http_proxy https_proxy HTTP_PROXY HTTPS_PROXY
n=0
while true; do
    n=$((n + 1))
    P=$(cat "$STATE/protocol" 2> /dev/null || echo http2)
    : > "$STATE/cf.log"
    /usr/local/bin/cloudflared tunnel --no-autoupdate --protocol "$P" --url ssh://localhost:22 --logfile "$STATE/cf.log" > "$STATE/cf.out" 2>&1 &
    pid=$!
    for i in $(seq 1 90); do
        # a failed request names api.trycloudflare.com in its error: that is not a tunnel name
        h=$(grep -ho 'https://[a-z0-9-]*\.trycloudflare\.com' "$STATE/cf.log" "$STATE/cf.out" 2>/dev/null | grep -v '^https://api\.' | head -1)
        if [ -n "$h" ]; then
            echo "$h $(date -u +%FT%TZ) run=$n" > "$STATE/host.txt"
            [ -x "$STATE/report.sh" ] && "$STATE/report.sh" "$h" >> "$STATE/report.log" 2>&1
            break
        fi
        sleep 1
    done
    wait "$pid"
    echo "exit run=$n $(date -u +%FT%TZ)" >> "$STATE/loop.log"
    # Cloudflare rate-limits quick-tunnel creation per egress IP (429, seen 2026-12-14 on a no-card boot): back off.
    if grep -q 'status 429' "$STATE/cf.out" 2> /dev/null; then sleep 120; else sleep 5; fi
done
EOF
    chmod 755 "$LOOP.new" && mv -f "$LOOP.new" "$LOOP"
    cat > "$NLOOP.new" <<EOF
#!/usr/bin/env bash
# Keeps this container's connector of the account's remotely managed tunnel alive; one loop per container (flock).
# The token stays in $TOKEN_FILE on the shared disk; while it is missing (disk not mounted yet), wait.
STATE=$STATE
TOKEN=$TOKEN_FILE
EOF
    cat >> "$NLOOP.new" <<'EOF'
GW=$(dirname "$TOKEN")/gateways.txt  # host:port of every route's AutoDL gateway
mkdir -p "$STATE"
exec 8> "$STATE/named.lock"
flock -n 8 || exit 0
unset http_proxy https_proxy HTTP_PROXY HTTPS_PROXY
gateway_ok() {  # a replica must reach the gateways: Cloudflare may hand it any name (GPU-mode PRO 6000 hosts cannot)
    local hp
    for hp in $(grep -v '^#' "$GW"); do
        timeout 6 bash -c "exec 3<>/dev/tcp/${hp%:*}/${hp#*:}; head -c 20 <&3" 2> /dev/null | grep -q SSH && return 0
    done
    return 1
}
n=0
while true; do
    if [ ! -s "$TOKEN" ]; then sleep 30; continue; fi
    if [ -s "$GW" ] && ! gateway_ok; then
        echo "no gateway reachable $(date -u +%FT%TZ): not a replica" > "$STATE/named-gate.txt"; sleep 300; continue
    fi
    echo "gateways reachable $(date -u +%FT%TZ)" > "$STATE/named-gate.txt"
    n=$((n + 1))
    P=$(cat "$STATE/protocol" 2> /dev/null || echo http2)
    : > "$STATE/named.log"
    /usr/local/bin/cloudflared tunnel --no-autoupdate --protocol "$P" --logfile "$STATE/named.log" run --token-file "$TOKEN" > "$STATE/named.out" 2>&1
    echo "exit run=$n $(date -u +%FT%TZ)" >> "$STATE/named-loop.log"
    sleep 10
done
EOF
    chmod 755 "$NLOOP.new" && mv -f "$NLOOP.new" "$NLOOP"
    cat > "$HOOK.new" <<'EOF'
# Start the Cloudflare tunnel loops (scripts/autodl_tunnel_node.sh); AutoDL's boot script sources /etc/profile.
# Not named zz-*: AutoDL's boot-time init.py (exec_each_time) deletes /etc/profile.d/zz-* after sourcing it (found 2026-12-14).
[ "$$" = 1 ] && { mkdir -p /root/.autodl-tunnel; date -u +%FT%TZ >> /root/.autodl-tunnel/boot-receipt.txt; }
[ -x /usr/local/bin/autodl-tunnel-loop ] && (setsid nohup /usr/local/bin/autodl-tunnel-loop > /dev/null 2>&1 < /dev/null &) 2> /dev/null
[ -x /usr/local/bin/autodl-tunnel-named-loop ] && (setsid nohup /usr/local/bin/autodl-tunnel-named-loop > /dev/null 2>&1 < /dev/null &) 2> /dev/null
EOF
    mv -f "$HOOK.new" "$HOOK"
    rm -f "$OLD_HOOK"
}

stop_loop() {  # the patterns never occur in this script's own command line, so pkill cannot hit its caller
    pkill -f "bash /usr/local/bin/autodl-tunnel-loop" 2> /dev/null
    pkill -f "cloudflared tunnel --no-autoupdate .*--logfile /root/.autodl-tunnel/cf\.log" 2> /dev/null
    sleep 1
}

stop_named() {
    pkill -f "bash /usr/local/bin/autodl-tunnel-named-loop" 2> /dev/null
    pkill -f "cloudflared tunnel --no-autoupdate .*--logfile /root/.autodl-tunnel/named\.log" 2> /dev/null
    sleep 1
}

named_report() {  # how many edge connections the connector holds, where, and over which protocol (no secrets)
    echo "NAMED connections=$(grep -c 'Registered tunnel connection' "$STATE/named.log" 2> /dev/null)" \
        "$(grep -ho 'location=[a-z0-9]*' "$STATE/named.log" 2> /dev/null | sort -u | tr '\n' ' ')" \
        "$(grep -ho 'protocol=[a-z0-9]*' "$STATE/named.log" 2> /dev/null | sort -u | tr '\n' ' ')" \
        "$([ -s "$TOKEN_FILE" ] || echo "(no token file at $TOKEN_FILE)")" "$(cat "$STATE/named-gate.txt" 2> /dev/null)"
}

start_named() {
    stop_named; rm -f "$STATE/named-gate.txt"; : > "$STATE/named.log"
    (setsid nohup "$NLOOP" > /dev/null 2>&1 < /dev/null &)
    for i in $(seq 1 60); do
        grep -q 'Registered tunnel connection' "$STATE/named.log" 2> /dev/null && break
        grep -q '^no gateway' "$STATE/named-gate.txt" 2> /dev/null && break
        sleep 1
    done
    sleep 5; named_report
}

case ${1:-} in
install)
    mkdir -p "$STATE"
    binary_ok || fetch "${2:-}" || exit 3
    write_loop
    stop_loop; rm -f "$STATE/host.txt"
    (setsid nohup "$LOOP" > /dev/null 2>&1 < /dev/null &)
    for i in $(seq 1 90); do [ -s "$STATE/host.txt" ] && break; sleep 1; done
    echo "TUNNEL $(cat "$STATE/host.txt" 2> /dev/null || echo NONE)"
    start_named ;;
named)
    mkdir -p "$STATE"
    binary_ok || fetch "${2:-}" || exit 3
    write_loop
    start_named ;;
status)
    echo "TUNNEL $(cat "$STATE/host.txt" 2> /dev/null || echo NONE)"
    echo "HOOK $([ -f "$HOOK" ] && echo present || echo MISSING) $HOOK; last boot $(tail -1 "$STATE/boot-receipt.txt" 2> /dev/null || echo none)"
    named_report
    pgrep -fa "autodl-tunnel|cloudflared tunnel" | cut -c1-140 ;;
stop)
    stop_loop; stop_named; echo STOPPED ;;
report-setup)
    repo=${2:?OWNER/REPO}
    mkdir -p "$STATE"; chmod 700 "$STATE"
    [ -f "$STATE/relay_key" ] || ssh-keygen -q -t ed25519 -N "" -C "autodl-tunnel $(hostname) $(date +%F)" -f "$STATE/relay_key"
    cat > "$STATE/report.sh" <<EOF
#!/usr/bin/env bash
# Publish the current tunnel name to branch tunnel-\$(hostname) of $repo (one file, force-pushed).
W=$STATE/relay-work
export GIT_SSH_COMMAND="ssh -i $STATE/relay_key -o IdentitiesOnly=yes -o BatchMode=yes -o StrictHostKeyChecking=accept-new -o UserKnownHostsFile=$STATE/known_hosts_github -o ConnectTimeout=20"
mkdir -p "\$W" && cd "\$W" || exit 1
[ -d .git ] || git init -q
git config user.name "autodl-tunnel"; git config user.email "autodl-tunnel@localhost"
echo "\${1:?name} \$(date -u +%FT%TZ)" > host.txt
git add host.txt
git commit -q --amend -m "tunnel name" 2> /dev/null || git commit -q -m "tunnel name"
for url in git@github.com:$repo.git ssh://git@ssh.github.com:443/$repo.git; do
    git push -q -f "\$url" HEAD:refs/heads/tunnel-\$(hostname) && { echo "reported \$(date -u +%FT%TZ) via \$url"; exit 0; }
done
echo "report failed \$(date -u +%FT%TZ)"; exit 1
EOF
    chmod 700 "$STATE/report.sh"
    echo "PUBKEY $(cat "$STATE/relay_key.pub")" ;;
uninstall)
    stop_loop; stop_named; rm -f "$HOOK" "$OLD_HOOK" "$LOOP" "$NLOOP" "$BIN" "$STATE/relay_key" "$STATE/relay_key.pub" "$STATE/report.sh"
    python3 -c 'import shutil; shutil.rmtree("/root/.autodl-tunnel/relay-work", ignore_errors=True)' 2> /dev/null ||
        /root/miniconda3/bin/python -c 'import shutil; shutil.rmtree("/root/.autodl-tunnel/relay-work", ignore_errors=True)'
    echo UNINSTALLED ;;
*)
    awk 'NR > 1 && /^set -u/ {exit} NR > 1' "$0"; exit 2 ;;
esac
