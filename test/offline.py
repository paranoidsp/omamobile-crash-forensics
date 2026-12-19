#!/usr/bin/env python3
# SPDX-License-Identifier: MIT
"""Offline tests for omamobile-crash on any machine (x86 too): a fake /dev/kmsg stream,
fake devcoredump, sysfs, /proc, pstore, regmap and journalctl. Every fixture is synthetic.
  test/offline.py STAGED_ROOT     (the ./install DESTDIR)"""
import atexit
import gzip
import hashlib
import os
import shutil
import subprocess
import sys
import tempfile

ROOT = sys.argv[1]
HERE = os.path.dirname(os.path.abspath(__file__))
BIN = os.path.join(ROOT, "usr/bin/omamobile-crash")
SHARE = os.path.join(ROOT, "usr/share/omamobile-crash-forensics")
T = os.environ.get("CRASH_TEST_DIR") or tempfile.mkdtemp(prefix="crash-test-")
if not os.environ.get("CRASH_TEST_DIR"):
    atexit.register(shutil.rmtree, T, True)
n_ok = 0


def ok(cond, what):
    global n_ok
    if not cond:
        print("not ok - %s" % what, file=sys.stderr)
        sys.exit(1)
    n_ok += 1
    print("ok - %s" % what)


def w(path, data, mode="w"):
    os.makedirs(os.path.dirname(path), exist_ok=True)
    with open(path, mode) as f:
        f.write(data)


def rd(path):
    with open(path, errors="replace") as f:
        return f.read()


def run(*args, conf_extra="", check=True):
    conf = os.path.join(T, "test.conf")
    w(conf, BASE_CONF + conf_extra)
    env = dict(os.environ, OMAMOBILE_CRASH_SHARE=SHARE, OMAMOBILE_CRASH_CONF=conf)
    r = subprocess.run([sys.executable, "-I", BIN] + list(args), env=env, capture_output=True, text=True, timeout=120)
    if check and r.returncode != 0:
        print(r.stdout, r.stderr, file=sys.stderr)
        ok(False, "omamobile-crash %s exits 0" % " ".join(args))
    return r


def set_boot(bid, up):
    w(T + "/boot_id", bid + "\n")
    w(T + "/uptime", "%.2f 100.00\n" % up)


S = T + "/sys"
BASE_CONF = """
STATE_DIR={t}/state
RUN_DIR={t}/run
KMSG={t}/kmsg
PMSG={t}/pmsg
DEVCD_DIR={s}/class/devcoredump
SYSFS={s}
GPU_DEVFREQ={s}/class/devfreq/*gpu*
GPU_DEVICE={s}/devices/platform/soc/2c00000.gpu
DT_COMPATIBLE={t}/compatible
ETC_CONF={t}/no-etc.conf
CONF_D={t}/conf.d
BOOT_ID_FILE={t}/boot_id
UPTIME_FILE={t}/uptime
PROC_STAT={t}/stat
CMDLINE={t}/cmdline
PROC_VERSION={t}/version
PROC={t}/proc
MEMINFO={t}/meminfo
LOADAVG={t}/loadavg
JOURNALCTL={t}/fake-journalctl
REGMAP_DIR={t}/regmap
PSTORE_DIRS='{t}/pstore-sys {t}/pstore-var'
PACKAGES=''
DEVCD_WAIT=1
""".format(t=T, s=S)

# --- fake system
w(T + "/compatible", "synthetic,phone\0qcom,sm8150\0")
set_boot("11111111-2222-3333-4444-555555555555", 200.0)
w(T + "/stat", "cpu 1 2 3\nbtime 1765000000\n")
w(T + "/cmdline", "console=ttyMSM0 androidboot.serialno=SECRETSERIAL123 qcom_scm.download_mode=0 debug\n")
w(T + "/version", "Linux version 7.0.0-synthetic (test) #1 SMP PREEMPT\n")
w(T + "/meminfo", "MemTotal: 7000000 kB\nMemFree: 1000000 kB\nMemAvailable: 4096000 kB\n")
w(T + "/loadavg", "1.25 0.80 0.50 2/300 4000\n")
gpu = S + "/devices/platform/soc/2c00000.gpu"
w(gpu + "/power/runtime_status", "active\n")
w(gpu + "/power/runtime_active_time", "5000\n")
w(gpu + "/power/runtime_suspended_time", "1000\n")
w(gpu + "/power/control", "auto\n")
os.makedirs(S + "/bus/platform/drivers/adreno", exist_ok=True)
os.symlink(S + "/bus/platform/drivers/adreno", gpu + "/driver")
os.makedirs(S + "/class/devfreq", exist_ok=True)
w(gpu + "/devfreq/2c00000.gpu/cur_freq", "585000000\n")
w(gpu + "/devfreq/2c00000.gpu/governor", "msm_adreno_tz\n")
os.symlink(gpu + "/devfreq/2c00000.gpu", S + "/class/devfreq/2c00000.gpu")
for i, (typ, temp) in enumerate([("gpu-top-thermal", 51000), ("cpu4-top-thermal", 47000), ("xo-thermal", 39000),
                                 ("ignored-zone", 99000)]):
    w(S + "/class/thermal/thermal_zone%d/type" % i, typ + "\n")
    w(S + "/class/thermal/thermal_zone%d/temp" % i, "%d\n" % temp)
bat = S + "/class/power_supply/qcom-battery"
w(bat + "/type", "Battery\n")
w(bat + "/voltage_now", "3987000\n")
w(bat + "/current_now", "-450000\n")
w(bat + "/capacity", "73\n")
w(S + "/class/remoteproc/remoteproc0/name", "4080000.remoteproc\n")
w(S + "/class/remoteproc/remoteproc0/state", "running\n")
rproc_dev = S + "/devices/platform/soc/4080000.remoteproc"
os.makedirs(S + "/bus/platform/drivers/qcom_q6v5_pas", exist_ok=True)
os.makedirs(rproc_dev, exist_ok=True)
os.symlink(S + "/bus/platform/drivers/qcom_q6v5_pas", rproc_dev + "/driver")
# a process holding the render node, with a secret in its environment
p = T + "/proc/4242"
w(p + "/comm", "testgl\n")
w(p + "/environ", "HOME=/home/u\0FD_MESA_DEBUG=sysmem\0GBM_ALWAYS_SOFTWARE=1\0API_TOKEN=supersecretvalue\0", "w")
os.makedirs(p + "/fd", exist_ok=True)
os.symlink("/dev/dri/renderD128", p + "/fd/7")
os.symlink("/usr/bin/testgl", p + "/exe")
# journalctl stand-in for the previous boot
w(T + "/fake-journalctl", "#!/bin/sh\necho '[ 4300.123456] synthetic systemd[1]: Started Something.'\n"
  "echo '[ 4310.400000] synthetic kernel: last journal line before the reset'\n")
os.chmod(T + "/fake-journalctl", 0o755)
# PM8150 regmap debugfs: '%04x: %02x' lines from 0
regs = {0x808: "03", 0x80a: "00", 0x80b: "00", 0x8c0: "41", 0x8c5: "02", 0x8c6: "00", 0x8c7: "80", 0x8c8: "40",
        0x8c9: "00", 0x8ca: "00"}
w(T + "/regmap/0-00/registers", "".join("%04x: %s\n" % (r, regs.get(r, "00")) for r in range(0, 0x900)))
w(T + "/pmsg", "")
os.makedirs(T + "/pstore-sys", exist_ok=True)
os.makedirs(T + "/pstore-var", exist_ok=True)


def devcd(name, failing, body):
    d = S + "/class/devcoredump/" + name
    w(d + "/data", body, "wb")
    os.symlink(failing, d + "/failing_device")
    return d


# --- config: profile by DT compatible, test file wins
r = run("config")
cfg = dict(l.split("=", 1) for l in r.stdout.splitlines() if "=" in l)
ok("a6xx" in cfg["KMSG_MATCH"] and cfg["KMSG_MATCH"].startswith("drm|"), "SoC profile qcom,sm8150 extends KMSG_MATCH")
ok(cfg["GPU_DEVICE"] == gpu, "the local file overrides the profile")
ok("profiles/qcom,sm8150.conf" in cfg["_LOADED"], "profile chosen from /proc/device-tree/compatible")

# --- watch: fake kmsg with a GPU fault + hangcheck, a GPU devcoredump and a remoteproc one
gpu_dump = ("---\nkernel: 7.0.0-synthetic\nmodule: msm\ncomm: testgl\nrevision: 640\n" +
            "".join("  - [0x%04x, 0x%08x]\n" % (i, i * 7) for i in range(30000))).encode()
devcd("devcd1", gpu, gpu_dump)
devcd("devcd2", rproc_dev, b"\x7fELF" + b"\0" * 5000)
w(T + "/kmsg", rd(os.path.join(HERE, "fixtures/kmsg.txt")))
run("watch", "--until-eof")
st = T + "/state"
klog = rd(st + "/kmsg.log")
ok("gpu fault: ttbr0" in klog and "hangcheck recover!" in klog and "fatal error received" in klog,
   "fault lines kept in kmsg.log")
ok("wlan0: associated" not in klog and "new high-speed USB" not in klog and "journald" not in klog,
   "unrelated kernel lines left out")
ok("SUBSYSTEM=platform" not in klog, "kmsg continuation lines ignored")
ev = rd(st + "/events.log")
ok("hangcheck recover!" in ev and "crash detected" in ev and "wlan0" not in ev, "fault events in events.log")
pm = rd(T + "/pmsg")
ok(pm.startswith("B 11111111 start") and "\nK [  180.000000] <4> adreno" in pm and "\nT " in pm,
   "pmsg gets the boot marker, matched lines and telemetry")
pm_rows = [l for l in pm.splitlines() if l.startswith("T ")]
f = pm_rows[-1].split()
ok(f[3] == "585" and f[4] == "A" and f[6] == "51000" and f[7] == "47000" and f[10] == "3987" and f[11] == "-450"
   and f[12] == "73" and f[13] == "4000" and f[15] == "4080000.remoteproc:run", "telemetry row (pmsg): %s" % pm_rows[-1])
ok("ignored-zone" not in pm_rows[-1] and f[8] == "51000", "THERMAL_MATCH selects zones")
dumps = sorted(os.listdir(st + "/gpu"))
ok(len(dumps) == 1 and dumps[0].endswith("-11111111-devcd1"), "GPU devcoredump saved (%s)" % dumps)
dd = st + "/gpu/" + dumps[0]
with gzip.open(dd + "/devcoredump.gz", "rb") as g:
    got = g.read()
ok(got == gpu_dump, "devcoredump content intact (%d bytes)" % len(got))
meta = rd(dd + "/meta.txt")
ok("sha256=%s" % hashlib.sha256(gpu_dump).hexdigest() in meta and "driver=adreno" in meta and "freed=yes" in meta,
   "meta.txt: sha256, driver, freed")
ok(rd(S + "/class/devcoredump/devcd1/data") == "1", "devcoredump freed by a write")
ctx = rd(dd + "/context.txt")
ok("4242 testgl /usr/bin/testgl renderD128" in ctx and "FD_MESA_DEBUG=sysmem" in ctx and "GBM_ALWAYS_SOFTWARE=1" in ctx,
   "context: /dev/dri holders and their graphics env")
ok("supersecretvalue" not in ctx and "HOME=" not in ctx, "context: no other environment variables")
ok("SECRETSERIAL123" not in ctx and "serialno=<redacted>" in ctx, "context: serial number redacted from cmdline")
ok("gpu.power.runtime_status=active" in ctx and "remoteproc.4080000.remoteproc=running" in ctx
   and "hangcheck recover!" in ctx, "context: device state and the last kernel lines")
ok(os.path.exists(S + "/class/devcoredump/devcd2/data") and rd(S + "/class/devcoredump/devcd2/data") != "1"
   and "devcd2" in ev and "not kept" in ev, "remoteproc devcoredump not kept, not freed, noted")

# --- a restart in the same boot does not log the same records twice
before = rd(st + "/kmsg.log")
run("watch", "--until-eof")
ok(rd(st + "/kmsg.log") == before, "restart in the same boot skips records already seen (kmsg.seq)")

# --- a fault storm is rate limited, fault events get twice the allowance
storm = "".join("4,%d,%d,-;arm-smmu 15000000.iommu: Unhandled context fault: fsr=0x402, iova=0x%x\n"
                % (100 + i, 200000000 + i, 0x9c000000 + i * 64) for i in range(500))
w(T + "/kmsg", storm)
run("watch", "--until-eof")
n = rd(st + "/kmsg.log").count("Unhandled context fault")
ok(1 < n <= 121 + 1, "storm of 500 context faults rate limited to %d lines" % n)
ok("matching lines suppressed" in rd(st + "/kmsg.log"), "suppressed count recorded")

# --- udev path: devcoredump command, once per dump
devcd("devcd3", gpu, b"---\nkernel: x\n" * 10)
run("devcoredump", "devcd3")
run("devcoredump", "devcd3")
ok(len([d for d in os.listdir(st + "/gpu") if d.endswith("devcd3")]) == 1, "devcoredump@ saves a dump once")
for i in (4, 5, 6):
    devcd("devcd%d" % i, gpu, b"dump %d\n" % i)
run("devcoredump", "--all", conf_extra="DEVCD_KEEP=3\n")
ok(sorted(os.listdir(st + "/gpu"))[-1].endswith("devcd6") and len(os.listdir(st + "/gpu")) == 3,
   "DEVCD_KEEP bounds the saved dumps")

# --- telemetry stays in RAM: no disk telemetry without a fault; a fault dumps the pre-fault ring and a post window
import time
LT = T + "/live"
LCONF = os.path.join(T, "live.conf")
w(LCONF, BASE_CONF + "STATE_DIR=%s/state\nRUN_DIR=%s/run\nKMSG=%s/kmsg\nPMSG=%s/pmsg\n"
  "TELEMETRY_INTERVAL=0.2\nTELEMETRY_IDLE_INTERVAL=0.2\nTELEMETRY_RING_SECONDS=60\nTELEMETRY_POST_SECONDS=2\n"
  "TELEMETRY_POST_FLUSH=0.5\nTELEMETRY_DUMP_MIN_GAP=1\nDEVCD_DIR=%s/devcd\n" % (LT, LT, LT, LT, LT))
os.makedirs(LT, exist_ok=True)
w(LT + "/kmsg", "6,1,1000000,-;Booting Linux\n6,2,2000000,-;wlan0: associated\n")
w(LT + "/pmsg", "")
env = dict(os.environ, OMAMOBILE_CRASH_SHARE=SHARE, OMAMOBILE_CRASH_CONF=LCONF)
proc = subprocess.Popen([sys.executable, "-I", BIN, "watch"], env=env, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)


def files(sub):
    d = LT + "/state/" + sub
    return sorted(os.listdir(d)) if os.path.isdir(d) else []


def tree_stamp():
    out = {}
    for dp, _, fns in os.walk(LT + "/state"):
        for fn in fns:
            fp = os.path.join(dp, fn)
            out[fp] = (os.stat(fp).st_mtime_ns, os.stat(fp).st_size)
    return out


time.sleep(3)
idle_a = tree_stamp()
time.sleep(2)
ok(files("telemetry") == [] and tree_stamp() == idle_a and not [k for k in idle_a if os.path.getsize(k) > 0],
   "idle: no telemetry on disk and nothing in the state dir changes (%s)" % sorted(idle_a))
ok(rd(LT + "/pmsg").count("\nT ") >= 10, "idle: telemetry still goes to pmsg (%d rows)" % rd(LT + "/pmsg").count("\nT "))
with open(LT + "/kmsg", "a") as kf:
    kf.write("4,3,9000000,-;adreno 2c00000.gpu: *** gpu fault: ttbr0=0 iova=0x1000 dir=WRITE source=CCU\n")
time.sleep(1.2)
pre = [f for f in files("telemetry") if f.endswith("-pre.tsv")]
ok(len(pre) == 1 and "gpu fault" in rd(LT + "/state/telemetry/" + pre[0]), "a fault dumps the pre-fault ring")
pre_rows = [l for l in rd(LT + "/state/telemetry/" + pre[0]).splitlines() if l and not l.startswith("#")]
ok(len(pre_rows) >= 8, "pre-fault file holds the ring (%d rows)" % len(pre_rows))
ok("gpu fault" in rd(LT + "/state/kmsg.log"), "the fault line itself goes to disk promptly")
time.sleep(3)
post = [f for f in files("telemetry") if f.endswith("-post.tsv")]
ok(len(post) == 1, "a fault opens a post-fault file")
post_rows = [l for l in rd(LT + "/state/telemetry/" + post[0]).splitlines() if l and not l.startswith("#")]
ok(8 <= len(post_rows) <= 16, "post window holds about TELEMETRY_POST_SECONDS of rows (%d)" % len(post_rows))
after = tree_stamp()
time.sleep(2)
ok(tree_stamp() == after, "back to RAM-only after the post window (no file changed in 2 s)")
# a remoteproc state change marked as a fault by FAULT_STATE opens a new window
time.sleep(1)
w(S + "/class/remoteproc/remoteproc0/state", "crashed\n")
time.sleep(1.5)
ok(len([f for f in files("telemetry") if f.endswith("-pre.tsv")]) == 2, "a remoteproc 'crashed' state change is a fault")
w(S + "/class/remoteproc/remoteproc0/state", "running\n")
proc.terminate()
proc.wait(timeout=30)
ok(proc.returncode == 0, "watcher stops cleanly")

# --- boot correlation. Boot 1 (first record) ...
run("boot")
b = [l for l in rd(st + "/boots.tsv").splitlines() if not l.startswith("#")]
ok(len(b) == 1 and b[0].split("\t")[3] == "first-record", "first boot recorded")
# ... boot 1 dies in a hard reset: pstore holds its console and pmsg, no clean-shutdown marker
w(T + "/pstore-sys/console-ramoops-0", "[ 4320.0] adreno 2c00000.gpu: *** gpu fault: source=CCU\n"
  "[ 4321.4] msm_dpu ae01000.display-controller: [drm:recover_worker] *ERROR* hangcheck recover!\n")
w(T + "/pstore-sys/pmsg-ramoops-0", "B 11111111 start 2026-12-19T10:00:00+0530 uptime 5.0\n"
  "T 1765000100 4320.0 585 A 80 52000 48000 52000 gpu-top-thermal 3900 -900 70 3000 2.0 4080000.remoteproc:run\n"
  "K [ 4321.400000] <3> msm_dpu ae01000.display-controller: hangcheck recover!\n"
  "T 1765000101 4321.0 585 A 95 53000 48000 53000 gpu-top-thermal 3880 -1200 70 2990 2.1 4080000.remoteproc:run\n")
set_boot("22222222-3333-4444-5555-666666666666", 30.0)
run("boot")
row = [l for l in rd(st + "/boots.tsv").splitlines() if not l.startswith("#")][-1].split("\t")
ok(row[1] == "22222222" and row[2] == "11111111" and row[3] == "unclean", "hard reset seen as unclean: %s" % row[:4])
ok(row[4] == "4321" and row[5] == "pmsg", "uptime at death from pmsg telemetry (%s from %s)" % (row[4], row[5]))
ok("poff=0200" in row[6] and "off=80" in row[6] and "fault=4000" in row[6], "reset registers read: %s" % row[6])
ok(row[7] == "console,pmsg" and int(row[8]) >= 1 and int(row[9]) >= 1, "pstore kinds, GPU events, dumps of the prev boot")
ok("hangcheck recover!" in row[12], "last console line kept")
bd = [d for d in os.listdir(st + "/boots") if d.endswith("-22222222")][0]
ok(os.path.exists(st + "/boots/%s/pstore/pmsg-ramoops-0" % bd) and os.path.exists(st + "/boots/%s/reset-regs.txt" % bd)
   and "SECRETSERIAL123" not in rd(st + "/boots/%s/cmdline" % bd), "per-boot dir: pstore copy, full PON dump, cmdline")
# boot 2 shuts down cleanly
run("shutdown")
for fn in os.listdir(T + "/pstore-sys"):
    os.unlink(T + "/pstore-sys/" + fn)
set_boot("33333333-4444-5555-6666-777777777777", 25.0)
run("boot")
row = [l for l in rd(st + "/boots.tsv").splitlines() if not l.startswith("#")][-1].split("\t")
ok(row[2] == "22222222" and row[3] == "clean", "clean shutdown recognised")
ok(row[5] == "journal" and row[4] == "4310", "uptime falls back to the journal when pmsg has nothing")
# boot 3: reboot(2) with no unit stop: the console says so
w(T + "/pstore-sys/console-ramoops-0", "[ 99.0] something\n[ 99.5] reboot: Restarting system\n")
set_boot("44444444-5555-6666-7777-888888888888", 20.0)
run("boot")
row = [l for l in rd(st + "/boots.tsv").splitlines() if not l.startswith("#")][-1].split("\t")
ok(row[3] == "reboot-no-shutdown", "raw reboot without unit stop recognised")
r = run("boot")
ok("already recorded" in r.stdout, "boot is idempotent within a boot")
r = run("status")
ok("saved devcoredumps: 3" in r.stdout and "reboot-no-shutdown" in r.stdout, "status summarises")

print("1..%d" % n_ok)
