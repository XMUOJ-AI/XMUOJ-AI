"""Run on the Linux Docker host. Includes the test client in the measured VM footprint."""
import json
import os
from pathlib import Path
import platform
import re
import subprocess
import sys
import tempfile
import time


def containers(project):
    rows = subprocess.check_output(["docker", "ps", "--no-trunc", "--filter", "label=com.docker.compose.project=" + project,
                                    "--format", '{{.Label "com.docker.compose.service"}} {{.ID}}'], text=True)
    result = {}
    for row in rows.splitlines():
        service, cid = row.split()
        assert service not in result
        result[service] = cid
    return result


def counters(path):
    return {items[0].rstrip(":"): int(items[1]) for items in (line.split() for line in Path(path).read_text().splitlines())}


def cpu():
    ticks = list(map(int, Path("/proc/stat").read_text().splitlines()[0].split()[1:9]))
    return sum(ticks), ticks[3] + ticks[4]


def sample():
    # Read only numerical host counters. Pressure is optional on older kernels.
    row = {"wall": time.monotonic(), "cpu": cpu()}
    for name in ("cpu", "io", "memory"):
        path = Path("/proc/pressure")/name
        if path.is_file():
            stats = path.read_text().splitlines()
            row[name+"_pressure"] = int(stats[0].split("total=")[1])
    return row


def period(first, last):
    duration = last["wall"]-first["wall"]
    ticks = last["cpu"][0]-first["cpu"][0]
    return {"elapsed_s": round(duration, 2),
            "busy_pct": round(100*(ticks-last["cpu"][1]+first["cpu"][1])/max(1, ticks), 2),
            **{k+"_pct": round((v-first[k])/(duration*10000), 2)
               for k, v in last.items() if k.endswith("_pressure") and k in first}}


def group(cid):
    root = Path("/sys/fs/cgroup")
    for path in (root/"docker"/cid, root/"system.slice"/("docker-"+cid+".scope")):
        if (path/"memory.current").exists():
            return path
    raise SystemExit("Linux cgroup v2 memory accounting required")


def main():
    project, mode, *args = sys.argv[1:]
    assert re.fullmatch(r"xmuoj-[a-z0-9-]+", project) and mode in ("base", "mixed", "burst", "readings")
    services = containers(project)
    assert ("judge" in services) == (mode != "base")
    assert {"backend", "encoder", "oj-redis", "oj-postgres"} <= set(services)
    assert os.cpu_count() == 2 and counters("/proc/meminfo")["MemTotal"] <= 4*1024*1024
    groups = {key: group(cid) for key, cid in services.items()}
    peaks = {key: 0 for key in groups}
    start_vm = counters("/proc/vmstat")
    start_cpu = cpu()
    start_events = {key: counters(path/"memory.events") for key, path in groups.items()}
    start = time.monotonic()
    samples, used, swap = 0, 0, 0
    windows = []
    previous = sample()
    last_sample = previous["wall"]
    max_gap = 0
    with tempfile.TemporaryFile() as output:
        command = ["docker", "exec", "-u", "900:903", "-e", "XMUOJ_ACCEPTANCE=compact", "-e", "PYTHONPATH=/tmp/qa:/app",
                   services["backend"], "python", "-u", "/tmp/qa/load.py", mode, *args]
        process = subprocess.Popen(command, stdout=output)
        while True:
            memory = counters("/proc/meminfo")
            now = time.monotonic()
            max_gap = max(max_gap, now - last_sample)
            last_sample = now
            if now - start >= (len(windows)+1) * 60:
                current = sample()
                windows.append(period(previous, current))
                previous = current
            used = max(used, memory["MemTotal"] - memory["MemAvailable"])
            swap = max(swap, memory["SwapTotal"] - memory["SwapFree"])
            for key, path in groups.items():
                peaks[key] = max(peaks[key], int((path/"memory.current").read_text()))
            samples += 1
            try:
                process.wait(timeout=1)
                break
            except subprocess.TimeoutExpired:
                pass
        if process.returncode and not os.fstat(output.fileno()).st_size:
            raise SystemExit(process.returncode)
        output.seek(0)
        result = json.load(output)
    assert containers(project) == services
    end_cpu = cpu()
    delta = end_cpu[0] - start_cpu[0]
    end_vm = counters("/proc/vmstat")
    events = {key: {n: value - start_events[key][n] for n, value in counters(path/"memory.events").items()
                    if n in ("oom", "oom_kill", "max")} for key, path in groups.items()}
    restarts = subprocess.check_output(["docker", "inspect", "-f", "{{.RestartCount}}", *services.values()], text=True).splitlines()
    result["machine"] = {
        "arch": platform.machine(), "cpus": os.cpu_count(), "memory_MiB": round(memory["MemTotal"]/1024, 2),
        "minutes_including_setup": windows, "max_sample_gap_s": round(max_gap, 3),
        "sample_seconds": 1, "samples": samples, "elapsed_including_setup_s": round(time.monotonic() - start, 2),
        "peak_used_MiB": round(used/1024, 2), "swap_total_MiB": memory["SwapTotal"]/1024, "peak_swap_MiB": swap/1024,
        "vm_delta": {k: end_vm[k] - start_vm[k] for k in ("pswpin", "pswpout", "oom_kill")},
        "average_cpu_busy_pct": round(100*(delta-end_cpu[1]+start_cpu[1])/delta, 2),
        "cgroup_peak_current_MiB": {k: round(v/1024**2, 2) for k, v in peaks.items()}, "cgroup_events_delta": events,
        "container_restart_counts": dict(zip(services, map(int, restarts))),
    }
    print(json.dumps(result, indent=2, sort_keys=True))
    if process.returncode:
        raise SystemExit(process.returncode)
    assert all(v["oom_kill"] == 0 for v in events.values()) and end_vm["oom_kill"] == start_vm["oom_kill"]


if __name__ == "__main__":
    main()
