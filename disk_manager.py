# -*- coding: utf-8 -*-
"""Gestor de Disco - analise de espaco + saude (v3)."""
import os, sys, threading, subprocess, sqlite3, hashlib, csv, json
import tkinter as tk
from tkinter import ttk, filedialog, messagebox
from datetime import datetime
import psutil
import squarify
import matplotlib
matplotlib.use("TkAgg")
from matplotlib.figure import Figure
from matplotlib.backends.backend_tkagg import FigureCanvasTkAgg
from send2trash import send2trash

SMARTCTL = r"C:\Program Files\smartmontools\bin\smartctl.exe"
DB_PATH = os.path.join(os.path.dirname(os.path.abspath(__file__)), "disk_health.db")
VERSION = "3.1"
BUILD_DATE = "30/11/2026"
AUTHOR = "Regis Padua"

def fmt_size(b):
    for unit in ("B", "KB", "MB", "GB", "TB", "PB"):
        if abs(b) < 1024:
            return f"{b:.2f} {unit}"
        b /= 1024
    return f"{b:.2f} EB"

def dir_size_fast(path, cancel):
    total = 0
    try:
        with os.scandir(path) as it:
            for entry in it:
                if cancel.is_set():
                    return 0
                try:
                    if entry.is_file(follow_symlinks=False):
                        total += entry.stat(follow_symlinks=False).st_size
                    elif entry.is_dir(follow_symlinks=False):
                        total += dir_size_fast(entry.path, cancel)
                except OSError:
                    pass
    except OSError:
        pass
    return total

def smartctl_list_drives():
    drives = []
    if not os.path.exists(SMARTCTL):
        return drives
    try:
        out = subprocess.run([SMARTCTL, "--scan"], capture_output=True, text=True, timeout=30)
        for line in out.stdout.splitlines():
            parts = line.split()
            if parts:
                drives.append(parts[0])
    except Exception:
        pass
    return drives

def smartctl_info(dev):
    info = {"device": dev, "model": "", "serial": "", "capacity": "", "health": "",
            "temp": None, "hours": None, "attributes": [], "type": "", "space_total": None,
            "space_used": None, "space_free": None}
    if not os.path.exists(SMARTCTL):
        return info
    try:
        out = subprocess.run([SMARTCTL, "-a", dev], capture_output=True, text=True, timeout=60)
        text = out.stdout
        for line in text.splitlines():
            low = line.lower()
            if "device model" in low or "model number" in low or "model family" in low:
                info["model"] = line.split(":", 1)[-1].strip() or info["model"]
            elif "serial number" in low:
                info["serial"] = line.split(":", 1)[-1].strip()
            elif "user capacity" in low:
                info["capacity"] = line.split(":", 1)[-1].strip()
            elif "smart overall-health" in low or "smart health status" in low:
                info["health"] = line.split(":", 1)[-1].strip() if ":" in line else line.strip()
            elif "temperature" in low and "celsius" in low:
                toks = line.split()
                for t in reversed(toks):
                    if t.isdigit():
                        info["temp"] = int(t)
                        break
            elif "power_on_hours" in low or "power on hours" in low:
                toks = line.split()
                for t in reversed(toks):
                    if t.isdigit():
                        info["hours"] = int(t)
                        break
        in_attr = False
        for line in text.splitlines():
            if "ID#" in line and "ATTRIBUTE_NAME" in line:
                in_attr = True
                continue
            if in_attr:
                if not line.strip():
                    in_attr = False
                    continue
                toks = line.split()
                if len(toks) >= 10 and toks[0].isdigit():
                    try:
                        info["attributes"].append((int(toks[0]), toks[1], toks[-1]))
                    except ValueError:
                        pass
        lowt = text.lower()
        info["type"] = "SSD" if ("solid state" in lowt or "ssd" in lowt) else "HDD"
    except Exception as e:
        info["health"] = f"erro: {e}"
    return info

def init_db():
    conn = sqlite3.connect(DB_PATH)
    c = conn.cursor()
    c.execute("""CREATE TABLE IF NOT EXISTS readings (
        id INTEGER PRIMARY KEY AUTOINCREMENT,
        ts TEXT, device TEXT, health TEXT, temp INTEGER, hours INTEGER, raw TEXT)""")
    conn.commit()
    conn.close()

def save_reading(info):
    try:
        conn = sqlite3.connect(DB_PATH)
        c = conn.cursor()
        c.execute("INSERT INTO readings (ts,device,health,temp,hours,raw) VALUES (?,?,?,?,?,?)",
                  (datetime.now().isoformat(), info["device"], info["health"],
                   info["temp"], info["hours"], json.dumps(info["attributes"])))
        conn.commit()
        conn.close()
    except Exception:
        pass

def load_history(device, limit=50):
    try:
        conn = sqlite3.connect(DB_PATH)
        c = conn.cursor()
        c.execute("SELECT ts,health,temp,hours FROM readings WHERE device=? ORDER BY id DESC LIMIT ?",
                  (device, limit))
        rows = c.fetchall()
        conn.close()
        return rows
    except Exception:
        return []

init_db()

VERSION = "3.1"

class DiskManagerApp(tk.Tk):
    def __init__(self):
        super().__init__()
        self.title(f"Gestor de Disco v{VERSION}")
        menubar = tk.Menu(self)
        help_menu = tk.Menu(menubar, tearoff=0)
        help_menu.add_command(label="Sobre", command=self._show_about)
        menubar.add_cascade(label="Ajuda", menu=help_menu)
        self.config(menu=menubar)
        self.geometry("1100x760")
        self.minsize(900, 600)
        try:
            self.style = ttk.Style(self)
            self.style.theme_use("clam")
        except Exception:
            pass

        nb = ttk.Notebook(self)
        nb.pack(fill="both", expand=True, padx=6, pady=6)
        self.space_tab = ttk.Frame(nb)
        self.health_tab = ttk.Frame(nb)
        self.dup_tab = ttk.Frame(nb)
        self.clean_tab = ttk.Frame(nb)
        nb.add(self.space_tab, text="Espaco em disco")
        nb.add(self.health_tab, text="Saude do disco")
        nb.add(self.dup_tab, text="Duplicatas")
        nb.add(self.clean_tab, text="Limpeza")

        self._build_space()
        self._build_health()
        self._build_dup()
        self._build_clean()

    # ===== ESPACO =====
    def _build_space(self):
        top = ttk.Frame(self.space_tab)
        top.pack(fill="x", padx=4, pady=4)
        ttk.Label(top, text="Pasta/Disco:").pack(side="left")
        self.path_var = tk.StringVar(value="C:\\")
        ttk.Entry(top, textvariable=self.path_var, width=40).pack(side="left", padx=4)
        ttk.Button(top, text="Procurar...", command=self._browse).pack(side="left")
        self.scan_btn = ttk.Button(top, text="Analisar", command=self._start_scan)
        self.scan_btn.pack(side="left", padx=4)
        self.stop_btn = ttk.Button(top, text="Parar", command=lambda: getattr(self, "_cancel", None) and self._cancel.set())
        self.stop_btn.pack(side="left", padx=4)
        ttk.Button(top, text="Exportar CSV", command=self._export_csv).pack(side="left", padx=4)
        ttk.Button(top, text="Exportar HTML", command=self._export_html).pack(side="left", padx=4)

        self.progress = ttk.Progressbar(self.space_tab, mode="indeterminate")
        self.progress.pack(fill="x", padx=4, pady=2)
        self.status_var = tk.StringVar(value="Pronto.")
        ttk.Label(self.space_tab, textvariable=self.status_var).pack(anchor="w", padx=4)

        paned = tk.PanedWindow(self.space_tab, orient="horizontal")
        paned.pack(fill="both", expand=True, padx=4, pady=4)

        left = ttk.Frame(paned)
        cols = ("nome", "tamanho", "caminho")
        self.tree = ttk.Treeview(left, columns=cols, show="headings")
        self.tree.heading("nome", text="Pasta/Arquivo")
        self.tree.heading("tamanho", text="Tamanho")
        self.tree.heading("caminho", text="Caminho")
        self.tree.column("nome", width=220)
        self.tree.column("tamanho", width=110, anchor="e")
        self.tree.column("caminho", width=400)
        vsb = ttk.Scrollbar(left, orient="vertical", command=self.tree.yview)
        self.tree.configure(yscrollcommand=vsb.set)
        self.tree.pack(side="left", fill="both", expand=True)
        vsb.pack(side="right", fill="y")
        paned.add(left, width=520)

        right = ttk.Frame(paned)
        self.fig = Figure(figsize=(6, 7), dpi=90)
        self.ax = self.fig.add_subplot(111)
        self.canvas = FigureCanvasTkAgg(self.fig, master=right)
        self.canvas.get_tk_widget().pack(fill="both", expand=True)
        paned.add(right, width=470)

        self._scan_results = []

    def _browse(self):
        d = filedialog.askdirectory(initialdir=self.path_var.get() or "C:\\")
        if d:
            self.path_var.set(d)

    def _start_scan(self):
        path = self.path_var.get().strip()
        if not path or not os.path.exists(path):
            messagebox.showerror("Erro", "Caminho invalido.")
            return
        self._cancel = threading.Event()
        self.scan_btn.config(state="disabled")
        self.tree.delete(*self.tree.get_children())
        self.status_var.set("Analisando... (pode levar alguns minutos em discos grandes)")
        self.progress.start(10)
        threading.Thread(target=self._scan, args=(path,), daemon=True).start()

    def _scan(self, root):
        agg = {}
        try:
            with os.scandir(root) as it:
                entries = list(it)
            for e in entries:
                if self._cancel.is_set():
                    break
                if e.is_dir(follow_symlinks=False):
                    s = dir_size_fast(e.path, self._cancel)
                    agg[e.name] = (s, e.path)
                elif e.is_file(follow_symlinks=False):
                    try:
                        sz = e.stat(follow_symlinks=False).st_size
                    except OSError:
                        sz = 0
                    agg.setdefault("(arquivos na raiz)", [0, root])
                    agg["(arquivos na raiz)"][0] += sz
            for k, v in list(agg.items()):
                if isinstance(v, list):
                    agg[k] = (v[0], v[1])
            rows = sorted(agg.items(), key=lambda x: x[1][0], reverse=True)
            self._scan_results = rows
            total = sum(s for _, (s, _) in rows)
            def update_ui():
                self.tree.delete(*self.tree.get_children())
                for name, (size, p) in rows:
                    self.tree.insert("", "end", values=(name, fmt_size(size), p))
                self.status_var.set(f"Concluido: {len(rows)} itens | Total: {fmt_size(total)}")
                self._draw_treemap(rows)
            self.after(0, update_ui)
        except Exception as e:
            self.after(0, lambda: self.status_var.set(f"Erro: {e}"))
        finally:
            if getattr(self, "_cancel", None) and self._cancel.is_set():
                self.after(0, lambda: self.status_var.set("Interrompido pelo usuario."))
            self.after(0, lambda: (self.progress.stop(), self.scan_btn.config(state="normal")))

    def _draw_treemap(self, rows):
        self.ax.clear()
        filtered = [(n, s) for n, (s, _) in rows if s > 0]
        if not filtered:
            self.canvas.draw_idle()
            return
        filtered.sort(key=lambda x: x[1], reverse=True)
        # limit to top 15 + outros
        top = filtered[:15]
        if len(filtered) > 15:
            other = sum(s for _, s in filtered[15:])
            top.append(("Outros", other))
        names = [n for n, _ in top][::-1]
        sizes = [s for _, s in top][::-1]
        colors = ["#4C72B0"] * len(names)
        self.ax.barh(names, sizes, color=colors)
        self.ax.set_xlabel("Tamanho")
        self.ax.set_title("Espaco por pasta (top 15)")
        # format x ticks as sizes
        self.ax.xaxis.set_major_formatter(lambda x, pos: fmt_size(x))
        for label in self.ax.get_xticklabels():
            label.set_rotation(30)
            label.set_horizontalalignment("right")
        self.fig.tight_layout(rect=[0, 0.03, 1, 0.97])
        self.canvas.draw_idle()
        self.canvas.flush_events()

    def _export_csv(self):
        if not self._scan_results:
            messagebox.showinfo("Info", "Nada para exportar. Execute uma analise primeiro.")
            return
        f = filedialog.asksaveasfilename(defaultextension=".csv", filetypes=[("CSV", "*.csv")])
        if not f:
            return
        with open(f, "w", newline="", encoding="utf-8") as fh:
            w = csv.writer(fh)
            w.writerow(["Nome", "Tamanho (bytes)", "Caminho"])
            for name, (size, p) in self._scan_results:
                w.writerow([name, size, p])
        messagebox.showinfo("OK", f"Exportado: {f}")

    def _export_html(self):
        if not self._scan_results:
            messagebox.showinfo("Info", "Nada para exportar. Execute uma analise primeiro.")
            return
        f = filedialog.asksaveasfilename(defaultextension=".html", filetypes=[("HTML", "*.html")])
        if not f:
            return
        rows = "".join(f"<tr><td>{n}</td><td>{fmt_size(s)}</td><td>{p}</td></tr>"
                       for n, (s, p) in self._scan_results)
        html = f"""<!doctype html><html><head><meta charset="utf-8"><title>Relatorio de disco</title>
<style>body{{font-family:Segoe UI,Arial}} table{{border-collapse:collapse;width:100%}} td,th{{border:1px solid #ccc;padding:6px}} th{{background:#eee}}</style></head>
<body><h2>Relatorio de espaco em disco</h2><p>Gerado em {datetime.now().strftime('%d/%m/%Y %H:%M')}</p>
<table><tr><th>Pasta</th><th>Tamanho</th><th>Caminho</th></tr>{rows}</table></body></html>"""
        with open(f, "w", encoding="utf-8") as fh:
            fh.write(html)
        messagebox.showinfo("OK", f"Exportado: {f}")

    # ===== SAUDE =====
    def _build_health(self):
        top = ttk.Frame(self.health_tab)
        top.pack(fill="x", padx=4, pady=4)
        ttk.Button(top, text="Atualizar", command=self._load_health).pack(side="left")
        ttk.Button(top, text="Historico (grafico)", command=self._show_history).pack(side="left", padx=4)

        cols = ("disco", "modelo", "tipo", "tamanho", "status", "temp", "horas", "serial")
        self.htree = ttk.Treeview(self.health_tab, columns=cols, show="headings")
        heads = [("disco", 70, "Disco"), ("modelo", 200, "Modelo"), ("tipo", 55, "Tipo"),
                 ("tamanho", 100, "Tamanho"), ("status", 120, "Saude"), ("temp", 60, "Temp"),
                 ("horas", 80, "Horas uso"), ("serial", 140, "Serial")]
        for c, w, t in heads:
            self.htree.heading(c, text=t)
            self.htree.column(c, width=w)
        vsb = ttk.Scrollbar(self.health_tab, orient="vertical", command=self.htree.yview)
        self.htree.configure(yscrollcommand=vsb.set)
        self.htree.pack(side="top", fill="both", expand=True, padx=4, pady=4)
        vsb.pack(side="right", fill="y", pady=4)

        # detalhes em baixo
        self.health_detail = tk.Text(self.health_tab, height=10, wrap="word")
        self.health_detail.pack(side="bottom", fill="x", padx=4, pady=4)
        self.htree.bind("<<TreeviewSelect>>", self._on_health_select)

        self._health_data = []
        self._load_health()

    def _load_health(self):
        for r in self.htree.get_children():
            self.htree.delete(r)
        self._health_data = []
        drives = smartctl_list_drives()
        if not drives:
            try:
                out = subprocess.run(["powershell", "-NoProfile", "-Command",
                                     "Get-PhysicalDisk | Select-Object DeviceId,FriendlyName,Size,HealthStatus | ConvertTo-Json -Compress"],
                                     capture_output=True, text=True, timeout=30)
                data = json.loads(out.stdout.strip() or "[]")
                if isinstance(data, dict):
                    data = [data]
                for d in data:
                    info = {"device": str(d.get("DeviceId")), "model": d.get("FriendlyName", ""),
                            "serial": "", "capacity": fmt_size(d.get("Size") or 0),
                            "health": d.get("HealthStatus", ""), "temp": None, "hours": None,
                            "attributes": [], "type": "", "space_total": d.get("Size"),
                            "space_used": None, "space_free": None}
                    # compute free space via psutil
                    try:
                        for p in psutil.disk_partitions():
                            if p.device.startswith(info["device"]) or info["device"] in p.device:
                                u = psutil.disk_usage(p.mountpoint)
                                info["space_total"] = u.total
                                info["space_used"] = u.used
                                info["space_free"] = u.free
                    except Exception:
                        pass
                    self._health_data.append(info)
                    save_reading(info)
                    self.htree.insert("", "end", values=(info["device"], info["model"], info["type"],
                        info["capacity"], info["health"], "n/d", "n/d", info["serial"]))
                self.status_var.set("Saude carregada via WMI (smartctl nao encontrou discos).")
                return
            except Exception as e:
                messagebox.showerror("Erro", str(e))
                return
        for dev in drives:
            info = smartctl_info(dev)
            info["capacity"] = info["capacity"] or ""
            # map device to a drive letter for space info
            try:
                for p in psutil.disk_partitions():
                    # try matching by model not possible; leave space for all partitions aggregate
                    pass
            except Exception:
                pass
            self._health_data.append(info)
            save_reading(info)
            self.htree.insert("", "end", values=(
                dev, info["model"], info["type"], info["capacity"], info["health"],
                (str(info["temp"]) + " C") if info["temp"] is not None else "n/d",
                str(info["hours"]) if info["hours"] is not None else "n/d",
                info["serial"]))
        self.status_var.set(f"{len(drives)} disco(s) analisado(s) via smartctl.")

    def _on_health_select(self, event):
        sel = self.htree.selection()
        if not sel:
            return
        idx = self.htree.index(sel[0])
        if idx >= len(self._health_data):
            return
        info = self._health_data[idx]
        self.health_detail.delete("1.0", "end")
        lines = [f"Dispositivo: {info['device']}", f"Modelo: {info['model']}",
                 f"Serial: {info['serial']}", f"Capacidade (SMART): {info['capacity']}",
                 f"Saude: {info['health']}", f"Temperatura: {info['temp']} C" if info['temp'] is not None else "Temperatura: n/d",
                 f"Horas de uso: {info['hours']}", f"Tipo: {info['type'] or 'n/d'}", ""]
        # add space info from psutil for matching partitions
        try:
            matched = False
            for p in psutil.disk_partitions():
                u = psutil.disk_usage(p.mountpoint)
                lines.append(f"Particao {p.device} ({p.mountpoint}): Total {fmt_size(u.total)} | Usado {fmt_size(u.used)} | Livre {fmt_size(u.free)} ({u.percent}%)")
                matched = True
            if not matched:
                lines.append("Espaco em disco: n/d")
        except Exception as e:
            lines.append(f"Espaco em disco: erro ({e})")
        lines.append("")
        lines.append("Atributos SMART:")
        for aid, name, raw in info["attributes"]:
            lines.append(f"  {aid:3d}  {name:32s}  {raw}")
        self.health_detail.insert("1.0", "\n".join(lines))

    def _show_history(self):
        sel = self.htree.selection()
        if not sel:
            messagebox.showinfo("Info", "Selecione um disco primeiro.")
            return
        idx = self.htree.index(sel[0])
        dev = self._health_data[idx]["device"]
        rows = load_history(dev)
        if not rows:
            messagebox.showinfo("Info", "Sem historico para este disco.")
            return
        win = tk.Toplevel(self)
        win.title(f"Historico - {dev}")
        win.geometry("600x400")
        txt = tk.Text(win, wrap="none")
        txt.pack(fill="both", expand=True)
        txt.insert("end", f"{'Data/Hora':22s} {'Saude':12s} {'Temp':6s} {'Horas':8s}\n")
        txt.insert("end", "-" * 60 + "\n")
        for ts, health, temp, hours in rows:
            txt.insert("end", f"{ts:22s} {str(health):12s} {str(temp):6s} {str(hours):8s}\n")

    # ===== DUPLICATAS =====
    def _build_dup(self):
        top = ttk.Frame(self.dup_tab)
        top.pack(fill="x", padx=4, pady=4)
        ttk.Label(top, text="Pasta:").pack(side="left")
        self.dup_path = tk.StringVar(value="C:\\")
        ttk.Entry(top, textvariable=self.dup_path, width=40).pack(side="left", padx=4)
        ttk.Button(top, text="Procurar...", command=lambda: self._browse_to(self.dup_path)).pack(side="left")
        ttk.Button(top, text="Buscar duplicatas", command=self._start_dup).pack(side="left", padx=4)
        ttk.Button(top, text="Parar", command=lambda: getattr(self, "_dup_cancel", None) and self._dup_cancel.set()).pack(side="left", padx=4)
        ttk.Button(top, text="Enviar para Lixeira", command=self._trash_dup).pack(side="left", padx=4)

        self.dup_status = tk.StringVar(value="Pronto.")
        ttk.Label(self.dup_tab, textvariable=self.dup_status).pack(anchor="w", padx=4)
        self.dup_progress = ttk.Progressbar(self.dup_tab, mode="determinate", maximum=100)
        self.dup_progress.pack(fill="x", padx=4, pady=2)
        self.dup_dir_var = tk.StringVar(value="")
        ttk.Label(self.dup_tab, textvariable=self.dup_dir_var, foreground="gray").pack(anchor="w", padx=4)

        cols = ("arquivo1", "arquivo2", "tamanho")
        self.dup_tree = ttk.Treeview(self.dup_tab, columns=cols, show="headings")
        self.dup_tree.heading("arquivo1", text="Arquivo 1")
        self.dup_tree.heading("arquivo2", text="Arquivo 2")
        self.dup_tree.heading("tamanho", text="Tamanho")
        self.dup_tree.column("arquivo1", width=420)
        self.dup_tree.column("arquivo2", width=420)
        self.dup_tree.column("tamanho", width=110, anchor="e")
        vsb = ttk.Scrollbar(self.dup_tab, orient="vertical", command=self.dup_tree.yview)
        self.dup_tree.configure(yscrollcommand=vsb.set)
        self.dup_tree.pack(side="left", fill="both", expand=True, padx=4, pady=4)
        vsb.pack(side="right", fill="y", pady=4)
        self._dup_groups = []

    def _browse_to(self, var):
        d = filedialog.askdirectory(initialdir=var.get() or "C:\\")
        if d:
            var.set(d)

    def _start_dup(self):
        path = self.dup_path.get().strip()
        if not path or not os.path.exists(path):
            messagebox.showerror("Erro", "Caminho invalido.")
            return
        self._dup_cancel = threading.Event()
        self.dup_tree.delete(*self.dup_tree.get_children())
        self.dup_status.set("Buscando duplicatas (por tamanho + hash)...")
        self.dup_progress["value"] = 0
        threading.Thread(target=self._find_dup, args=(path,), daemon=True).start()

    def _find_dup(self, root):
        # first pass: collect all files with progress by directory
        all_files = []
        dirs = []
        for dp, dn, fns in os.walk(root, onerror=lambda e: None):
            dirs.append(dp)
        total_dirs = len(dirs) or 1
        done_dirs = 0
        for dp, dn, fns in os.walk(root, onerror=lambda e: None):
            if self._dup_cancel.is_set():
                break
            for f in fns:
                fp = os.path.join(dp, f)
                try:
                    sz = os.path.getsize(fp)
                except OSError:
                    continue
                all_files.append((fp, sz))
            done_dirs += 1
            pct = int(done_dirs / total_dirs * 50)
            self.after(0, lambda p=pct, d=dp: (self.dup_progress.__setitem__("value", p),
                                                self.dup_dir_var.set(f"Lendo: {d}")))
        # group by size
        if self._dup_cancel.is_set():
            self.after(0, lambda: (self.dup_status.set("Interrompido pelo usuario."), self.dup_progress.__setitem__("value", 0)))
            return
        by_size = {}
        for fp, sz in all_files:
            by_size.setdefault(sz, []).append(fp)
        candidates = {sz: files for sz, files in by_size.items() if len(files) > 1 and sz > 0}
        groups = []
        total_cand = len(candidates) or 1
        done_cand = 0
        for sz, files in candidates.items():
            by_hash = {}
            for fp in files:
                try:
                    h = hashlib.md5()
                    with open(fp, "rb") as fh:
                        for chunk in iter(lambda: fh.read(65536), b""):
                            h.update(chunk)
                    by_hash.setdefault(h.hexdigest(), []).append(fp)
                except OSError:
                    pass
            for hsh, fs in by_hash.items():
                if len(fs) > 1:
                    groups.append((fs, sz))
            done_cand += 1
            pct = 50 + int(done_cand / total_cand * 50)
            self.after(0, lambda p=pct: self.dup_progress.__setitem__("value", p))
        self._dup_groups = groups
        def update_ui():
            self.dup_tree.delete(*self.dup_tree.get_children())
            count = 0
            for fs, sz in groups:
                for i in range(1, len(fs)):
                    self.dup_tree.insert("", "end", values=(fs[0], fs[i], fmt_size(sz)))
                    count += 1
            self.dup_status.set(f"Encontrados {len(groups)} grupos de duplicatas ({count} pares).")
            self.dup_progress["value"] = 100
            self.dup_dir_var.set("")
        self.after(0, update_ui)

    def _trash_dup(self):
        sel = self.dup_tree.selection()
        if not sel:
            messagebox.showinfo("Info", "Selecione um par de duplicatas.")
            return
        vals = self.dup_tree.item(sel[0], "values")
        f2 = vals[1]
        if not messagebox.askyesno("Confirmar", f"Enviar para a Lixeira?\n{f2}"):
            return
        try:
            send2trash(f2)
            self.dup_tree.delete(sel[0])
            messagebox.showinfo("OK", "Arquivo enviado para a Lixeira.")
        except Exception as e:
            messagebox.showerror("Erro", str(e))

    # ===== LIMPEZA =====
    def _build_clean(self):
        top = ttk.Frame(self.clean_tab)
        top.pack(fill="x", padx=4, pady=4)
        ttk.Label(top, text="Pasta:").pack(side="left")
        self.clean_path = tk.StringVar(value="C:\\")
        ttk.Entry(top, textvariable=self.clean_path, width=40).pack(side="left", padx=4)
        ttk.Button(top, text="Procurar...", command=lambda: self._browse_to(self.clean_path)).pack(side="left")
        ttk.Button(top, text="Buscar arquivos grandes (>100MB)", command=self._find_large).pack(side="left", padx=4)
        ttk.Button(top, text="Parar", command=lambda: getattr(self, "_clean_cancel", None) and self._clean_cancel.set()).pack(side="left", padx=4)
        ttk.Button(top, text="Enviar selecionados para Lixeira", command=self._trash_selected).pack(side="left", padx=4)

        self.clean_status = tk.StringVar(value="Pronto.")
        ttk.Label(self.clean_tab, textvariable=self.clean_status).pack(anchor="w", padx=4)
        self.clean_progress = ttk.Progressbar(self.clean_tab, mode="indeterminate")
        self.clean_progress.pack(fill="x", padx=4, pady=2)

        cols = ("arquivo", "tamanho", "modificado")
        self.clean_tree = ttk.Treeview(self.clean_tab, columns=cols, show="headings", selectmode="extended")
        self.clean_tree.heading("arquivo", text="Arquivo")
        self.clean_tree.heading("tamanho", text="Tamanho")
        self.clean_tree.heading("modificado", text="Modificado em")
        self.clean_tree.column("arquivo", width=620)
        self.clean_tree.column("tamanho", width=110, anchor="e")
        self.clean_tree.column("modificado", width=160)
        vsb = ttk.Scrollbar(self.clean_tab, orient="vertical", command=self.clean_tree.yview)
        self.clean_tree.configure(yscrollcommand=vsb.set)
        self.clean_tree.pack(side="left", fill="both", expand=True, padx=4, pady=4)
        vsb.pack(side="right", fill="y", pady=4)

    def _find_large(self):
        path = self.clean_path.get().strip()
        if not path or not os.path.exists(path):
            messagebox.showerror("Erro", "Caminho invalido.")
            return
        self._clean_cancel = threading.Event()
        self.clean_tree.delete(*self.clean_tree.get_children())
        self.clean_status.set("Buscando arquivos grandes...")
        self.clean_progress.start(10)
        threading.Thread(target=self._scan_large, args=(path,), daemon=True).start()

    def _scan_large(self, root):
        threshold = 100 * 1024 * 1024
        found = []
        for dp, dn, fns in os.walk(root, onerror=lambda e: None):
            if self._clean_cancel.is_set():
                break
            for f in fns:
                fp = os.path.join(dp, f)
                try:
                    st = os.stat(fp)
                except OSError:
                    continue
                if st.st_size >= threshold:
                    found.append((fp, st.st_size, datetime.fromtimestamp(st.st_mtime).strftime("%d/%m/%Y %H:%M")))
        found.sort(key=lambda x: x[1], reverse=True)
        if self._clean_cancel.is_set():
            self.after(0, lambda: (self.clean_status.set("Interrompido pelo usuario."), self.clean_progress.stop()))
            return
        def update_ui():
            self.clean_tree.delete(*self.clean_tree.get_children())
            for fp, sz, mt in found:
                self.clean_tree.insert("", "end", values=(fp, fmt_size(sz), mt))
            self.clean_status.set(f"{len(found)} arquivos grandes encontrados (>=100 MB).")
            self.clean_progress.stop()
        self.after(0, update_ui)

    def _trash_selected(self):
        sel = self.clean_tree.selection()
        if not sel:
            messagebox.showinfo("Info", "Selecione arquivos.")
            return
        files = [self.clean_tree.item(s, "values")[0] for s in sel]
        if not messagebox.askyesno("Confirmar", f"Enviar {len(files)} arquivo(s) para a Lixeira?"):
            return
        for f in files:
            try:
                send2trash(f)
            except Exception as e:
                messagebox.showerror("Erro", str(e))
                return
        for s in sel:
            self.clean_tree.delete(s)
        messagebox.showinfo("OK", "Arquivos enviados para a Lixeira.")

    def _show_about(self):
        messagebox.showinfo("Sobre", f"Gestor de Disco\nVersao: {VERSION}\nData de compilacao: {BUILD_DATE}\nAutor: {AUTHOR}")


if __name__ == "__main__":
    app = DiskManagerApp()
    app.mainloop()
