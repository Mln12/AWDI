#!/usr/bin/env python3
"""
Automatic WiFi Driver Installer v1.4 (Windows 10/11) - completely automatic

What it does:
1. Requests admin privileges for itself
2. Scans system + WiFi adapter(s): manufacturer, hardware ID, current driver
3. Searches for the right driver:
a) via Windows Update
b) if not: via the Microsoft Update Catalog based on your hardware ID
(works for MediaTek, Intel, Realtek, Qualcomm, Broadcom, ...)
4. Downloads the driver, creates a restore point and installs it after your "Y"
5. Checks afterward if the adapter works

IMPORTANT: your PC needs internet while running (network cable or
USB tethering from your phone), because your WiFi isn't working yet.
"""
import ctypes
import html as htmlmod
import json
import os
import re
import shutil
import subprocess
import sys
import tempfile
import time
import urllib.parse
import urllib.request
from datetime import datetime

CATALOG = "https://microsoft.com"
UA = {
"User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 "
"(KHTML, like Gecko) Chrome/124.0 Safari/537.36",
"Accept-Language": "en-US,en;q=0.9",
}
VENDORS = {
"8086": "Intel", "10EC": "Realtek", "168C": "Qualcomm Atheros",
"17CB": "Qualcomm", "14C3": "MediaTek", "14E4": "Broadcom",
"1814": "Ralink/MediaTek", "02D0": "Broadcom/Cypress",
}
WIFI_RE = re.compile(r"wi-?fi|wireless|wlan|802\.11|wifi", re.I)


# ================================================================ helpers
def is_admin():
try:
return bool(ctypes.windll.shell32.IsUserAnAdmin())
except Exception:
return False


def elevate():
script = os.path.abspath(sys.argv[0])
params = " ".join([f'"{script}"'] + [f'"{a}"' for a in sys.argv[1:]])
ctypes.windll.shell32.ShellExecuteW(None, "runas", sys.executable, params, None, 1)
sys.exit(0)


def ps(command):
r = subprocess.run(
["powershell", "-NoProfile", "-ExecutionPolicy", "Bypass", "-Command", command],
capture_output=True, text=True, encoding="utf-8", errors="replace",
)
return r.stdout.strip()


def ps_json(command):
out = ps(command)
if not out:
return []
try:
data = json.loads(out)
except json.JSONDecodeError:
return []
return data if isinstance(data, list) else [data]


def ask(question):
return input(f"\n{question} (Y/N): ").strip().lower() in ("y", "j", "yes", "ja")


def as_list(x):
if x is None:
return []
return x if isinstance(x, list) else [x]


def ver_tuple(v):
return tuple(int(n) for n in re.findall(r"\d+", v or ""))


def http(url, data=None, timeout=60):
req = urllib.request.Request(url, data=data, headers=UA)
with urllib.request.urlopen(req, timeout=timeout) as r:
return r.read().decode("utf-8", errors="replace")


def has_internet():
try:
urllib.request.urlopen(urllib.request.Request(CATALOG, headers=UA), timeout=10)
return True
except Exception:
return False


# ================================================================ scanning
def system_info():
info = ps_json(r"""
$os = Get-CimInstance Win32_OperatingSystem
$cs = Get-CimInstance Win32_ComputerSystem
$bb = Get-CimInstance Win32_BaseBoard
$bios = Get-CimInstance Win32_BIOS
[pscustomobject]@{
OS = "$($os.Caption) (build $($os.BuildNumber))"
Arch = $os.OSArchitecture
Board = "$($bb.Manufacturer) $($bb.Product)"
Bios = "$($bios.SMBIOSBIOSVersion)"
} | ConvertTo-Json
""")
return info[0] if info else {}


def find_wifi_devices():
return ps_json(r"""
$ErrorActionPreference = 'SilentlyContinue'
function P($id, $k) { (Get-PnpDeviceProperty -InstanceId $id -KeyName $k).Data }
$devs = Get-PnpDevice -PresentOnly | Where-Object {
($_.Class -eq 'Net' -and $_.FriendlyName -match 'Wi-?Fi|Wireless|WLAN|802\.11') -or
(($_.HardwareID -join ' ') -match 'CC_0280')
}
$out = @(foreach ($d in $devs) {
$date = P $d.InstanceId 'DEVPKEY_Device_DriverDate'
[pscustomobject]@{
Name = if ($d.FriendlyName) { $d.FriendlyName } else { $d.InstanceId }
Status = "$($d.Status)"
ErrorCode= $d.ConfigManagerErrorCode
Id = $d.InstanceId
Hw = @(P $d.InstanceId 'DEVPKEY_Device_HardwareIds')
Version = P $d.InstanceId 'DEVPKEY_Device_DriverVersion'
Date = if ($date) { $date.ToString('yyyy-MM-dd') } else { $null }
Provider = P $d.InstanceId 'DEVPKEY_Device_DriverProvider'
}
})
if ($out.Count -eq 0) { '[]' } else { ConvertTo-Json -InputObject $out -Depth 3 }
""")


def vendor_of(dev):
for hw in as_list(dev.get("Hw")):
m = re.search(r"(?:VEN|VID)_([0-9A-F]{4})", hw.upper())
if m:
return VENDORS.get(m.group(1), f"unknown ({m.group(1)})")
return "unknown"


def report_devices(devices):
for d in devices:
ok = d.get("Status") == "OK"
print(f"\n Adapter : {d['Name']}")
print(f" Manufacturer: {vendor_of(d)}")
print(f" Status : {'OK' if ok else d.get('Status')}"
+ ("" if ok else f" (error code {d.get('ErrorCode')})"))
if d.get("Version"):
print(f" Driver : v{d['Version']} from {d.get('Date')} ({d.get('Provider')})")
else:
print(" Driver : NO driver installed")
hw = as_list(d.get("Hw"))
if hw:
print(f" Hardware ID : {hw[0]}")


# ================================================================ Windows Update
def search_driver_updates():
return ps_json(r"""
$ErrorActionPreference = 'SilentlyContinue'
$s = New-Object -ComObject Microsoft.Update.Session
$res = $s.CreateUpdateSearcher().Search("IsInstalled=0 and Type='Driver'")
$out = @(foreach ($u in $res.Updates) {
[pscustomobject]@{
Title = $u.Title
Hw = $u.DriverHardwareID
Ver = $u.DriverVerVersion
Date = if ($u.DriverVerDate) { $u.DriverVerDate.ToString('yyyy-MM-dd') } else { $null }
Maker = $u.DriverManufacturer
Id = $u.Identity.UpdateID
}
})
if ($out.Count -eq 0) { '[]' } else { ConvertTo-Json -InputObject $out -Depth 3 }
""")


def wu_matches(update, devices):
if WIFI_RE.search(update.get("Title") or ""):
return True
uhw = (update.get("Hw") or "").upper()
if len(uhw) ]+>", " ", s))).strip()


def catalog_search(query):
url = f"{CATALOG}/Search.aspx?q={urllib.parse.quote(query)}"
page = http(url)
results = []
for m in re.finditer(r'<tr[^>]*id="([0-9a-fA-F-]{36})_R\d+"[^>]*>(.*?)</tr>', page, re.S):
uid, row = m.group(1), m.group(2)
cells = [c for c in (_clean(x) for x in re.findall(r"<td[^>]*>(.*?)</td>", row, re.S)) if c]
di = next((i for i, c in enumerate(cells) if re.fullmatch(r"\d{1,2}/\d{1,2}/\d{4}", c)), None)
if di is None or di < 3 or di + 1 >= len(cells):
continue
try:
date = datetime.strptime(cells[di], "%m/%d/%Y")
except ValueError:
continue
results.append({
"id": uid, "title": cells[0], "products": cells[1],
"classification": cells[2], "date": date, "version": cells[di + 1],
})
return results


def pick_best(results, current_version):
good = []
for r in results:
prod, title = r["products"].lower(), r["title"].lower()
if "driver" not in r["classification"].lower():
continue
if "server" in prod or re.search(r"\barm64\b", title):
continue
if "windows 11" not in prod and "windows 10" not in prod:
continue
good.append(r)
if not good:
return None
win11 = [r for r in good if "windows 11" in r["products"].lower()]
pool = win11 or good
best = max(pool, key=lambda r: (r["date"], ver_tuple(r["version"])))
if current_version and ver_tuple(best["version"]) <= ver_tuple(current_version):
return {"uptodate": True, **best}
return best


def catalog_find(dev):
hw = [h.upper() for h in as_list(dev.get("Hw"))]
queries = hw[:2]
for h in hw:
m = re.search(r"((?:PCI|USB)\\(?:VEN|VID)_[0-9A-F]{4}&(?:DEV|PID)_[0-9A-F]{4})", h)
if m:
base = m.group(1)
queries += [base, base.split("\\")[1]]
break
seen, uniq = set(), []
for q in queries:
if q not in seen:
seen.add(q)
uniq.append(q)
for q in uniq[:4]:
print(f" Searching Microsoft Update Catalog: {q}")
try:
res = catalog_search(q)
except Exception as e:
print(f" (search failed: {e})")
continue
best = pick_best(res, dev.get("Version"))
if best:
return best
return None


def catalog_urls(uid):
payload = json.dumps([{"size": 0, "languages": "", "uidInfo": uid, "updateID": uid}])
data = urllib.parse.urlencode({"updateIDs": payload}).encode()
page = http(f"{CATALOG}/DownloadDialog.aspx", data=data)
return re.findall(r"downloadInformation\d+.files\d+.url\s*=\s*'([^']+)'", page)
def download(url, dest):
def hook(blocks, bsize, total):
if total > 0:
pct = min(100, blocks * bsize * 100 // total)
print(f"\r Downloading... {pct}%", end="", flush=True)
req = urllib.request.Request(url, headers=UA)
with urllib.request.urlopen(req, timeout=120) as r, open(dest, "wb") as f:
total = int(r.headers.get("Content-Length", 0))
done = 0
while True:
chunk = r.read(65536)
if not chunk:
break
f.write(chunk)
done += len(chunk)
if total:
print(f"\r Downloading... {done * 100 // total}%", end="", flush=True)
print()
def catalog_install(cand):
urls = catalog_urls(cand["id"])
if not urls:
print(" Could not retrieve download link.")
return False
tmp = tempfile.mkdtemp(prefix="wifidrv_")
try:
for i, url in enumerate(urls):
fn = os.path.join(tmp, f"pkg{i}_" + os.path.basename(urllib.parse.urlparse(url).path))
download(url, fn)
out = os.path.join(tmp, f"extract{i}")
os.makedirs(out, exist_ok=True)
if fn.lower().endswith(".cab"):
subprocess.run(["expand", "-F:", fn, out], capture_output=True)
else:
shutil.copy(fn, out)
print(" Installing with pnputil...")
r = subprocess.run(
["pnputil", "/add-driver", os.path.join(tmp, ".inf"), "/subdirs", "/install"],
capture_output=True, text=True, errors="replace",
)
print(" " + (r.stdout or r.stderr).strip().replace("\n", "\n "))
subprocess.run(["pnputil", "/scan-devices"], capture_output=True)
return r.returncode in (0, 3010)
finally:
shutil.rmtree(tmp, ignore_errors=True)

================================================================ misc

def make_restore_point():
print("\nCreating restore point (just in case)...")
out = ps("""
try { Enable-ComputerRestore -Drive $env:SystemDrive -ErrorAction Stop } catch {};
try { Checkpoint-Computer -Description 'Before WiFi driver update' -RestorePointType MODIFY_SETTINGS -ErrorAction Stop; 'OK' } catch { $_.Exception.Message }
""")
print(" ->", "created." if not out or out.endswith("OK") else f"skipped ({out[:80]})")
def install_from_folder():
path = input("\nDrag the folder containing drivers (.inf) here, or type the path (empty = skip): ").strip().strip('"')
if not path or not os.path.isdir(path):
return
r = subprocess.run(
["pnputil", "/add-driver", os.path.join(path, "*.inf"), "/subdirs", "/install"],
capture_output=True, text=True, errors="replace",
)
print(r.stdout or r.stderr)
subprocess.run(["pnputil", "/scan-devices"], capture_output=True)

================================================================ main

def main():
if os.name != "nt":
print("This script only works on Windows.")
return
if not is_admin():
print("Admin privileges required, restarting...")
elevate()
print("=" * 64)
print(" WiFi Driver Auto-Installer v2")
print("=" * 64)
print("\n[1/4] Scanning system...")
si = system_info()
print(f" Windows : {si.get('OS')} [{si.get('Arch')}]")
print(f" Motherboard: {si.get('Board')}")
print(f" BIOS : {si.get('Bios')}")
print("\n[2/4] Searching for WiFi adapter...")
devices = find_wifi_devices()
if not devices:
print(" No WiFi adapter found (disabled in BIOS? USB dongle unplugged?).")
input("\nEnter to exit...")
return
report_devices(devices)
print("\n[3/4] Checking internet connection...")
if not has_internet():
print(" NO internet. Your WiFi isn't working yet, so the script cannot download anything.")
print(" Solution: temporarily connect a network cable, or connect your phone via USB")
print(" and enable USB tethering. Then restart this script.")
input("\nEnter to exit...")
return
print(" Internet OK.")
print("\n[4/4] Searching for the right driver (may take 1-2 minutes)...")
installed_any = False
restore_done = False
# --- A: Windows Update
print("\n Step A: Windows Update...")
wu = [u for u in search_driver_updates() if wu_matches(u, devices)]
if wu:
print(f" {len(wu)} driver(s) found via Windows Update:")
for u in wu:
print(f" - {u['Title']} (v{u.get('Ver')}, {u.get('Date')})")
if ask("Install?"):
make_restore_point()
restore_done = True
out = wu_install([u["Id"] for u in wu])
m = re.search(r"RESULT=(\d+)", out)
installed_any = bool(m and m.group(1) in ("2", "3"))
print(" Succeeded." if installed_any else " Installation via Windows Update failed.")
else:
print(" Nothing found via Windows Update.")
# --- B: Microsoft Update Catalog
if not installed_any:
print("\n Step B: Microsoft Update Catalog (by hardware ID)...")
for d in devices:
cand = catalog_find(d)
if not cand:
print(f" No driver found for {d['Name']}.")
continue
if cand.get("uptodate"):
print(f" {d['Name']}: you already have the latest driver (v{d.get('Version')}).")
continue
print(f"\n Found: {cand['title']}")
print(f" Version {cand['version']} | {cand['date']:%Y-%m-%d} | {cand['products']}")
if not ask("Download and install this driver?"):
continue
if not restore_done:
make_restore_point()
restore_done = True
try:
if catalog_install(cand):
installed_any = True
except Exception as e:
print(f" Error: {e}")
# --- result
if installed_any:
print("\nVerifying...")
time.sleep(5)
report_devices(find_wifi_devices())
print("\nDone! If the status is still not OK: restart your PC.")
else:
print("\nCould not install any driver automatically.")
if ask("Would you like to specify a driver folder manually (.inf)?"):
install_from_folder()
input("\nPress Enter to exit...")
if name == "main":
main()

<FollowUp>
Let me know if you need **anything else translated** or if you'd like help **testing this script** on your system!
</FollowUp>
