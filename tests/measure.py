"""Sample local Windows process counters via built-in PowerShell."""

import argparse
import csv
import json
import statistics
import subprocess
import time
from pathlib import Path


def summarize(rows):
    return {
        k: (statistics.mean(r[k] for r in rows), max(r[k] for r in rows))
        for k in rows[0]
    }


COMMAND = r"""
$ErrorActionPreference='Stop'
$cpu=(Get-CimInstance Win32_ComputerSystem).NumberOfLogicalProcessors
$p=Get-CimInstance Win32_PerfFormattedData_PerfProc_Process
$os=Get-CimInstance Win32_OperatingSystem
$r=@{host_cpu=(Get-CimInstance Win32_PerfFormattedData_PerfOS_Processor -Filter "Name='_Total'").PercentProcessorTime;host_mb=($os.TotalVisibleMemorySize-$os.FreePhysicalMemory)/1024}
foreach($item in @('adapter','opencode')){
 $ids=if($item -eq 'adapter'){@(ADAPTER_IDS)}else{@(OPENCODE_IDS)}
 $q=@($p|Where-Object {$ids -contains $_.IDProcess})
 if($q.Count -ne @($ids).Count){throw 'Missing PID'}
 $r[$item+'_cpu']=($q|Measure-Object PercentProcessorTime -Sum).Sum/$cpu
 $r[$item+'_mb']=($q|Measure-Object WorkingSetPrivate -Sum).Sum/1MB
}
$r|ConvertTo-Json -Compress
"""
if __name__ == "__main__":
    cli = argparse.ArgumentParser()
    for name in ["adapter", "opencode"]:
        cli.add_argument("--" + name, nargs="+", type=int, required=True)
    cli.add_argument("--minutes", type=int, default=30)
    args = cli.parse_args()
    cmd = COMMAND.replace("ADAPTER_IDS", ",".join(map(str, args.adapter))).replace(
        "OPENCODE_IDS", ",".join(map(str, args.opencode))
    )
    rows = []
    start = time.monotonic()
    path = Path(time.strftime("resources-%Y%m%d-%H%M%S.csv"))
    with path.open("x", newline="") as f:
        while time.monotonic() - start < args.minutes * 60:
            sample = json.loads(
                subprocess.check_output(
                    [
                        "powershell.exe",
                        "-NoProfile",
                        "-NonInteractive",
                        "-Command",
                        cmd,
                    ],
                    timeout=45,
                )
            )
            if not rows:
                writer = csv.DictWriter(f, ["time", *sample])
                writer.writeheader()
            writer.writerow(dict(time=time.strftime("%Y-%m-%d %H:%M:%S"), **sample))
            f.flush()
            rows.append(sample)
            time.sleep(max(0, start + len(rows) * 30 - time.monotonic()))
    print(path, "mean, max:", summarize(rows))
