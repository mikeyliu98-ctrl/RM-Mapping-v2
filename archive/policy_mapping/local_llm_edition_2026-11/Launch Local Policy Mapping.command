#!/bin/bash
set -eu
edition="$(cd "$(dirname "$0")" && pwd -P)"
cd "$edition/.."

python="policy_mapping_workflow/v2.0/.venv-macos/bin/python"
if ! [ -x "$python" ] || ! "$python" -c 'import sys; assert sys.version_info[:2] == (3, 12)' 2>/dev/null; then
    manifest="$edition/python-runtime.json"
    platform="darwin-$(uname -m)"
    version="$(/usr/bin/plutil -extract version raw -o - "$manifest")"
    runtime="$edition/runtime"
    install="$runtime/cpython-$version-$platform"
    python="$install/python/bin/python3"
    if ! [ -x "$python" ]; then
        url="$(/usr/bin/plutil -extract "platforms.$platform.url" raw -o - "$manifest")"
        sha="$(/usr/bin/plutil -extract "platforms.$platform.sha256" raw -o - "$manifest")"
        filename="$(/usr/bin/plutil -extract "platforms.$platform.filename" raw -o - "$manifest")"
        mkdir -p "$runtime"
        stage="$(mktemp -d "$runtime/python-setup.XXXXXXXX")"
        trap 'rm -rf "$stage"' EXIT
        manual="$runtime/downloads/$filename"
        archive="$manual"
        if ! [ -f "$archive" ]; then
            archive="$stage/python.tar.gz"
            echo "Downloading portable Python $version from the pinned release..."
            if ! /usr/bin/curl -q --fail --location --retry 2 --output "$archive" "$url"; then
                echo "Python download failed. Save $url to $manual, then rerun setup." >&2
                exit 1
            fi
        fi
        actual="$(/usr/bin/shasum -a 256 "$archive")"
        if [ "${actual%% *}" != "$sha" ]; then
            echo "Portable Python archive checksum mismatch. Replace the file at $manual with the exact release archive." >&2
            exit 1
        fi
        /usr/bin/tar -xzf "$archive" -C "$stage"
        test -x "$stage/python/bin/python3"
        mkdir -p "$install"
        if ! [ -x "$python" ]; then mv "$stage/python" "$install/"; fi
        rm -rf "$stage"
        trap - EXIT
    fi
fi
exec "$python" -m local_LLM_policy_mapping.bootstrap "$@"
