#!/usr/bin/env bash
# Publish each new Cloudflare tunnel address of this AutoDL node as an empty FILE NAME in the region's file storage
# (/root/autodl-fs), so the workstation reads it on the AutoDL console's File Storage page over port 443 after every
# power-on: no SSH path, hotspot or extra key is needed once this is installed. It installs
# /root/.autodl-tunnel/report.sh, which the tunnel loop of scripts/autodl_tunnel_node.sh runs with the new
# https://<name>.trycloudflare.com address each time the tunnel starts.
#
# The file is named <container hostname>--<tunnel name>--<UTC time>, e.g.
#   autodl-container-17e046ade7-4ffa9c48--four-positions-rebel-demand--20261123T0158Z
# The hostname is read when the tunnel starts, so a custom image saved from this node (AutoDL's Save Image keeps the whole
# system disk: the boot hook, cloudflared and this report.sh) gives every new instance its own file automatically.
#
# Usage on the node (once, after autodl_tunnel_node.sh install):  bash scripts/autodl_tunnel_fs_name.sh install
# Environment (tests): AUTODL_FS, TUNNEL_STATE, TUNNEL_HOSTNAME
set -u
FS=${AUTODL_FS:-/root/autodl-fs}
STATE=${TUNNEL_STATE:-/root/.autodl-tunnel}
case ${1:-} in
install)
    [ -d "$FS" ] || { echo "no $FS: initialise this region's file storage in the AutoDL console first" >&2; exit 2; }
    mkdir -p "$STATE" "$FS/tunnel-names"
    cat > "$STATE/report.sh" << EOF
#!/usr/bin/env bash
# Called by the tunnel loop with the new tunnel address; keeps exactly one empty file per container, named after it.
name=\${1#https://}; name=\${name%%.trycloudflare.com}
host=\${TUNNEL_HOSTNAME:-\$(hostname)}
mkdir -p "$FS/tunnel-names"
rm -f "$FS/tunnel-names/\$host--"*
touch "$FS/tunnel-names/\$host--\$name--\$(date -u +%Y%m%dT%H%MZ)"
EOF
    chmod 700 "$STATE/report.sh"
    if [ -s "$STATE/host.txt" ]; then "$STATE/report.sh" "$(cut -d' ' -f1 "$STATE/host.txt")"; fi
    ls "$FS/tunnel-names" ;;
*)
    awk 'NR > 1 && /^set -u/ {exit} NR > 1' "$0"; exit 2 ;;
esac
