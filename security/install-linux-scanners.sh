#!/usr/bin/env bash
set -euo pipefail
umask 077

target=${1:?Provide a private bin directory}
profile=${2:-base}
[[ $# -le 2 && ( $profile == base || $profile == deep ) ]] || exit 64
mkdir -p -- "$target"
scratch="$(mktemp -d)"
trap 'rm -rf -- "$scratch"' EXIT

install_scanner() {
    local name=$1 url=$2 checksum=$3 archive="$scratch/scanner.tar.gz"
    curl --silent --show-error --fail --location --proto '=https' --proto-redir '=https' \
        --retry 2 --max-time 120 "$url" -o "$archive"
    printf '%s  %s\n' "$checksum" "$archive" | sha256sum --check
    tar -xzf "$archive" -C "$target" "$name"
}

install_scanner gitleaks \
    https://github.com/gitleaks/gitleaks/releases/download/v8.30.1/gitleaks_8.30.1_linux_x64.tar.gz \
    551f6fc83ea457d62a0d98237cbad105af8d557003051f41f3e7ca7b3f2470eb
if [[ $profile == deep ]]; then
    install_scanner trufflehog \
        https://github.com/trufflesecurity/trufflehog/releases/download/v3.100.1/trufflehog_3.100.1_linux_amd64.tar.gz \
        b2460688116f29ce33f1afe16d14fef3fa3db928e74ba55a6c9fed392c60ad69
fi
