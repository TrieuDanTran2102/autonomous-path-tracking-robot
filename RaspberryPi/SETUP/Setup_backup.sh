#!/usr/bin/env bash
# =============================================================================
# Setup_backup.sh - Cài đặt nhanh môi trường cho Raspberry Pi (bản rút gọn)
#
# Cách dùng (chạy bằng user thường, KHÔNG dùng sudo):
#   chmod +x Setup_backup.sh
#   ./Setup_backup.sh
# =============================================================================

set -uo pipefail

# ----------------------------- CẤU HÌNH (sửa tại đây) ------------------------
WORKSPACE_DIR="$HOME/Workspace"
VENV_DIR="$WORKSPACE_DIR/venv"

# Gói apt cần cài (thêm/bớt tùy ý)
APT_PACKAGES=(
  git
  curl
  vim
  htop
  tmux
  i2c-tools
  python3-opencv
  python3-gpiozero
)

# Gói pip cần cài vào venv (thêm/bớt tùy ý)
PIP_PACKAGES=(
  requests
  numpy
  flask
  pyserial
)

# ----------------------------- HÀM TIỆN ÍCH ----------------------------------
APT_OK=();  APT_FAIL=()
PIP_OK=();  PIP_FAIL=()

step() { echo -e "\n\e[1;34m==> $*\e[0m"; }
log()  { echo -e "\e[1;32m[+]\e[0m $*"; }
warn() { echo -e "\e[1;33m[!]\e[0m $*"; }
err()  { echo -e "\e[1;31m[x]\e[0m $*"; }

if [[ $EUID -ne 0 ]]; then
  SUDO="sudo"
else
  SUDO=""
fi

# ----------------------------- CÁC BƯỚC --------------------------------------
create_workspace() {
  step "Tạo thư mục Workspace"
  if [[ -d "$WORKSPACE_DIR" ]]; then
    log "Đã tồn tại: $WORKSPACE_DIR"
  else
    mkdir -p "$WORKSPACE_DIR" && log "Đã tạo: $WORKSPACE_DIR" \
      || { err "Không tạo được $WORKSPACE_DIR"; exit 1; }
  fi
}

update_apt() {
  step "Cập nhật apt"
  if $SUDO apt-get update -y; then
    log "Cập nhật apt xong"
  else
    warn "Cập nhật apt gặp lỗi (kiểm tra mạng?)"
  fi
}

check_python() {
  step "Kiểm tra python và pip"
  if command -v python3 >/dev/null 2>&1; then
    log "Đã có: $(python3 --version)"
  else
    warn "Chưa có python3, đang cài..."
    $SUDO apt-get install -y python3 && log "Cài python3 xong" || err "Cài python3 thất bại"
  fi

  if command -v pip3 >/dev/null 2>&1; then
    log "Đã có: $(pip3 --version | cut -d' ' -f1-2)"
  else
    warn "Chưa có pip3, đang cài..."
    $SUDO apt-get install -y python3-pip && log "Cài pip3 xong" || err "Cài pip3 thất bại"
  fi
}

setup_venv() {
  step "Cài môi trường ảo venv tại $VENV_DIR"
  if ! python3 -c "import venv, ensurepip" >/dev/null 2>&1; then
    warn "Thiếu python3-venv, đang cài..."
    $SUDO apt-get install -y python3-venv || { err "Không cài được python3-venv"; return 1; }
  fi

  if [[ -x "$VENV_DIR/bin/python" ]]; then
    log "venv đã tồn tại, bỏ qua bước tạo"
  else
    python3 -m venv --system-site-packages "$VENV_DIR" \
      && log "Đã tạo venv" \
      || { err "Tạo venv thất bại"; return 1; }
  fi
}

install_apt_packages() {
  step "Cài các gói apt"
  local pkg
  for pkg in "${APT_PACKAGES[@]}"; do
    if dpkg -s "$pkg" >/dev/null 2>&1; then
      log "Đã có sẵn: $pkg"
      APT_OK+=("$pkg")
    elif $SUDO apt-get install -y "$pkg" >/dev/null 2>&1; then
      log "Cài xong: $pkg"
      APT_OK+=("$pkg")
    else
      err "Cài thất bại: $pkg"
      APT_FAIL+=("$pkg")
    fi
  done
}

install_pip_packages() {
  step "Cài các gói pip vào venv"
  if [[ ! -x "$VENV_DIR/bin/pip" ]]; then
    err "Không tìm thấy pip trong venv, bỏ qua bước này"
    PIP_FAIL=("${PIP_PACKAGES[@]}")
    return 1
  fi

  "$VENV_DIR/bin/pip" install --upgrade pip >/dev/null 2>&1 && log "Đã nâng cấp pip trong venv"

  local pkg
  for pkg in "${PIP_PACKAGES[@]}"; do
    if "$VENV_DIR/bin/pip" install "$pkg" >/dev/null 2>&1; then
      log "Cài xong bằng pip: $pkg"
      PIP_OK+=("$pkg")
    else
      warn "pip thất bại: $pkg -> thử cài bằng apt"
      if install_pip_pkg_via_apt "$pkg"; then
        PIP_OK+=("$pkg (qua apt)")
      else
        err "Cài thất bại cả pip lẫn apt: $pkg"
        PIP_FAIL+=("$pkg")
      fi
    fi
  done
}

# Thử cài gói pip bằng apt: tên gói "xyz" -> python3-xyz
install_pip_pkg_via_apt() {
  local name apt_name
  name="${1%%[<>=!~\[ ]*}"                       # bỏ phần phiên bản, vd: numpy>=1.2 -> numpy
  apt_name="python3-$(echo "$name" | tr '[:upper:]_' '[:lower:]-')"

  if dpkg -s "$apt_name" >/dev/null 2>&1; then
    log "Đã có sẵn bằng apt: $apt_name"
    return 0
  fi
  if $SUDO apt-get install -y "$apt_name" >/dev/null 2>&1; then
    log "Cài xong bằng apt: $apt_name"
    return 0
  fi
  err "apt cũng thất bại: $apt_name"
  return 1
}

print_summary() {
  step "HOÀN TẤT"
  echo "Workspace : $WORKSPACE_DIR"
  echo "Venv      : $VENV_DIR   (kích hoạt: source $VENV_DIR/bin/activate)"
  echo
  echo -e "\e[1;32mAPT thành công (${#APT_OK[@]}):\e[0m ${APT_OK[*]:-không có}"
  echo -e "\e[1;31mAPT thất bại  (${#APT_FAIL[@]}):\e[0m ${APT_FAIL[*]:-không có}"
  echo -e "\e[1;32mPIP thành công (${#PIP_OK[@]}):\e[0m ${PIP_OK[*]:-không có}"
  echo -e "\e[1;31mPIP thất bại  (${#PIP_FAIL[@]}):\e[0m ${PIP_FAIL[*]:-không có}"
}

# ----------------------------- MAIN ------------------------------------------
create_workspace
update_apt
check_python
setup_venv
install_apt_packages
install_pip_packages
print_summary