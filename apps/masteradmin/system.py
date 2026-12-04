import csv
import io
import json
import platform
import re
import socket
import subprocess
import sys
from datetime import datetime, timezone
from urllib.error import HTTPError, URLError
from urllib.request import Request, urlopen

import psutil
from django.conf import settings


DEFAULT_THRESHOLDS = {
    'cpu': 85,
    'ram': 85,
    'cpu_temp': 85,
    'gpu_temp': 80,
    'disk_free_gb': 20,
}


def _nvidia_gpus():
    command = [
        'nvidia-smi',
        '--query-gpu=name,temperature.gpu,utilization.gpu,memory.used,memory.total',
        '--format=csv,noheader,nounits',
    ]
    try:
        result = subprocess.run(command, capture_output=True, text=True, timeout=2, check=True)
    except (OSError, subprocess.SubprocessError) as exc:
        return {'available': False, 'message': str(exc), 'devices': []}

    devices = []
    for row in csv.reader(io.StringIO(result.stdout)):
        if len(row) != 5:
            continue
        try:
            devices.append({
                'name': row[0].strip(),
                'temperature_c': float(row[1]),
                'utilization_percent': float(row[2]),
                'memory_used_mb': float(row[3]),
                'memory_total_mb': float(row[4]),
            })
        except ValueError:
            continue
    return {'available': bool(devices), 'message': '', 'devices': devices}


def _hardware_sensors():
    url = getattr(settings, 'SYSMON_LHM_URL', 'http://127.0.0.1:8085/data.json')
    request = Request(url, headers={'Accept': 'application/json'})
    try:
        with urlopen(request, timeout=1.5) as response:
            data = json.loads(response.read().decode('utf-8'))
    except (HTTPError, URLError, TimeoutError, OSError, UnicodeDecodeError, json.JSONDecodeError) as exc:
        return {'available': False, 'message': str(exc), 'sensors': []}

    sensors = []

    def visit(node, parents=()):
        if isinstance(node, dict):
            text = str(node.get('Text') or node.get('Name') or '').strip()
            path = parents + ((text,) if text else ())
            value = node.get('Value')
            label = text.split(' : ', 1)[0].strip()
            combined = ' '.join(path).lower()
            if value is not None and any(term in combined for term in ('temperature', 'fan', 'clock', 'power')):
                value_text = str(value).strip()
                number = re.search(r'-?\d+(?:[.,]\d+)?', value_text)
                if number:
                    sensors.append({
                        'name': label or path[-1],
                        'path': ' / '.join(path),
                        'value': value_text,
                        'number': float(number.group().replace(',', '.')),
                    })
            children = node.get('Children', [])
            if isinstance(children, dict):
                children = children.values()
            for child in children if isinstance(children, (list, tuple, type({}.values())) ) else ():
                visit(child, path)
        elif isinstance(node, list):
            for child in node:
                visit(child, parents)

    visit(data)
    return {'available': True, 'message': '', 'sensors': sensors}


def _processes():
    processes = []
    for process in psutil.process_iter(['pid', 'name', 'memory_percent']):
        try:
            info = process.info
            processes.append({
                'pid': info['pid'],
                'name': info['name'] or 'Unknown',
                'cpu_percent': process.cpu_percent(interval=None),
                'memory_percent': round(info.get('memory_percent') or 0, 2),
            })
        except (psutil.Error, OSError):
            continue
    return sorted(processes, key=lambda row: (row['cpu_percent'], row['memory_percent']), reverse=True)[:10]


def _disk_usage():
    disks = []
    for partition in psutil.disk_partitions(all=False):
        try:
            usage = psutil.disk_usage(partition.mountpoint)
        except (psutil.Error, OSError):
            continue
        disks.append({
            'device': partition.device,
            'mountpoint': partition.mountpoint,
            'filesystem': partition.fstype,
            'total_bytes': usage.total,
            'used_bytes': usage.used,
            'free_bytes': usage.free,
            'percent': usage.percent,
        })
    return disks


def collect_system_snapshot():
    thresholds = dict(DEFAULT_THRESHOLDS)
    thresholds.update(getattr(settings, 'SYSMON_THRESHOLDS', {}))

    cpu_frequency = psutil.cpu_freq()
    memory = psutil.virtual_memory()
    disks = _disk_usage()
    network = psutil.net_io_counters()
    try:
        disk_io = psutil.disk_io_counters()
    except (psutil.Error, OSError):
        disk_io = None

    lhm = _hardware_sensors()
    gpus = _nvidia_gpus()
    sensors = lhm['sensors']
    cpu_temperatures = [
        row['number'] for row in sensors
        if 'temperature' in row['path'].lower() and 'cpu' in row['path'].lower()
    ]
    gpu_temperatures = [
        row['number'] for row in sensors
        if 'temperature' in row['path'].lower() and 'gpu' in row['path'].lower()
    ]
    processes = _processes()
    boot_time = psutil.boot_time()
    now = datetime.now(timezone.utc)

    cpu_percent = psutil.cpu_percent(interval=None)
    snapshot = {
        'timestamp': now.isoformat(),
        'host': {
            'name': socket.gethostname(),
            'platform': platform.platform(),
            'python': sys.version.split()[0],
            'boot_time': datetime.fromtimestamp(boot_time, timezone.utc).isoformat(),
            'uptime_seconds': max(0, int(now.timestamp() - boot_time)),
            'logical_cpus': psutil.cpu_count(logical=True) or 0,
            'physical_cpus': psutil.cpu_count(logical=False) or 0,
        },
        'cpu': {
            'percent': cpu_percent,
            'frequency_mhz': cpu_frequency.current if cpu_frequency else None,
            'temperature_c': max(cpu_temperatures) if cpu_temperatures else None,
        },
        'memory': {
            'total_bytes': memory.total,
            'used_bytes': memory.used,
            'available_bytes': memory.available,
            'percent': memory.percent,
        },
        'disks': disks,
        'network': {
            'bytes_sent': network.bytes_sent,
            'bytes_received': network.bytes_recv,
            'packets_sent': network.packets_sent,
            'packets_received': network.packets_recv,
        },
        'disk_io': {
            'read_bytes': disk_io.read_bytes if disk_io else None,
            'write_bytes': disk_io.write_bytes if disk_io else None,
        },
        'gpu': gpus,
        'hardware_monitor': lhm,
        'gpu_temperature_c': max(gpu_temperatures) if gpu_temperatures else (
            max((device['temperature_c'] for device in gpus['devices']), default=None)
        ),
        'processes': processes,
    }

    alerts = []
    if cpu_percent >= thresholds['cpu']:
        alerts.append({'level': 'warning', 'title': 'High CPU usage', 'detail': f'{cpu_percent:.1f}% in use'})
    if memory.percent >= thresholds['ram']:
        alerts.append({'level': 'warning', 'title': 'High memory usage', 'detail': f'{memory.percent:.1f}% in use'})
    cpu_temp = snapshot['cpu']['temperature_c']
    if cpu_temp is not None and cpu_temp >= thresholds['cpu_temp']:
        alerts.append({'level': 'critical', 'title': 'High CPU temperature', 'detail': f'{cpu_temp:.1f} °C'})
    gpu_temp = snapshot['gpu_temperature_c']
    if gpu_temp is not None and gpu_temp >= thresholds['gpu_temp']:
        alerts.append({'level': 'critical', 'title': 'High GPU temperature', 'detail': f'{gpu_temp:.1f} °C'})
    for disk in disks:
        free_gb = disk['free_bytes'] / (1024 ** 3)
        if free_gb < thresholds['disk_free_gb']:
            alerts.append({
                'level': 'warning',
                'title': f'Low disk space: {disk["mountpoint"]}',
                'detail': f'{free_gb:.1f} GB free',
            })
    snapshot['alerts'] = alerts
    return snapshot
