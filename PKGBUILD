# SPDX-License-Identifier: MIT
# Crash forensics for phones whose kernel or firmware may reset them without
# a trace: kernel fault lines kept on disk and in pstore pmsg, GPU
# devcoredumps saved before they expire, how each boot ended, and a 1 Hz
# GPU/thermal/battery trail. Device-agnostic; per-SoC profiles in share/profiles.
pkgname=omamobile-crash-forensics
pkgver=$(cat "${startdir:-.}/version")
pkgrel=3
pkgdesc="Omamobile crash forensics: kernel fault log (fsync + pstore pmsg), GPU devcoredump capture, per-boot reset record, GPU telemetry"
arch=(any)
url="https://github.com/paranoidsp/omamobile-crash-forensics"
license=(MIT)
depends=(python systemd)
optdepends=('pacman: package versions in the crash context')
backup=(etc/omamobile/crash-forensics.conf)
install=omamobile-crash-forensics.install

check() {
  "$startdir/test/all"
}

package() {
  "$startdir/install" "$pkgdir"
}
