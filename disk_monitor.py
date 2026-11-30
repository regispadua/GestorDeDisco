# -*- coding: utf-8 -*-
"""Monitor de I/O em tempo real e diagnóstico de lentidão.

Le contadores por disco físico e por processo, calcula taxas, latência e
ocupação e produz um veredito simples: o que esta deixando o PC lento.
"""
import os
import time

import psutil


def _safe_io(p):
    try:
        return p.io_counters()
    except Exception:
        return None


class Monitor:
    def __init__(self):
        self.prev = None
        self.prev_ts = None
        self.prev_proc = {}
        self.history = {"read": [], "write": [], "latency": []}

    def sample(self):
        now = time.monotonic()
        io = psutil.disk_io_counters(perdisk=True, nowrap=True) or {}
        disks = {}
        for name, c in io.items():
            disks[name] = {
                "read_bytes": c.read_bytes, "write_bytes": c.write_bytes,
                "read_count": c.read_count, "write_count": c.write_count,
                "read_time": c.read_time, "write_time": c.write_time,
            }
        top = self._process_rates()
        result = {
            "ts": now,
            "dt": (now - self.prev_ts) if self.prev_ts else 0.0,
            "disks": {},
            "total": {"read_bps": 0.0, "write_bps": 0.0, "iops": 0.0, "latency_ms": 0.0},
            "top": top,
            "cpu": psutil.cpu_percent(interval=None),
            "mem": psutil.virtual_memory().percent,
        }
        if self.prev and result["dt"] > 0:
            dt = result["dt"]
            total_r = total_w = total_ops = total_ms = 0
            for name, cur in disks.items():
                old = self.prev.get(name)
                if not old:
                    continue
                dr = max(0, cur["read_bytes"] - old["read_bytes"])
                dw = max(0, cur["write_bytes"] - old["write_bytes"])
                rc = max(0, cur["read_count"] - old["read_count"])
                wc = max(0, cur["write_count"] - old["write_count"])
                rt = max(0, cur["read_time"] - old["read_time"])
                wt = max(0, cur["write_time"] - old["write_time"])
                ops = rc + wc
                busy = min(100.0, (rt + wt) / (dt * 1000.0) * 100.0)
                latency = ((rt + wt) / ops) if ops else 0.0
                disks[name].update({
                    "read_bps": dr / dt, "write_bps": dw / dt,
                    "iops": ops / dt, "busy_pct": busy, "latency_ms": latency,
                })
                total_r += dr
                total_w += dw
                total_ops += ops
                total_ms += rt + wt
            result["disks"] = disks
            result["total"] = {
                "read_bps": total_r / dt, "write_bps": total_w / dt,
                "iops": total_ops / dt,
                "latency_ms": (total_ms / total_ops) if total_ops else 0.0,
                "busy_pct": min(100.0, total_ms / (dt * 1000.0) * 100.0),
            }
            self.history["read"].append(result["total"]["read_bps"] / (1024 ** 2))
            self.history["write"].append(result["total"]["write_bps"] / (1024 ** 2))
            self.history["latency"].append(result["total"]["latency_ms"])
            for key in self.history:
                self.history[key] = self.history[key][-120:]
        else:
            for name, cur in disks.items():
                cur.update({"read_bps": 0.0, "write_bps": 0.0, "iops": 0.0,
                            "busy_pct": 0.0, "latency_ms": 0.0})
            result["disks"] = disks
        self.prev = disks
        self.prev_ts = now
        return result

    def _process_rates(self):
        now = time.monotonic()
        out = []
        current = {}
        for p in psutil.process_iter(["pid", "name", "create_time"]):
            io = _safe_io(p)
            if not io:
                continue
            key = (p.info.get("pid"), p.info.get("create_time"))
            current[key] = (io.read_bytes, io.write_bytes)
            old = self.prev_proc.get(key)
            if old:
                dt = max(0.001, now - self._proc_ts) if getattr(self, "_proc_ts", None) else 1.0
                dr = max(0, io.read_bytes - old[0]) / dt
                dw = max(0, io.write_bytes - old[1]) / dt
                if dr + dw > 0:
                    out.append({
                        "pid": p.info.get("pid"),
                        "name": p.info.get("name") or "?",
                        "read_bps": dr, "write_bps": dw,
                    })
        self.prev_proc = current
        self._proc_ts = now
        out.sort(key=lambda x: -(x["read_bps"] + x["write_bps"]))
        return out[:12]


def diagnose(sample):
    """Gera um veredito legivel sobre a causa da lentidão."""
    findings = []
    total = sample.get("total") or {}
    busy = total.get("busy_pct") or 0
    latency = total.get("latency_ms") or 0
    iops = total.get("iops") or 0
    if busy >= 85 and latency >= 20:
        findings.append(("critico", f"Disco saturado: {busy:.0f}% de ocupação e {latency:.1f} ms por operação. "
                                    "Isso costuma ser a causa principal da lentidão."))
    elif busy >= 70:
        findings.append(("alerta", f"Disco com ocupação alta ({busy:.0f}%). Pode haver fila de I/O."))
    if latency >= 50:
        findings.append(("critico", f"Latência muito alta ({latency:.1f} ms). Verifique cabo/porta, "
                                    "saude SMART e se o disco e HDD."))
    elif latency >= 20 and busy < 85:
        findings.append(("alerta", f"Latência elevada ({latency:.1f} ms) mesmo com ocupação moderada."))
    top = (sample.get("top") or [])
    if top:
        p = top[0]
        rate = (p["read_bps"] + p["write_bps"]) / (1024 ** 2)
        if rate >= 20:
            findings.append(("info", f"Maior consumidor de I/O: {p['name']} (PID {p['pid']}) "
                                     f"com {rate:.1f} MB/s."))
    cpu = sample.get("cpu") or 0
    mem = sample.get("mem") or 0
    if cpu >= 85:
        findings.append(("alerta", f"CPU em {cpu:.0f}%. O gargalo pode ser processamento, não disco."))
    if mem >= 90:
        findings.append(("alerta", f"Memória RAM em {mem:.0f}%. O Windows pode estar paginando para o disco."))
    try:
        usage = psutil.disk_usage(os.environ.get("SystemDrive", "C:") + "\\")
        if usage.percent >= 92:
            findings.append(("critico", f"Volume do Windows com {usage.percent:.0f}% ocupado. "
                                        "Libere espaço para evitar degradacao."))
    except Exception:
        pass
    if not findings:
        findings.append(("ok", "Nenhum gargalo evidente neste instante. O sistema responde dentro do normal."))
    return findings


def quick_diagnosis(wait=1.2):
    m = Monitor()
    m.sample()
    time.sleep(wait)
    s = m.sample()
    return s, diagnose(s)
