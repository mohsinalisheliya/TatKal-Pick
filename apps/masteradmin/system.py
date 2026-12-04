"""Live health of the computer that runs Tatkal Pick: CPU, RAM, GPU, storage, network, temperatures, processes.

Everything here only READS. It needs the `psutil` package (pip install psutil).
GPU:          NVIDIA cards through `nvidia-smi` (installed with the NVIDIA driver).
Temperatures: Windows hides them from normal programs, so run LibreHardwareMonitor (free) with its
              "Remote Web Server" turned on; this file reads it. On Linux psutil can read them directly.
"""
import json
import os
import platform
import re
import shutil
import socket
import subprocess
import threading
import time
from pathlib import Path
from urllib.request import urlopen

from django.conf import settings

try:
    import psutil
except ImportError:          # the page shows a friendly "pip install psutil" message
    psutil = None

IS_WIN = os.name == 'nt'
NO_WINDOW = getattr(subprocess, 'CREATE_NO_WINDOW', 0)
LHM_URL = getattr(settings, 'SYSMON_LHM_URL', 'http://127.0.0.1:8085/data.json')

THRESHOLDS = {'cpu': 90, 'ram': 90, 'disk': 90, 'disk_free_gb': 10, 'gpu': 95,
              'cpu_temp': 90, 'gpu_temp': 85, 'battery': 20, 'battery_health': 60}
THRESHOLDS.update(getattr(settings, 'SYSMON_THRESHOLDS', {}))

_cache = {}
_lock = threading.Lock()
_cpu_lock = threading.Lock()

if psutil:                    # first reading is always 0, so prime it once
    psutil.cpu_percent(None)
    psutil.cpu_percent(None, percpu=True)


def _cached(key, ttl, fn):
    now = time.time()
    with _lock:
        hit = _cache.get(key)
        if hit and now - hit[0] < ttl:
            return hit[1]
    value = fn()
    with _lock:
        _cache[key] = (time.time(), value)
    return value


_running = set()


def _bg(key, ttl, fn):
    """Like _cached, but slow work (PowerShell) runs in a thread and the page gets the last value meanwhile."""
    now = time.time()
    with _lock:
        hit = _cache.get(key)
        if hit and now - hit[0] < ttl:
            return hit[1]
        if key in _running:
            return hit[1] if hit else None
        _running.add(key)

    def work():
        try:
            value = fn()
        except Exception:
            value = None
        with _lock:
            _cache[key] = (time.time(), value)
            _running.discard(key)

    threading.Thread(target=work, daemon=True).start()
    return hit[1] if hit else None


def _num(text):
    """'54.0 °C' / '54,0' / '[N/A]' -> float or None."""
    if text is None:
        return None
    m = re.search(r'-?\d+(?:[.,]\d+)?', str(text))
    if not m:
        return None
    try:
        return float(m.group(0).replace(',', '.'))
    except ValueError:
        return None


# ------------------------------------------------------------------ GPU (NVIDIA)
_FIELDS = ('index,name,utilization.gpu,utilization.memory,memory.used,memory.total,temperature.gpu,'
           'power.draw,power.limit,fan.speed,clocks.gr,clocks.max.gr,driver_version')


def _nvidia_exe():
    found = shutil.which('nvidia-smi')
    if found:
        return found
    for path in (r'C:\Windows\System32\nvidia-smi.exe', r'C:\Program Files\NVIDIA Corporation\NVSMI\nvidia-smi.exe'):
        if os.path.exists(path):
            return path
    return None


def _gpus():
    exe = _nvidia_exe()
    if not exe:
        return {'available': False, 'items': [],
                'reason': 'No NVIDIA GPU found (nvidia-smi is missing). Install or repair the NVIDIA driver.'}
    try:
        out = subprocess.run([exe, f'--query-gpu={_FIELDS}', '--format=csv,noheader,nounits'],
                             capture_output=True, text=True, timeout=4, creationflags=NO_WINDOW)
        if out.returncode != 0:
            return {'available': False, 'items': [], 'reason': (out.stderr or out.stdout or 'nvidia-smi failed').strip()[:200]}
        items = []
        for line in out.stdout.strip().splitlines():
            p = [x.strip() for x in line.split(',')]
            if len(p) < 13:
                continue
            items.append({'index': int(_num(p[0]) or 0), 'name': p[1], 'util': _num(p[2]), 'mem_util': _num(p[3]),
                          'mem_used': _num(p[4]), 'mem_total': _num(p[5]), 'temp': _num(p[6]),
                          'power': _num(p[7]), 'power_limit': _num(p[8]), 'fan': _num(p[9]),
                          'clock': _num(p[10]), 'clock_max': _num(p[11]), 'driver': p[12]})
        return {'available': bool(items), 'items': items, 'reason': '' if items else 'nvidia-smi returned no GPU'}
    except Exception as exc:
        return {'available': False, 'items': [], 'reason': f'nvidia-smi error: {exc}'[:200]}


# ------------------------------------------------------------------ temperatures / fans / clocks
def _lhm():
    """Read LibreHardwareMonitor / OpenHardwareMonitor's web server (data.json). None when it is not running."""
    try:
        with urlopen(LHM_URL, timeout=1.5) as resp:
            tree = json.loads(resp.read().decode('utf-8', 'replace'))
    except Exception:
        return None
    sensors = []

    def walk(node, path):
        kids = node.get('Children') or []
        text = node.get('Text', '')
        if not kids and node.get('Value') not in (None, '') and len(path) >= 2:
            raw = str(node.get('Value'))
            val = _num(raw)
            if val is not None:
                unit = re.sub(r'[-\d.,\s]+', '', raw, count=1).strip() or ''
                sensors.append({'hardware': path[-2], 'group': path[-1], 'name': text, 'value': val, 'unit': unit,
                                'min': _num(node.get('Min')), 'max': _num(node.get('Max'))})
        for k in kids:
            walk(k, path + [text])

    walk(tree, [])
    return sensors


def _acpi_temp():
    """Windows fallback (one coarse reading, usually needs Administrator)."""
    if not IS_WIN:
        return None
    try:
        out = subprocess.run(['powershell', '-NoProfile', '-Command',
                              'Get-CimInstance -Namespace root/wmi -ClassName MSAcpi_ThermalZoneTemperature | '
                              'Select-Object -ExpandProperty CurrentTemperature'],
                             capture_output=True, text=True, timeout=6, creationflags=NO_WINDOW)
        vals = [(float(x) / 10.0) - 273.15 for x in out.stdout.split() if x.strip().isdigit()]
        vals = [v for v in vals if 0 < v < 130]
        return max(vals) if vals else None
    except Exception:
        return None


def _sensors():
    """-> {'source', 'temps': [...], 'fans': [...], 'power': [...], 'clocks': [...], 'cpu_temp', 'cpu_power', 'cpu_clock'}"""
    res = {'source': None, 'temps': [], 'fans': [], 'power': [], 'clocks': [], 'cpu_temp': None, 'cpu_power': None, 'cpu_clock': None}
    lhm = _cached('lhm', 1.0, _lhm)
    if lhm:
        res['source'] = 'LibreHardwareMonitor'
        for s in lhm:
            row = {'hardware': s['hardware'], 'name': s['name'], 'value': s['value'], 'unit': s['unit'], 'max': s['max']}
            if s['unit'].startswith('°') or s['group'].lower().startswith('temp'):
                res['temps'].append(row)
            elif s['unit'].upper() == 'RPM' or s['group'].lower().startswith('fan'):
                res['fans'].append(row)
            elif s['unit'] == 'W' or s['group'].lower().startswith('power'):
                res['power'].append(row)
            elif s['unit'].upper() == 'MHZ' or s['group'].lower().startswith('clock'):
                res['clocks'].append(row)
        cpu_hw = lambda r: bool(re.search(r'intel|amd|ryzen|core|cpu|xeon', r['hardware'], re.I)) and not re.search(r'nvidia|radeon|geforce|quadro', r['hardware'], re.I)
        cpu_t = [t for t in res['temps'] if cpu_hw(t)]
        pick = next((t for t in cpu_t if re.search(r'package|tctl|tdie', t['name'], re.I)), None)
        if pick:
            res['cpu_temp'] = pick['value']
        elif cpu_t:
            res['cpu_temp'] = max(t['value'] for t in cpu_t)
        pw = next((p for p in res['power'] if cpu_hw(p) and re.search(r'package', p['name'], re.I)), None)
        res['cpu_power'] = pw['value'] if pw else None
        clocks = [c['value'] for c in res['clocks'] if cpu_hw(c) and re.search(r'core', c['name'], re.I) and 'bus' not in c['name'].lower()]
        res['cpu_clock'] = max(clocks) if clocks else None
        return res

    if psutil and hasattr(psutil, 'sensors_temperatures'):            # Linux / macOS
        try:
            for chip, entries in (psutil.sensors_temperatures() or {}).items():
                for e in entries:
                    if e.current is not None:
                        res['temps'].append({'hardware': chip, 'name': e.label or chip, 'value': float(e.current), 'unit': '°C', 'max': e.high})
            cpu = [t for t in res['temps'] if re.search(r'coretemp|k10temp|cpu|zenpower|package|tctl', t['hardware'] + t['name'], re.I)]
            pick = next((t for t in cpu if re.search(r'package|tctl|tdie', t['name'], re.I)), None)
            res['cpu_temp'] = pick['value'] if pick else (max(t['value'] for t in cpu) if cpu else None)
            if res['temps']:
                res['source'] = 'system sensors'
        except Exception:
            pass
        try:
            for chip, entries in (psutil.sensors_fans() or {}).items():
                for e in entries:
                    res['fans'].append({'hardware': chip, 'name': e.label or chip, 'value': float(e.current), 'unit': 'RPM', 'max': None})
        except Exception:
            pass

    if res['cpu_temp'] is None and IS_WIN:
        acpi = _bg('acpi', 15.0, _acpi_temp)
        if acpi is not None:
            res['cpu_temp'] = acpi
            res['temps'].append({'hardware': 'Motherboard', 'name': 'ACPI thermal zone', 'value': round(acpi, 1), 'unit': '°C', 'max': None})
            res['source'] = 'Windows ACPI (rough)'
    return res


# ------------------------------------------------------------------ storage, network, processes
def _drives():
    rows = []
    for part in psutil.disk_partitions(all=False):
        opts = (part.opts or '').lower()
        if 'cdrom' in opts or not part.fstype or part.fstype.lower() in ('squashfs', 'iso9660', 'udf', 'tmpfs', 'overlay', 'devtmpfs'):
            continue
        try:
            u = psutil.disk_usage(part.mountpoint)
        except (PermissionError, OSError):
            continue
        rows.append({'mount': part.mountpoint, 'device': part.device, 'fs': part.fstype, 'total': u.total, 'used': u.used,
                     'free': u.free, 'percent': u.percent, 'removable': 'removable' in opts})
    return rows


def _project_drive():
    try:
        return os.path.splitdrive(str(settings.BASE_DIR))[0] or '/'
    except Exception:
        return ''


def _dir_size(path, limit=400000):
    total = n = 0
    for root, _dirs, files in os.walk(path):
        for f in files:
            try:
                total += os.path.getsize(os.path.join(root, f))
            except OSError:
                pass
            n += 1
            if n >= limit:
                return total
    return total


def _db_info():
    db = settings.DATABASES.get('default', {})
    engine = db.get('ENGINE', '').rsplit('.', 1)[-1]
    size = None
    name = db.get('NAME')
    if engine == 'sqlite3' and name and os.path.exists(str(name)):
        size = os.path.getsize(str(name))
    return {'engine': engine or 'unknown', 'size': size}


def _media_size():
    root = getattr(settings, 'MEDIA_ROOT', None)
    if not root or not os.path.isdir(str(root)):
        return None
    return _cached('media', 120.0, lambda: _dir_size(str(root)))


def _processes(n=8):
    ncpu = psutil.cpu_count() or 1
    rows = []
    for p in psutil.process_iter(['pid', 'name', 'memory_info']):
        try:
            if p.info['pid'] == 0:
                continue
            cpu = min(100.0, p.cpu_percent(None) / ncpu)
            mi = p.info.get('memory_info')
            rows.append({'pid': p.info['pid'], 'name': p.info.get('name') or '?', 'cpu': round(cpu, 1), 'mem': mi.rss if mi else 0})
        except (psutil.NoSuchProcess, psutil.AccessDenied, psutil.ZombieProcess):
            continue
    return {'count': len(rows),
            'by_cpu': sorted(rows, key=lambda r: r['cpu'], reverse=True)[:n],
            'by_mem': sorted(rows, key=lambda r: r['mem'], reverse=True)[:n]}


def _cpu_name():
    try:
        if IS_WIN:
            import winreg
            with winreg.OpenKey(winreg.HKEY_LOCAL_MACHINE, r'HARDWARE\DESCRIPTION\System\CentralProcessor\0') as k:
                return winreg.QueryValueEx(k, 'ProcessorNameString')[0].strip()
        with open('/proc/cpuinfo', encoding='utf-8', errors='ignore') as fh:
            for line in fh:
                if line.lower().startswith('model name'):
                    return line.split(':', 1)[1].strip()
    except Exception:
        pass
    return platform.processor() or 'Unknown CPU'


def _ips():
    rows = []
    try:
        stats = psutil.net_if_stats()
        for name, addrs in psutil.net_if_addrs().items():
            if name in stats and not stats[name].isup:
                continue
            for a in addrs:
                if a.family == socket.AF_INET and not a.address.startswith(('127.', '169.254.')):
                    rows.append({'iface': name, 'ip': a.address})
    except Exception:
        pass
    return rows


def _info():
    import django
    me = psutil.Process(os.getpid())
    boot = psutil.boot_time()
    info = {'host': socket.gethostname(), 'os': platform.platform(), 'cpu_name': _cpu_name(),
            'cores_physical': psutil.cpu_count(logical=False), 'cores_logical': psutil.cpu_count(),
            'python': platform.python_version(), 'django': django.get_version(), 'debug': bool(settings.DEBUG),
            'tz': str(getattr(settings, 'TIME_ZONE', '')), 'boot_time': boot, 'uptime': time.time() - boot,
            'app_started': me.create_time(), 'app_uptime': time.time() - me.create_time(),
            'app_mem': me.memory_info().rss, 'app_threads': me.num_threads(),
            'db': _db_info(), 'media_size': _media_size(), 'ips': _ips(), 'project_drive': _project_drive()}
    try:
        from backups import services
        st = services.status()
        info['backup'] = {'level': st.get('level'), 'text': st.get('text'),
                          'last': st['last'].isoformat() if st.get('last') else None} if st else None
    except Exception:
        info['backup'] = None
    try:
        from datetime import timedelta
        from django.utils import timezone
        from accounts.models import AuditLog
        since = timezone.now() - timedelta(minutes=30)
        info['active_users'] = AuditLog.objects.filter(created_at__gte=since).exclude(username='').values('username').distinct().count()
    except Exception:
        info['active_users'] = None
    return info



# ------------------------------------------------------------------ battery & power
def _ps_json(script, timeout=9):
    out = subprocess.run(['powershell', '-NoProfile', '-Command', script], capture_output=True, text=True,
                         timeout=timeout, creationflags=NO_WINDOW)
    text = (out.stdout or '').strip()
    return json.loads(text) if text else None


def _battery_windows():
    data = _ps_json(
        "$s=Get-CimInstance -Namespace root/wmi -ClassName BatteryStatus -EA 0 | Select-Object -First 1 "
        "Charging,Discharging,ChargeRate,DischargeRate,RemainingCapacity,Voltage;"
        "$f=Get-CimInstance -Namespace root/wmi -ClassName BatteryFullChargedCapacity -EA 0 | Select-Object -First 1 FullChargedCapacity;"
        "$d=Get-CimInstance -Namespace root/wmi -ClassName BatteryStaticData -EA 0 | Select-Object -First 1 DesignedCapacity;"
        "$c=Get-CimInstance -Namespace root/wmi -ClassName BatteryCycleCount -EA 0 | Select-Object -First 1 CycleCount;"
        "@{s=$s;f=$f;d=$d;c=$c} | ConvertTo-Json -Depth 3 -Compress")
    if not data or not data.get('s'):
        return None
    st = data['s']
    out = {'charging': bool(st.get('Charging')), 'discharging': bool(st.get('Discharging'))}
    mw = st.get('DischargeRate') if st.get('Discharging') else st.get('ChargeRate')
    if mw:
        out['rate_w'] = abs(float(mw)) / 1000.0
    if st.get('Voltage'):
        out['voltage'] = float(st['Voltage']) / 1000.0
    if st.get('RemainingCapacity') is not None:
        out['now_wh'] = float(st['RemainingCapacity']) / 1000.0
    full = (data.get('f') or {}).get('FullChargedCapacity')
    design = (data.get('d') or {}).get('DesignedCapacity')
    if full:
        out['full_wh'] = float(full) / 1000.0
    if design:
        out['design_wh'] = float(design) / 1000.0
    if full and design:
        out['health'] = min(100.0, float(full) / float(design) * 100.0)
    cyc = (data.get('c') or {}).get('CycleCount')
    if cyc is not None:
        out['cycles'] = int(cyc)
    return out


def _battery_linux():
    base = Path('/sys/class/power_supply')
    if not base.exists():
        return None
    for bat in sorted(base.glob('BAT*')):
        def rd(name):
            try:
                return (bat / name).read_text().strip()
            except OSError:
                return None
        status = (rd('status') or '').lower()
        out = {'charging': status == 'charging', 'discharging': status == 'discharging'}
        volt = _num(rd('voltage_now'))
        volt = volt / 1e6 if volt else None
        power = _num(rd('power_now'))
        if power:
            out['rate_w'] = power / 1e6
        elif volt and _num(rd('current_now')):
            out['rate_w'] = _num(rd('current_now')) / 1e6 * volt
        if volt:
            out['voltage'] = volt
        for key, f in (('now_wh', 'energy_now'), ('full_wh', 'energy_full'), ('design_wh', 'energy_full_design')):
            v = _num(rd(f))
            if v:
                out[key] = v / 1e6
        if 'full_wh' not in out and volt:                       # some laptops report charge (Ah) instead of energy
            for key, f in (('now_wh', 'charge_now'), ('full_wh', 'charge_full'), ('design_wh', 'charge_full_design')):
                v = _num(rd(f))
                if v:
                    out[key] = v / 1e6 * volt
        if out.get('full_wh') and out.get('design_wh'):
            out['health'] = min(100.0, out['full_wh'] / out['design_wh'] * 100.0)
        cyc = _num(rd('cycle_count'))
        if cyc is not None:
            out['cycles'] = int(cyc)
        return out
    return None


def _battery_lhm():
    """Battery sensors that LibreHardwareMonitor exposes (when it is running)."""
    rows = [s for s in (_cached('lhm', 1.0, _lhm) or []) if re.search(r'batter', s['hardware'], re.I)]
    if not rows:
        return None
    out = {}
    for r in rows:
        n = r['name'].lower()
        if 'discharge rate' in n:
            out['rate_w'] = r['value']; out['discharging'] = r['value'] > 0
        elif 'charge rate' in n:
            out['rate_w'] = r['value']; out['charging'] = r['value'] > 0
        elif 'voltage' in n:
            out['voltage'] = r['value']
        elif 'degradation' in n:
            out['health'] = max(0.0, 100.0 - r['value'])
        elif 'designed' in n:
            out['design_wh'] = r['value'] / (1000.0 if r['unit'].lower().startswith('m') else 1.0)
        elif 'full' in n:
            out['full_wh'] = r['value'] / (1000.0 if r['unit'].lower().startswith('m') else 1.0)
        elif 'remaining capacity' in n:
            out['now_wh'] = r['value'] / (1000.0 if r['unit'].lower().startswith('m') else 1.0)
    return out or None


def _battery_extra():
    lhm = _battery_lhm()
    extra = _bg('batx', 8.0, _battery_windows if IS_WIN else _battery_linux) or {}
    merged = dict(extra)
    if lhm:
        merged.update({k: v for k, v in lhm.items() if v is not None})
    return merged


def _battery():
    b = psutil.sensors_battery() if hasattr(psutil, 'sensors_battery') else None
    if not b:
        return None
    ex = _battery_extra()
    plugged = bool(b.power_plugged)
    full = b.percent >= 99.5
    if ex.get('charging') or (plugged and not full and not ex.get('discharging')):
        state = 'charging'
    elif plugged and full:
        state = 'full'
    elif plugged:
        state = 'plugged'
    else:
        state = 'discharging'
    secs = b.secsleft if (b.secsleft and b.secsleft > 0) else None
    rate = ex.get('rate_w')
    if rate and state == 'discharging' and ex.get('now_wh'):
        secs = secs or int(ex['now_wh'] / rate * 3600)
    if rate and state == 'charging' and ex.get('now_wh') and ex.get('full_wh') and ex['full_wh'] > ex['now_wh']:
        secs = int((ex['full_wh'] - ex['now_wh']) / rate * 3600)
    return {'percent': b.percent, 'plugged': plugged, 'state': state, 'secs_left': secs, 'rate_w': rate,
            'health': ex.get('health'), 'cycles': ex.get('cycles'), 'voltage': ex.get('voltage'),
            'now_wh': ex.get('now_wh'), 'full_wh': ex.get('full_wh'), 'design_wh': ex.get('design_wh')}


def _power_plan():
    def read():
        if IS_WIN:
            out = subprocess.run(['powercfg', '/getactivescheme'], capture_output=True, text=True, timeout=5, creationflags=NO_WINDOW)
            m = re.search(r'\(([^)]+)\)\s*$', out.stdout.strip())
            return m.group(1) if m else None
        out = subprocess.run(['powerprofilesctl', 'get'], capture_output=True, text=True, timeout=3)
        return out.stdout.strip() or None
    return _bg('plan', 60.0, read)


def _power(sensors, gpu, battery):
    cpu_w = sensors.get('cpu_power')
    gpu_w = None
    for g in gpu.get('items') or []:
        if g.get('power') is not None:
            gpu_w = (gpu_w or 0) + g['power']
    if gpu_w is None:                                           # LibreHardwareMonitor can report it too
        for p in sensors.get('power') or []:
            if re.search(r'nvidia|radeon|geforce|quadro|gpu', p['hardware'], re.I):
                gpu_w = (gpu_w or 0) + p['value']
    system_w = battery['rate_w'] if battery and battery['state'] == 'discharging' and battery.get('rate_w') else None
    charge_w = battery['rate_w'] if battery and battery['state'] == 'charging' and battery.get('rate_w') else None
    measured = (cpu_w or 0) + (gpu_w or 0) if (cpu_w is not None or gpu_w is not None) else None
    return {'cpu_w': cpu_w, 'gpu_w': gpu_w, 'system_w': system_w, 'charge_w': charge_w, 'measured_w': measured,
            'plan': _power_plan(), 'rate_per_kwh': float(getattr(settings, 'SYSMON_RATE_PER_KWH', 8)),
            'currency': getattr(settings, 'SYSMON_CURRENCY', '₹')}


# ------------------------------------------------------------------ alerts
def _alerts(s):
    t, out = THRESHOLDS, []

    def add(level, text):
        out.append({'level': level, 'text': text})

    if s['cpu']['percent'] >= t['cpu']:
        add('crit', f"CPU is at {s['cpu']['percent']:.0f}%")
    if s['ram']['percent'] >= t['ram']:
        add('crit', f"Memory is at {s['ram']['percent']:.0f}% - free some RAM or close programs")
    for d in s['drives']:
        free_gb = d['free'] / 1024 ** 3
        if d['total'] < 2 * 1024 ** 3:            # ignore tiny system partitions
            continue
        if d['percent'] >= t['disk'] or free_gb < t['disk_free_gb']:
            add('warn', f"Drive {d['mount']} is {d['percent']:.0f}% full ({free_gb:.1f} GB free)")
    ct = s['sensors']['cpu_temp']
    if ct is not None and ct >= t['cpu_temp']:
        add('crit', f'CPU temperature is {ct:.0f}°C')
    for g in s['gpu']['items']:
        if g['temp'] is not None and g['temp'] >= t['gpu_temp']:
            add('crit', f"GPU temperature is {g['temp']:.0f}°C")
        if g['util'] is not None and g['util'] >= t['gpu']:
            add('warn', f"GPU load is {g['util']:.0f}%")
    b = s['battery']
    if b and not b['plugged'] and b['percent'] is not None and b['percent'] <= t['battery']:
        add('warn', f"Battery is {b['percent']:.0f}% and not charging - the server may switch off")
    if b and b.get('health') is not None and b['health'] < t.get('battery_health', 60):
        add('warn', f"Battery health is {b['health']:.0f}% of its original capacity - consider replacing it")
    return out


# ------------------------------------------------------------------ public
def snapshot(heavy=False):
    if psutil is None:
        return {'ok': False, 'error': 'psutil is not installed. Run:  pip install psutil'}
    with _cpu_lock:
        total = psutil.cpu_percent(None)
        per = psutil.cpu_percent(None, percpu=True)
    freq = None
    try:
        f = psutil.cpu_freq()
        freq = {'current': f.current, 'max': f.max} if f else None
    except Exception:
        pass
    vm, sw = psutil.virtual_memory(), psutil.swap_memory()
    net, dio = psutil.net_io_counters(), None
    try:
        d = psutil.disk_io_counters()
        dio = {'read': d.read_bytes, 'write': d.write_bytes} if d else None
    except Exception:
        pass
    try:
        battery = _battery()
    except Exception:
        battery = None
    sensors = _sensors()
    gpu = _cached('gpu', 0.9, _gpus)
    snap = {'ok': True, 'ts': time.time(),
            'cpu': {'percent': total, 'per_core': per, 'freq': freq, 'load': None},
            'ram': {'total': vm.total, 'used': vm.total - vm.available, 'available': vm.available, 'percent': vm.percent},
            'swap': {'total': sw.total, 'used': sw.used, 'percent': sw.percent},
            'gpu': gpu, 'sensors': sensors, 'drives': _drives(),
            'net': {'sent': net.bytes_sent, 'recv': net.bytes_recv, 'errors': net.errin + net.errout, 'drops': net.dropin + net.dropout},
            'disk_io': dio, 'battery': battery, 'power': _power(sensors, gpu, battery), 'thresholds': THRESHOLDS}
    if hasattr(os, 'getloadavg'):
        try:
            snap['cpu']['load'] = os.getloadavg()
        except OSError:
            pass
    snap['alerts'] = _alerts(snap)
    if heavy:
        snap['processes'] = _processes()
        snap['info'] = _info()
    return snap