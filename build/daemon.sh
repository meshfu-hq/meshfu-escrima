#!/bin/sh
# Builds the LoRaHAM daemon (with RadioLib) and its CH341 library from the archives in vendor/, inside the image's
# build stage. The library is built with the LoRaHAM build script's own compile command: that script builds it only
# from a git checkout of the locked commit, and vendor/ holds that commit's source as an archive.
set -eu
cd /src
tar -xzf radiolib-72be77daf.tar.gz
tar -xzf loraham-daemon-5da6ab7-git.tar.gz
mkdir -p ch341 && tar -xzf libch341-745bd06-git.tar.gz -C ch341
cmake -S RadioLib -B RadioLib/build -DCMAKE_BUILD_TYPE=Release >/dev/null
make -C RadioLib/build -j"$(nproc)" >/dev/null
D=/src/LoRaHAM_Daemon/loraham_daemon
"$D/build.sh" --radiolib-dir /src/RadioLib --output /out/bin/loraham_daemon
/out/bin/loraham_daemon --help 2>&1 | grep -q -- --usb-serial || { echo "the daemon has no --usb-serial option" >&2; exit 1; }
PINEDIO_COMMIT=$(sed -n "s/^PINEDIO_COMMIT=//p" /src/LoRaHAM_Daemon/.github/ci/libpinedio.lock)
[ -n "$PINEDIO_COMMIT" ] || { echo "no PINEDIO_COMMIT in the lock file" >&2; exit 1; }
P=/src/ch341/libch341-spi-userspace
mkdir -p /out/bin/lib
cc -std=gnu11 -O2 -g -fPIC -shared -D_FORTIFY_SOURCE=2 -fstack-protector-strong -Wl,-z,relro,-z,now,-z,noexecstack \
   "-DLORAHAM_CH341_PIN=\"$PINEDIO_COMMIT\"" -I"$P" -I"$D" -o /out/bin/lib/libloraham-ch341.so \
   "$P/libpinedio-usb.c" "$D/ch341_adapter.c" "$D/ch341_monitor.c" -lusb-1.0 -pthread
echo "built: $(ls /out/bin /out/bin/lib | tr '\n' ' ')"
