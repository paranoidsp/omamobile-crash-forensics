<!-- SPDX-License-Identifier: MIT -->
# omamobile-crash-forensics

Evidence for kernel, GPU and firmware crashes on a phone, including the worst kind: an instant hard reset (a watchdog bite, or a firmware PS_HOLD drop) that loses RAM and the page cache within milliseconds of the first sign of trouble. It answers the next morning's questions: what did the GPU do just before, which process was using it, did the modem crash at the same moment, and how did each boot end.

It is device-agnostic. Per-SoC knowledge (extra log patterns, the GPU device, PMIC reset-reason registers) lives in profiles selected by the device tree's `compatible` strings, and device packages can add files in `/usr/lib/omamobile/crash-forensics.d/`.

**Status: testing, community package (paranoidsp).** Written for the OnePlus 7 and 7T (SM8150, Adreno 640), where a GPU fault followed by `hangcheck recover!` was followed 10 ms later by a full SoC reset (problem log `docs/problems/2026-12-19-adreno-gpu-fault-ps-hold.md` in [paranoidsp/mobile-os](https://github.com/paranoidsp/mobile-os)). The offline tests pass on x86. It has not yet run on a phone. Written with an AI assistant; a human `Signed-off-by` from the owner is pending.

## What it does

| Piece | How | Why this way |
| --- | --- | --- |
| Kernel fault log | `omamobile-crash-watch.service` follows `/dev/kmsg`. Lines that match `KMSG_MATCH` (drm/GPU/IOMMU/SMMU/remoteproc/watchdog/oops/thermal, plus the profile's) go **first to `/dev/pmsg0`**, then to `kmsg.log`. The disk write is batched, with one `fsync` per second, or within 0.25 s after a `KMSG_EVENT` line. Storms are rate-limited, and the number dropped is recorded. | `pmsg` is the pstore ramoops region. A write there is a memcpy into RAM that survives a warm or PS_HOLD reset, if the SoC keeps DDR powered. The next boot reads it back as `pmsg-ramoops-0`. That is the one path faster than a 10 ms reset. A disk `fsync` per line would turn a fault storm into an I/O storm. |
| GPU devcoredumps | drm/msm (and other GPU drivers) publish the full GPU state as `/sys/class/devcoredump/devcdN` on a hang, and on a stall-on-fault SMMU fault. The watcher saves it as soon as it sees the fault line. The udev rule (`omamobile-crash-devcoredump@devcdN.service`) and a one-minute scan are backstops. Each dump is gzip-compressed, `fsync`ed as it streams, and capped at `DEVCD_MAX_MB`. It then gets `meta.txt` (sha256, driver, read time) and `context.txt`. Finally the dump is freed (written to). | The kernel drops a devcoredump after 5 minutes. drm/msm keeps only **one** crash state until that dump is freed, so freeing it promptly is what lets the next fault be captured. Remoteproc and Wi-Fi dumps are not kept (`DEVCD_MATCH`), because they are large and hold firmware RAM. |
| Context per dump | The software versions (`pacman -Q`, cached once per boot), the kernel cmdline (serial numbers and MACs redacted), the msm/qcom_scm module parameters, and the `environment.d` graphics settings. Also: the processes holding `/dev/dri/*` with **only** their graphics/session variables (`FD_*`, `MESA_*`, `GBM_*`, `LIBGL_*`, ...). Then devfreq, runtime PM, thermal, battery and remoteproc states, the last 120 telemetry rows, and the last 200 kernel lines. | It is enough to file a Mesa or kernel bug, and to tell a GPU-only reset from one where the modem crashed at the same moment. It never copies a whole environment, which is where tokens live. |
| How each boot ended | `omamobile-crash-boot.service` runs at boot and writes one row per boot to `boots.tsv`, plus `boots/<ts>-<boot>/`. That covers the end class (`clean` from a shutdown marker its ExecStop writes; `panic`; `reboot-no-shutdown` when the console ends in `reboot: Restarting system` without the marker; `unclean` otherwise), the uptime at death (newest of pmsg telemetry, journal, and fault-window telemetry files if a fault wrote any; with no disk telemetry it comes from pmsg or the journal), and the PMIC reset registers (profile `RESET_REGS`, read-only via regmap debugfs). It also records the pstore records (copied, since `systemd-pstore` archives them flat and overwrites), the previous boot's GPU events and dumps, and its last event, journal line and console line. | A reset leaves no log of itself. The next boot is the only place to record it. |
| GPU telemetry | Every `TELEMETRY_INTERVAL` (1 s) the watcher takes one row: GPU devfreq `cur_freq`, GPU runtime-PM state and active %, GPU/CPU/max temperature, battery mV/mA/%, MemAvailable, load, and remoteproc states. Rows go to a RAM ring (the last `TELEMETRY_RING_SECONDS`, 120 s) and to pmsg, **and nothing else: routine telemetry never touches the disk**. When a fault happens (a `KMSG_EVENT` line, a kept devcoredump, or a `FAULT_STATE` change such as a remoteproc going `crashed`), the ring is written to `telemetry/<boot>-fNN-pre.tsv` with one fsync, then rows go to `...-fNN-post.tsv` (one fsync per `TELEMETRY_POST_FLUSH` = 5 s) for `TELEMETRY_POST_SECONDS` (30 s), then it is RAM-only again. A fault inside the window extends it (up to `TELEMETRY_POST_MAX_SECONDS`), and a new window needs `TELEMETRY_DUMP_MIN_GAP` s of quiet, so a storm is not an I/O storm. Matched kernel fault lines are still written to disk promptly (they are rare). | Only software state is read: `cur_freq` is the driver's cached value, and the active % comes from runtime-PM counters. **Nothing here wakes the GPU.** Measured cost: see the decision record. |
| Journal | `journald.conf.d/50-omamobile-crash-forensics.conf`: `Storage=persistent`. | The previous boot's journal is read at the next boot. |

Disk use is bounded. `TOTAL_MAX_MB` (256) caps everything, and the oldest dumps, then boot records, then telemetry files go first. There is also `DEVCD_KEEP` (20), `BOOTS_KEEP` (40), `TELEMETRY_KEEP_FILES` (20), and rotated `kmsg.log`/`events.log`/`boots.tsv`. Everything is under `/var/lib/mobile-os/crash` (`0700`, root). Nothing touches a block device or modem storage, and nothing is written to the kernel unless you set `SET_PARAMS`.

## Files

```
/var/lib/mobile-os/crash/
  boots.tsv                      one row per boot (header: first line)
  boots/<ts>-<boot8>/            summary.txt, pstore/ (copies), reset-regs.txt, prev-journal-tail.txt, prev-pmsg-tail.txt, cmdline
  kmsg.log, events.log           matched kernel lines, fault events (with boot id and uptime)
  telemetry/<ts>-<boot8>-fNN-pre.tsv, -post.tsv   rows around fault NN only (columns in the header line)
  gpu/<ts>-<boot8>-devcdN/       devcoredump.gz, meta.txt, context.txt
  current-boot, clean-shutdown/  boot bookkeeping
```

`omamobile-crash status` shows what is there. `omamobile-crash config` prints the effective settings.

## Install (a phone running omamobile)

```sh
# build (arch any: on the phone, or on any Arch machine; check() runs the offline tests)
cd packages/omamobile-crash-forensics && makepkg -f
sudo pacman -U omamobile-crash-forensics-*-any.pkg.tar.zst   # enables and starts both units
omamobile-crash status
systemctl is-active omamobile-crash-watch.service omamobile-crash-boot.service
ls -l /dev/pmsg0 /sys/fs/pstore          # pmsg present = reset-proof channel on
```

Verify it end to end without a crash: `sudo sh -c 'echo "<4>drm test: gpu fault test line" > /dev/kmsg'`. Within a second the line is in `/var/lib/mobile-os/crash/kmsg.log` and `events.log`. A clean `reboot` then shows up as `clean` in `boots.tsv`.

To remove it, run `sudo pacman -R omamobile-crash-forensics`; the data in `/var/lib/mobile-os/crash` stays. Design rule (KV, 2026-12-19): telemetry stays in RAM and goes to disk only around faults. To turn telemetry off, set `TELEMETRY_ENABLE=0` in `/etc/omamobile/crash-forensics.conf` and restart the watcher.

## Reading the evidence

- After an unexpected reboot, look at the last row of `boots.tsv`. If `prev_end` is `unclean`, the uptime and the last event say when and after what. Then open `boots/<newest>/`: `prev-pmsg-tail.txt` holds the last telemetry rows and kernel lines written into RAM before the reset, and `pstore/console-ramoops-0` holds the kernel console.
- A GPU hang or fault that recovered appears as `gpu/<…>/`. `zcat devcoredump.gz | less` shows the registers, ring buffers, the faulting IOVA and page-table walk, and the comm and cmdline of the faulting task.
- On the profile's phones, `reset_regs` `poff=0200` means PS_HOLD (firmware) and `fault=` non-zero means a PMIC fault (UVLO/OVLO). A normal reboot also reads `poff=0200`, so the end class decides, not the registers alone.

## Adding a device

Add `share/profiles/<compatible>.conf`, named after the most specific `compatible` string that describes the hardware (the SoC for GPU and PMIC knowledge, the board for board quirks). The SoC profile is read first, so a board profile can override it. Use `KEY+='|pattern'` to extend a regex. Set `GPU_DEVICE` when the GPU's devfreq node is not called `*gpu*`. Set `RESET_REGS` if the PMIC's reset reason is readable via regmap debugfs. Run `test/all`.
