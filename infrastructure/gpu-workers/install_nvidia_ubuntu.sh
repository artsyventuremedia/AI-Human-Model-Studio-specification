#!/usr/bin/env bash
# Install NVIDIA driver + Docker + NVIDIA Container Toolkit on Ubuntu 22.04/24.04 GPU hosts.
# Idempotent: safe to re-run. Requires root. A reboot is required after a fresh driver install.
#
#   sudo ./install_nvidia_ubuntu.sh            # auto-select recommended driver
#   sudo DRIVER_VERSION=570 ./install_nvidia_ubuntu.sh
set -euo pipefail

log()  { echo -e "\033[1;34m[ims-gpu]\033[0m $*"; }
warn() { echo -e "\033[1;33m[ims-gpu]\033[0m $*" >&2; }
die()  { echo -e "\033[1;31m[ims-gpu]\033[0m $*" >&2; exit 1; }

[[ $EUID -eq 0 ]] || die "Run as root (sudo)."
. /etc/os-release
[[ "${ID}" == "ubuntu" ]] || die "Only Ubuntu is supported by this script (found ${ID})."
case "${VERSION_ID}" in 22.04|24.04) ;; *) warn "Untested Ubuntu version ${VERSION_ID}; continuing." ;; esac

if ! lspci | grep -qi nvidia; then
  die "No NVIDIA PCI device detected. Is this a GPU host?"
fi

export DEBIAN_FRONTEND=noninteractive
apt-get update -y
apt-get install -y --no-install-recommends ca-certificates curl gnupg lsb-release pciutils ubuntu-drivers-common

# ---------------------------------------------------------------- driver
REBOOT_NEEDED=0
if command -v nvidia-smi >/dev/null 2>&1 && nvidia-smi >/dev/null 2>&1; then
  log "NVIDIA driver already working: $(nvidia-smi --query-gpu=driver_version --format=csv,noheader | head -1)"
else
  if [[ -n "${DRIVER_VERSION:-}" ]]; then
    log "Installing nvidia-driver-${DRIVER_VERSION}-server"
    apt-get install -y "nvidia-driver-${DRIVER_VERSION}-server" || apt-get install -y "nvidia-driver-${DRIVER_VERSION}"
  else
    log "Installing recommended NVIDIA server driver (ubuntu-drivers)"
    ubuntu-drivers install --gpgpu
  fi
  REBOOT_NEEDED=1
fi

# ---------------------------------------------------------------- docker
if ! command -v docker >/dev/null 2>&1; then
  log "Installing Docker Engine"
  install -m 0755 -d /etc/apt/keyrings
  curl -fsSL https://download.docker.com/linux/ubuntu/gpg | gpg --dearmor --yes -o /etc/apt/keyrings/docker.gpg
  chmod a+r /etc/apt/keyrings/docker.gpg
  echo "deb [arch=$(dpkg --print-architecture) signed-by=/etc/apt/keyrings/docker.gpg] https://download.docker.com/linux/ubuntu ${VERSION_CODENAME} stable" \
    > /etc/apt/sources.list.d/docker.list
  apt-get update -y
  apt-get install -y docker-ce docker-ce-cli containerd.io docker-buildx-plugin docker-compose-plugin
  systemctl enable --now docker
else
  log "Docker already installed: $(docker --version)"
fi

# ---------------------------------------------------------------- NVIDIA Container Toolkit
if ! dpkg -s nvidia-container-toolkit >/dev/null 2>&1; then
  log "Installing NVIDIA Container Toolkit"
  curl -fsSL https://nvidia.github.io/libnvidia-container/gpgkey \
    | gpg --dearmor --yes -o /usr/share/keyrings/nvidia-container-toolkit-keyring.gpg
  curl -s -L https://nvidia.github.io/libnvidia-container/stable/deb/nvidia-container-toolkit.list \
    | sed 's#deb https://#deb [signed-by=/usr/share/keyrings/nvidia-container-toolkit-keyring.gpg] https://#g' \
    > /etc/apt/sources.list.d/nvidia-container-toolkit.list
  apt-get update -y
  apt-get install -y nvidia-container-toolkit
else
  log "NVIDIA Container Toolkit already installed"
fi
nvidia-ctk runtime configure --runtime=docker
systemctl restart docker

# ---------------------------------------------------------------- verification
if [[ $REBOOT_NEEDED -eq 1 ]]; then
  warn "Driver installed. REBOOT the host, then re-run this script to verify GPU access in containers."
  exit 0
fi

log "Verifying GPU access from a container"
if docker run --rm --gpus all nvidia/cuda:12.4.1-base-ubuntu22.04 nvidia-smi; then
  log "GPU container runtime OK."
else
  die "Container could not access the GPU. Check 'nvidia-ctk runtime configure' and the docker daemon logs."
fi
