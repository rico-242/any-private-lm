#!/bin/sh
# Run on Linux with dpkg-deb, curl and GNU tar. An optional second argument
# supplies the exact upstream release archive for an offline build.
set -eu
repo=$(CDPATH='' cd -- "$(dirname -- "$0")/.." && pwd)
out=${1:-"$PWD"}
stage=$(mktemp -d)
trap 'rm -rf "$stage"' EXIT
archive=${2:-"$stage/rpc.tar.gz"}
if [ "$#" -lt 2 ]; then
    curl -fLsS --retry 3 -o "$archive" https://github.com/ggml-org/llama.cpp/releases/download/b11157/llama-b11157-bin-ubuntu-x64.tar.gz
fi
printf '%s  %s\n' 2f1ffa8f67db729a8f11f423b65f856e4427a68f982b9abaa6bf08d8da8bac95 "$archive" | sha256sum -c -
pkg=$stage/root
app=$pkg/usr/lib/any-private-lm
mkdir -p "$app/privatelm_worker" "$app/rpc" "$pkg/DEBIAN" "$out"
tar -xzf "$archive" -C "$stage"
native=$stage/llama-b11157
cp -a "$native"/libggml*.so* "$native/ggml-rpc-server" "$app/rpc/"
cp -a "$native"/libllama.so* "$native"/libllama-common.so* "$native"/libmtmd.so* "$native/libllama-server-impl.so" "$native/llama-server" "$app/rpc/"
install -m644 "$repo"/privatelm_worker/*.py "$app/privatelm_worker/"
install -Dm644 "$native/LICENSE" "$pkg/usr/share/doc/any-private-lm/LICENSE-llama.cpp"
install -Dm755 "$repo/linux/any-private-lm" "$pkg/usr/bin/any-private-lm"
install -Dm644 "$repo/linux/any-private-lm.desktop" "$pkg/usr/share/applications/any-private-lm.desktop"
cat > "$pkg/DEBIAN/control" <<'EOF'
Package: any-private-lm
Version: 0.4.0-1
Architecture: amd64
Section: net
Priority: optional
Maintainer: rico-242 <rico-242@users.noreply.github.com>
Depends: python3 (>= 3.10), python3-psutil, python3-zeroconf (>= 0.132), python3-qrcode, python3-platformdirs, python3-filelock, libc6 (>= 2.34), libstdc++6 (>= 12), libgcc-s1, libgomp1
Description: Desktop inference master for PrivateLM phone clusters
 Loads a desktop GGUF with llama.cpp and offloads layers to phone and computer workers.
EOF
chmod 755 "$pkg" "$pkg/DEBIAN"
dpkg-deb --root-owner-group --build "$pkg" "$out/any-private-lm_0.4.0-1_amd64.deb"
