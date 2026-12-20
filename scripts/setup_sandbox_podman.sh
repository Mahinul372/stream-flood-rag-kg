#!/bin/sh
# Sandbox-only container setup (this VM: userns-mapped root, no
# /dev/fuse, keyctl + bridge netns blocked, one apt mirror dead).
# On a normal Docker machine none of this is needed: use
# `docker compose up` with docker-compose.yml alone.
set -eu
cat > /tmp/ubuntu-only.sources <<'EOF'
Types: deb
URIs: http://azure.archive.ubuntu.com/ubuntu
Suites: noble noble-updates noble-security
Components: main restricted universe multiverse
Signed-By: /usr/share/keyrings/ubuntu-archive-keyring.gpg
EOF
export DEBIAN_FRONTEND=noninteractive
apt-get -o Dir::Etc::sourcelist=/tmp/ubuntu-only.sources \
        -o Dir::Etc::sourceparts=- -o Acquire::Retries=2 update -qq
apt-get -o Dir::Etc::sourcelist=/tmp/ubuntu-only.sources \
        -o Dir::Etc::sourceparts=- install -y -qq podman podman-compose
mkdir -p /etc/containers "$HOME/podman-vfs"
cat > /etc/containers/storage.conf <<EOF
[storage]
driver = "vfs"
graphroot = "$HOME/podman-vfs"
runroot = "/run/containers/storage"
EOF
cat > /usr/local/bin/crun-nokeyring <<'EOF'
#!/bin/sh
out=""
for a in "$@"; do
  out="$out
$a"
  if [ "$a" = "create" ] || [ "$a" = "run" ]; then
    out="$out
--no-new-keyring"
  fi
done
set --
IFS='
'
for a in $out; do [ -n "$a" ] && set -- "$@" "$a"; done
exec /usr/bin/crun "$@"
EOF
chmod +x /usr/local/bin/crun-nokeyring
cat > /etc/containers/containers.conf <<'EOF'
[engine]
cgroup_manager = "cgroupfs"
runtime = "crun-nokeyring"
[engine.runtimes]
crun-nokeyring = ["/usr/local/bin/crun-nokeyring"]
EOF
podman --version
podman-compose --version
