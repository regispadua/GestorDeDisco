# -*- coding: utf-8 -*-
"""Gestor de Disco v5.1 - Suite completa estilo Pro para Windows 11."""
import os
import threading
import subprocess
import hashlib
import csv
import json
from datetime import datetime, timedelta
import tkinter as tk
from tkinter import ttk, filedialog, messagebox, simpledialog
import psutil
import matplotlib
matplotlib.use("TkAgg")
from matplotlib.figure import Figure
from matplotlib.backends.backend_tkagg import FigureCanvasTkAgg
from send2trash import send2trash

from disk_core import (
    APP_NAME, VERSION, BUILD_DATE, AUTHOR, APP_DATA_DIR, SNAPSHOT_DIR, NO_WIN,
    is_admin, relaunch_as_admin, find_smartctl, fmt_size, scan_tree_parallel,
    get_windows_disk_map, list_partitions_detailed, smartctl_list_drives,
    smartctl_info_json, save_reading, load_history,
)
from disk_tools import (
    run_benchmark, run_surface_scan, create_disk_image, clone_physical_disk,
    clone_folder_mirror, get_bitlocker_status, get_bitlocker_protectors,
    decrypt_bitlocker_volume, suspend_or_resume_bitlocker, optimize_volume,
    validate_or_convert_mbr2gpt, convert_fat32_to_ntfs, get_partition_supported_size,
    resize_partition, format_volume_pro, set_volume_label,
    create_or_update_vhdx_backup, mount_vhdx, dismount_vhdx, schedule_backup_task,
    wipe_free_space, shred_file, list_vss_shadows,
)
from disk_filesystems import (
    FS_EXT2, FS_EXT3, FS_EXT4, FS_UNKNOWN, analyze_disks, probe_image,
    open_ext, extract_tree,
)
from disk_media import (
    list_removable_media, get_media_details, get_media_smart, set_write_protection,
    format_media, wipe_and_partition, eject_media, check_filesystem,
    write_iso_to_media, media_space_report, refresh_volumes,
)

SMART_GUIDE = """Guia Rapido de Atributos SMART / NVMe:
- 05 (Reallocated Sectors Count): Setores defeituosos ja substituidos. Ideal: 0.
- 09 (Power-On Hours): Total de horas ligado.
- BB (Reported Uncorrectable Errors): Erros nao corrigiveis por ECC. Ideal: 0.
- C5 (Current Pending Sector Count): Setores instaveis aguardando remapeamento. Alerta se > 0.
- C6 (Offline Uncorrectable): Setores irrecuperaveis. Alerta se > 0.
- C2 / BE (Temperature / Airflow): Temperatura em Celsius. Ideal: HDD < 45 C, NVMe < 65 C.
- NVMe Percentage Used: Desgaste da memoria flash (0% = novo, 100% = fim da vida util).
- NVMe Available Spare: Reserva de blocos sobressalentes (ideal: 100%).
- NVMe Media and Data Integrity Errors: Erros de integridade na midia. Ideal: 0.
"""


class DiskManagerApp(tk.Tk):
    def __init__(self):
        super().__init__()
        admin_tag = " [Administrador]" if is_admin() else " [Usuario Padrao]"
        self.title(f"{APP_NAME} v{VERSION}{admin_tag}")
        self.geometry("1280x840")
        self.minsize(1040, 680)

        self.dark_mode = False
        self.binary_units = True
        self.temp_alert_hdd = 50
        self.temp_alert_ssd = 68
        self.monitor_active = False

        self.style = ttk.Style(self)
        try:
            self.style.theme_use("clam")
        except Exception:
            pass

        self._build_menus()
        self._build_top_banner()

        self.nb = ttk.Notebook(self)
        self.nb.pack(fill="both", expand=True, padx=6, pady=(0, 6))
        self.space_tab = ttk.Frame(self.nb)
        self.health_tab = ttk.Frame(self.nb)
        self.part_tab = ttk.Frame(self.nb)
        self.dup_tab = ttk.Frame(self.nb)
        self.clean_tab = ttk.Frame(self.nb)
        self.bench_tab = ttk.Frame(self.nb)
        self.clone_tab = ttk.Frame(self.nb)
        self.bit_tab = ttk.Frame(self.nb)
        self.sec_tab = ttk.Frame(self.nb)
        self.fs_tab = ttk.Frame(self.nb)
        self.media_tab = ttk.Frame(self.nb)

        self.nb.add(self.space_tab, text="Espaco")
        self.nb.add(self.health_tab, text="Saude SMART")
        self.nb.add(self.part_tab, text="Particoes & Conversoes")
        self.nb.add(self.dup_tab, text="Duplicatas")
        self.nb.add(self.clean_tab, text="Limpeza")
        self.nb.add(self.bench_tab, text="Benchmark & Superficie")
        self.nb.add(self.clone_tab, text="Clonagem & Backup VHDX")
        self.nb.add(self.bit_tab, text="Criptografia (BitLocker)")
        self.nb.add(self.sec_tab, text="Seguranca & VSS")
        self.nb.add(self.fs_tab, text="FS Linux & macOS")
        self.nb.add(self.media_tab, text="Midias Removiveis")

        self._build_space()
        self._build_health()
        self._build_partitions()
        self._build_dup()
        self._build_clean()
        self._build_bench()
        self._build_clone()
        self._build_bitlocker()
        self._build_security()
        self._build_filesystems()
        self._build_media()
        self._apply_theme()

    def fmt(self, b):
        return fmt_size(b, binary=self.binary_units)

    def _ensure_admin(self, feature_name):
        if is_admin():
            return True
        if messagebox.askyesno(
            "Privilegios de Administrador",
            f"A funcao '{feature_name}' exige privilegios de Administrador no Windows 11.\n\nDeseja reiniciar como Administrador agora?",
        ):
            if relaunch_as_admin():
                self.destroy()
        return False

    def _build_top_banner(self):
        bar = ttk.Frame(self)
        bar.pack(fill="x", padx=8, pady=(4, 2))
        smart_ok = "Embutido/OK" if find_smartctl() else "Nao encontrado (WMI)"
        priv = "Administrador" if is_admin() else "Padrao (algumas funcoes exigem UAC)"
        self.banner_var = tk.StringVar(value=f"SMART: {smart_ok}  |  Modo: {priv}")
        ttk.Label(bar, textvariable=self.banner_var).pack(side="left")
        if not is_admin():
            ttk.Button(bar, text="Reiniciar como Administrador (UAC)", command=lambda: self._ensure_admin("Modo Administrador")).pack(side="right")

    # ===== MENUS =====
    def _build_menus(self):
        menubar = tk.Menu(self)

        m_file = tk.Menu(menubar, tearoff=0)
        m_file.add_command(label="Analisar pasta...", command=self._menu_analyze)
        m_file.add_separator()
        m_file.add_command(label="Exportar CSV", command=self._export_csv)
        m_file.add_command(label="Exportar HTML", command=self._export_html)
        m_file.add_command(label="Exportar JSON", command=self._export_json)
        m_file.add_separator()
        m_file.add_command(label="Sair", command=self.destroy)
        menubar.add_cascade(label="Arquivo", menu=m_file)

        m_disk = tk.Menu(menubar, tearoff=0)
        m_disk.add_command(label="Atualizar discos e particoes", command=self._refresh_all_disks)
        m_disk.add_separator()
        m_disk.add_command(label="Auto-teste Curto (SMART)", command=lambda: self._run_smart_selftest("short"))
        m_disk.add_command(label="Auto-teste Longo (SMART)", command=lambda: self._run_smart_selftest("long"))
        m_disk.add_command(label="Ver atributos brutos (JSON)", command=self._show_raw_json)
        m_disk.add_separator()
        m_disk.add_command(label="Otimizar / TRIM volume...", command=self._menu_optimize)
        m_disk.add_command(label="Ativar/Desativar Monitoramento (5 min)", command=self._toggle_monitor)
        m_disk.add_command(label="Configurar alertas de temperatura...", command=self._config_temp_alerts)
        menubar.add_cascade(label="Disco / SMART", menu=m_disk)

        m_tools = tk.Menu(menubar, tearoff=0)
        m_tools.add_command(label="Limpeza rapida (%TEMP%)", command=self._quick_clean_temp)
        m_tools.add_separator()
        m_tools.add_command(label="Salvar snapshot do scan atual", command=self._save_snapshot)
        m_tools.add_command(label="Comparar com snapshot (Antes x Depois)", command=self._compare_snapshot)
        m_tools.add_separator()
        m_tools.add_command(label="Abrir pasta de historico e dados", command=lambda: os.startfile(APP_DATA_DIR))
        menubar.add_cascade(label="Ferramentas", menu=m_tools)

        m_view = tk.Menu(menubar, tearoff=0)
        m_view.add_command(label="Alternar Tema Claro / Escuro", command=self._toggle_theme)
        m_view.add_command(label="Alternar Unidade (GiB / GB)", command=self._toggle_units)
        menubar.add_cascade(label="Visualizar", menu=m_view)

        m_help = tk.Menu(menubar, tearoff=0)
        m_help.add_command(label="Guia de atributos SMART", command=lambda: messagebox.showinfo("Guia SMART", SMART_GUIDE))
        m_help.add_command(label="Sobre", command=self._show_about)
        menubar.add_cascade(label="Ajuda", menu=m_help)

        self.config(menu=menubar)

    def _refresh_all_disks(self):
        self._load_health()
        self._load_partitions()

    def _toggle_monitor(self):
        self.monitor_active = not self.monitor_active
        if self.monitor_active:
            messagebox.showinfo("Monitoramento ativo", "O app verificara temperatura e saude SMART a cada 5 minutos.")
            self.after(300000, self._monitor_tick)
        else:
            messagebox.showinfo("Monitoramento", "Monitoramento periodico desativado.")

    def _monitor_tick(self):
        if not self.monitor_active:
            return
        self._load_health()
        self.after(300000, self._monitor_tick)

    def _apply_theme(self):
        if self.dark_mode:
            bg, fg, entry_bg, sel_bg = "#1e1e1e", "#e6e6e6", "#2b2b2b", "#3a6ea5"
            plot_bg, plot_fg = "#252526", "#e6e6e6"
        else:
            bg, fg, entry_bg, sel_bg = "#f4f4f4", "#111111", "#ffffff", "#4c72b0"
            plot_bg, plot_fg = "#ffffff", "#111111"

        self.configure(bg=bg)
        self.style.configure(".", background=bg, foreground=fg)
        self.style.configure("TFrame", background=bg)
        self.style.configure("TLabel", background=bg, foreground=fg)
        self.style.configure("TButton", background=entry_bg, foreground=fg)
        self.style.configure("Treeview", background=entry_bg, foreground=fg, fieldbackground=entry_bg)
        self.style.map("Treeview", background=[("selected", sel_bg)])
        self.health_detail.configure(bg=entry_bg, fg=fg, insertbackground=fg)
        self.bit_detail.configure(bg=entry_bg, fg=fg, insertbackground=fg)
        self.vss_text.configure(bg=entry_bg, fg=fg, insertbackground=fg)

        for fig, ax, canvas in (
            (self.fig, self.ax, self.canvas),
            (self.h_fig, self.h_ax, self.h_canvas),
            (self.surf_fig, self.surf_ax, self.surf_canvas),
        ):
            fig.patch.set_facecolor(plot_bg)
            ax.set_facecolor(plot_bg)
            ax.tick_params(colors=plot_fg)
            ax.xaxis.label.set_color(plot_fg)
            ax.yaxis.label.set_color(plot_fg)
            ax.title.set_color(plot_fg)
            for sp in ax.spines.values():
                sp.set_color(plot_fg)
            canvas.draw_idle()

    def _toggle_theme(self):
        self.dark_mode = not self.dark_mode
        self._apply_theme()
        self._draw_space_chart()

    def _toggle_units(self):
        self.binary_units = not self.binary_units
        if self._current_node:
            self._render_space_node(self._current_node)
        self._load_health()
        self._load_partitions()

    def _menu_analyze(self):
        self.nb.select(self.space_tab)
        self._browse()
        self._start_scan()

    def _menu_optimize(self):
        dl = simpledialog.askstring("Otimizar / TRIM", "Informe a letra do volume (ex.: C):", initialvalue="C")
        if not dl or not self._ensure_admin("Otimizar / TRIM"):
            return
        rc, out = optimize_volume(dl, analyze_only=False)
        messagebox.showinfo("Otimizar Volume", out or f"Codigo de saida: {rc}")

    # ===== 1. ESPACO =====
    def _build_space(self):
        top = ttk.Frame(self.space_tab)
        top.pack(fill="x", padx=4, pady=4)
        ttk.Label(top, text="Pasta/Disco:").pack(side="left")
        self.path_var = tk.StringVar(value="C:\\")
        ttk.Entry(top, textvariable=self.path_var, width=36).pack(side="left", padx=4)
        ttk.Button(top, text="Procurar...", command=self._browse).pack(side="left")
        self.scan_btn = ttk.Button(top, text="Analisar (Paralelo)", command=self._start_scan)
        self.scan_btn.pack(side="left", padx=4)
        self.up_btn = ttk.Button(top, text="Voltar (..)", command=self._drill_up, state="disabled")
        self.up_btn.pack(side="left", padx=2)
        ttk.Button(top, text="Parar", command=lambda: getattr(self, "_cancel", None) and self._cancel.set()).pack(side="left", padx=4)
        ttk.Button(top, text="CSV", command=self._export_csv).pack(side="left", padx=2)
        ttk.Button(top, text="HTML", command=self._export_html).pack(side="left", padx=2)

        self.progress = ttk.Progressbar(self.space_tab, mode="indeterminate")
        self.progress.pack(fill="x", padx=4, pady=2)
        self.status_var = tk.StringVar(value="Pronto. Dica: duplo clique em uma pasta para abrir.")
        ttk.Label(self.space_tab, textvariable=self.status_var).pack(anchor="w", padx=4)

        paned = tk.PanedWindow(self.space_tab, orient="horizontal")
        paned.pack(fill="both", expand=True, padx=4, pady=4)

        left = ttk.Frame(paned)
        cols = ("nome", "tamanho", "pct", "arquivos", "modificado", "caminho")
        self.tree = ttk.Treeview(left, columns=cols, show="headings")
        for c, w, t, anc in (
            ("nome", 180, "Pasta/Arquivo", "w"),
            ("tamanho", 100, "Tamanho", "e"),
            ("pct", 60, "%", "e"),
            ("arquivos", 75, "Arquivos", "e"),
            ("modificado", 120, "Modificado", "w"),
            ("caminho", 260, "Caminho", "w"),
        ):
            self.tree.heading(c, text=t)
            self.tree.column(c, width=w, anchor=anc)
        vsb = ttk.Scrollbar(left, orient="vertical", command=self.tree.yview)
        self.tree.configure(yscrollcommand=vsb.set)
        self.tree.pack(side="left", fill="both", expand=True)
        vsb.pack(side="right", fill="y")
        self.tree.bind("<Double-1>", self._on_space_double_click)
        self._bind_context_menu(self.tree, path_col=5, allow_drill=True)
        paned.add(left, width=680)

        right = ttk.Frame(paned)
        chart_bar = ttk.Frame(right)
        chart_bar.pack(fill="x", padx=4, pady=2)
        ttk.Label(chart_bar, text="Grafico:").pack(side="left")
        self.space_chart_mode = tk.StringVar(value="Top 15 Pastas")
        cb = ttk.Combobox(
            chart_bar, textvariable=self.space_chart_mode, state="readonly", width=26,
            values=["Top 15 Pastas", "Tipos de Arquivo (Rosca)", "Particoes do Sistema"]
        )
        cb.pack(side="left", padx=4)
        cb.bind("<<ComboboxSelected>>", lambda e: self._draw_space_chart())

        self.fig = Figure(figsize=(5.5, 6.5), dpi=90)
        self.ax = self.fig.add_subplot(111)
        self.canvas = FigureCanvasTkAgg(self.fig, master=right)
        self.canvas.get_tk_widget().pack(fill="both", expand=True)
        paned.add(right, width=520)

        self._scan_root_node = None
        self._current_node = None
        self._nav_stack = []
        self._scan_categories = {}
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
        self.up_btn.config(state="disabled")
        self.tree.delete(*self.tree.get_children())
        self.status_var.set("Analisando em paralelo...")
        self.progress.start(10)
        threading.Thread(target=self._scan, args=(path,), daemon=True).start()

    def _scan(self, root):
        cats = {}
        try:
            total, files, mt, children = scan_tree_parallel(root, self._cancel, cats)
            root_files_sz, root_files_cnt, root_files_mt = 0, 0, 0.0
            try:
                with os.scandir(root) as it:
                    for e in it:
                        if e.is_file(follow_symlinks=False):
                            try:
                                st = e.stat(follow_symlinks=False)
                                root_files_sz += st.st_size
                                root_files_cnt += 1
                                root_files_mt = max(root_files_mt, st.st_mtime)
                            except OSError:
                                pass
            except OSError:
                pass
            if root_files_cnt > 0:
                children["(arquivos na raiz)"] = {
                    "path": root, "size": root_files_sz, "files": root_files_cnt,
                    "mtime": root_files_mt, "children": {},
                }
            root_node = {"path": root, "size": total, "files": files, "mtime": mt, "children": children}
            self._scan_root_node = root_node
            self._scan_categories = cats
            self._nav_stack = []

            def update_ui():
                if self._cancel.is_set():
                    self.status_var.set("Interrompido pelo usuario.")
                else:
                    self._render_space_node(root_node)
                    self.status_var.set(f"Concluido: {len(children)} itens | {files:,} arquivos | Total: {self.fmt(total)}")
            self.after(0, update_ui)
        except Exception as e:
            self.after(0, lambda err=e: self.status_var.set(f"Erro: {err}"))
        finally:
            self.after(0, lambda: (self.progress.stop(), self.scan_btn.config(state="normal")))

    def _render_space_node(self, node):
        self._current_node = node
        self.path_var.set(node["path"])
        self.up_btn.config(state="normal" if self._nav_stack else "disabled")
        self.tree.delete(*self.tree.get_children())
        parent_total = node["size"] or 1
        items = sorted(node["children"].items(), key=lambda x: x[1]["size"], reverse=True)
        self._scan_results = [(n, (d["size"], d["path"])) for n, d in items]
        for name, d in items:
            pct = (d["size"] / parent_total) * 100.0 if node["size"] > 0 else 0.0
            mt_str = datetime.fromtimestamp(d["mtime"]).strftime("%d/%m/%Y %H:%M") if d["mtime"] else "-"
            self.tree.insert("", "end", values=(name, self.fmt(d["size"]), f"{pct:.1f}%", f"{d['files']:,}", mt_str, d["path"]))
        self._draw_space_chart()

    def _on_space_double_click(self, event):
        sel = self.tree.selection()
        if not sel or not self._current_node:
            return
        name = self.tree.item(sel[0], "values")[0]
        child = self._current_node["children"].get(name)
        if child and child["children"]:
            self._nav_stack.append(self._current_node)
            self._render_space_node(child)

    def _drill_up(self):
        if self._nav_stack:
            self._render_space_node(self._nav_stack.pop())

    def _draw_space_chart(self):
        self.fig.clear()
        self.ax = self.fig.add_subplot(111)
        plot_bg = "#252526" if self.dark_mode else "#ffffff"
        plot_fg = "#e6e6e6" if self.dark_mode else "#111111"
        self.fig.patch.set_facecolor(plot_bg)
        self.ax.set_facecolor(plot_bg)

        mode = self.space_chart_mode.get()
        if mode == "Top 15 Pastas":
            filtered = [(n, s) for n, (s, _) in self._scan_results if s > 0]
            if filtered:
                top = filtered[:15]
                if len(filtered) > 15:
                    top.append(("Outros", sum(s for _, s in filtered[15:])))
                names = [n[:24] for n, _ in top][::-1]
                sizes = [s for _, s in top][::-1]
                self.ax.barh(names, sizes, color="#4C72B0")
                self.ax.xaxis.set_major_formatter(lambda x, pos: self.fmt(x))
                for label in self.ax.get_xticklabels():
                    label.set_rotation(30)
                    label.set_horizontalalignment("right")
                self.ax.set_title("Espaco por pasta (top 15)", color=plot_fg)
        elif mode == "Tipos de Arquivo (Rosca)":
            cats = [(k, v) for k, v in self._scan_categories.items() if v > 0]
            cats.sort(key=lambda x: x[1], reverse=True)
            if cats:
                labels = [f"{k} ({self.fmt(v)})" for k, v in cats]
                vals = [v for _, v in cats]
                wedges, _ = self.ax.pie(vals, startangle=140, wedgeprops=dict(width=0.42))
                self.ax.legend(wedges, labels, loc="lower center", bbox_to_anchor=(0.5, -0.22), fontsize=8)
                self.ax.set_title("Distribuicao por tipo de arquivo", color=plot_fg)
        elif mode == "Particoes do Sistema":
            parts, used_l, free_l = [], [], []
            for p in psutil.disk_partitions():
                try:
                    u = psutil.disk_usage(p.mountpoint)
                    parts.append(p.mountpoint)
                    used_l.append(u.used)
                    free_l.append(u.free)
                except Exception:
                    pass
            if parts:
                self.ax.barh(parts, used_l, color="#d9534f", label="Usado")
                self.ax.barh(parts, free_l, left=used_l, color="#5cb85c", label="Livre")
                self.ax.xaxis.set_major_formatter(lambda x, pos: self.fmt(x))
                self.ax.legend()
                self.ax.set_title("Ocupacao das particoes", color=plot_fg)

        self.ax.tick_params(colors=plot_fg)
        for sp in self.ax.spines.values():
            sp.set_color(plot_fg)
        self.fig.tight_layout()
        self.canvas.draw_idle()

    def _export_csv(self):
        if not self._scan_results:
            messagebox.showinfo("Info", "Nada para exportar.")
            return
        f = filedialog.asksaveasfilename(defaultextension=".csv", filetypes=[("CSV", "*.csv")])
        if f:
            with open(f, "w", newline="", encoding="utf-8") as fh:
                w = csv.writer(fh)
                w.writerow(["Nome", "Tamanho (bytes)", "Formatado", "Caminho"])
                for name, (size, p) in self._scan_results:
                    w.writerow([name, size, self.fmt(size), p])
            messagebox.showinfo("OK", f"Exportado: {f}")

    def _export_html(self):
        if not self._scan_results:
            messagebox.showinfo("Info", "Nada para exportar.")
            return
        f = filedialog.asksaveasfilename(defaultextension=".html", filetypes=[("HTML", "*.html")])
        if f:
            rows = "".join(f"<tr><td>{n}</td><td>{self.fmt(s)}</td><td>{p}</td></tr>" for n, (s, p) in self._scan_results)
            html = (
                f"<!doctype html><html><head><meta charset='utf-8'><title>Relatorio - {APP_NAME}</title>"
                "<style>body{font-family:Segoe UI,Arial}table{border-collapse:collapse;width:100%}"
                "td,th{border:1px solid #ccc;padding:6px}th{background:#eee}</style></head>"
                f"<body><h2>Relatorio de espaco em disco ({APP_NAME} v{VERSION})</h2>"
                f"<p>Gerado em {datetime.now().strftime('%d/%m/%Y %H:%M')}</p>"
                f"<table><tr><th>Pasta</th><th>Tamanho</th><th>Caminho</th></tr>{rows}</table></body></html>"
            )
            with open(f, "w", encoding="utf-8") as fh:
                fh.write(html)
            messagebox.showinfo("OK", f"Exportado: {f}")

    def _export_json(self):
        if not self._scan_results:
            messagebox.showinfo("Info", "Nada para exportar.")
            return
        f = filedialog.asksaveasfilename(defaultextension=".json", filetypes=[("JSON", "*.json")])
        if f:
            payload = {
                "generated_at": datetime.now().isoformat(),
                "root": self.path_var.get(),
                "items": [{"name": n, "bytes": s, "path": p} for n, (s, p) in self._scan_results],
            }
            with open(f, "w", encoding="utf-8") as fh:
                json.dump(payload, fh, indent=2, ensure_ascii=False)
            messagebox.showinfo("OK", f"Exportado: {f}")

    def _save_snapshot(self):
        if not self._scan_results:
            messagebox.showinfo("Info", "Execute uma analise antes de salvar snapshot.")
            return
        ts = datetime.now().strftime("%Y%m%d_%H%M%S")
        path = os.path.join(SNAPSHOT_DIR, f"snap_{ts}.json")
        payload = {"ts": datetime.now().strftime("%d/%m/%Y %H:%M"), "root": self.path_var.get(), "items": {n: s for n, (s, _) in self._scan_results}}
        with open(path, "w", encoding="utf-8") as fh:
            json.dump(payload, fh, ensure_ascii=False)
        messagebox.showinfo("Snapshot salvo", f"Snapshot salvo em:\n{path}")

    def _compare_snapshot(self):
        if not self._scan_results:
            messagebox.showinfo("Info", "Execute uma analise atual antes de comparar.")
            return
        f = filedialog.askopenfilename(initialdir=SNAPSHOT_DIR, title="Escolha o snapshot anterior", filetypes=[("JSON", "*.json")])
        if not f:
            return
        with open(f, "r", encoding="utf-8") as fh:
            old = json.load(fh)
        old_items = old.get("items", {})
        cur_items = {n: s for n, (s, _) in self._scan_results}
        all_keys = sorted(set(old_items) | set(cur_items), key=lambda k: abs(cur_items.get(k, 0) - old_items.get(k, 0)), reverse=True)
        win = tk.Toplevel(self)
        win.title(f"Comparacao Antes x Depois ({old.get('ts', '')})")
        win.geometry("760x460")
        txt = tk.Text(win, wrap="none")
        txt.pack(fill="both", expand=True)
        txt.insert("end", f"{'Pasta/Item':32s} {'Antes':>14s} {'Atual':>14s} {'Diferenca':>16s}\n" + "-" * 80 + "\n")
        total_diff = 0
        for k in all_keys[:60]:
            b1, b2 = old_items.get(k, 0), cur_items.get(k, 0)
            diff = b2 - b1
            total_diff += diff
            sign = "+" if diff > 0 else ""
            txt.insert("end", f"{k[:32]:32s} {self.fmt(b1):>14s} {self.fmt(b2):>14s} {sign}{self.fmt(diff):>15s}\n")
        txt.insert("end", "-" * 80 + f"\nSaldo total: {'+' if total_diff > 0 else ''}{self.fmt(total_diff)}\n")

    # ===== 2. SAUDE =====
    def _build_health(self):
        top = ttk.Frame(self.health_tab)
        top.pack(fill="x", padx=4, pady=4)
        self.h_refresh_btn = ttk.Button(top, text="Atualizar", command=self._load_health)
        self.h_refresh_btn.pack(side="left")
        ttk.Button(top, text="Historico (grafico)", command=self._show_history).pack(side="left", padx=4)
        ttk.Button(top, text="Auto-teste Curto", command=lambda: self._run_smart_selftest("short")).pack(side="left", padx=4)

        self.health_status_var = tk.StringVar(value="Pronto.")
        ttk.Label(self.health_tab, textvariable=self.health_status_var).pack(anchor="w", padx=4)

        cols = ("disco", "particoes", "modelo", "tipo", "tamanho", "status", "score", "temp", "horas", "serial")
        self.htree = ttk.Treeview(self.health_tab, columns=cols, show="headings", height=7)
        for c, w, t in (
            ("disco", 75, "Disco"), ("particoes", 85, "Particoes"), ("modelo", 210, "Modelo"),
            ("tipo", 80, "Tipo"), ("tamanho", 95, "Tamanho"), ("status", 85, "Saude"),
            ("score", 65, "Score"), ("temp", 65, "Temp"), ("horas", 80, "Horas"), ("serial", 150, "Serial"),
        ):
            self.htree.heading(c, text=t)
            self.htree.column(c, width=w)
        self.htree.pack(fill="x", padx=4, pady=4)
        self.htree.bind("<<TreeviewSelect>>", self._on_health_select)

        bottom = tk.PanedWindow(self.health_tab, orient="horizontal")
        bottom.pack(fill="both", expand=True, padx=4, pady=4)
        self.health_detail = tk.Text(bottom, height=12, wrap="word")
        bottom.add(self.health_detail, width=700)

        chart_frm = ttk.Frame(bottom)
        self.h_fig = Figure(figsize=(4.5, 3.2), dpi=90)
        self.h_ax = self.h_fig.add_subplot(111)
        self.h_canvas = FigureCanvasTkAgg(self.h_fig, master=chart_frm)
        self.h_canvas.get_tk_widget().pack(fill="both", expand=True)
        bottom.add(chart_frm, width=480)

        self._health_data = []
        self._win_disks = []
        self._load_health()

    def _load_health(self):
        self.h_refresh_btn.config(state="disabled")
        self.health_status_var.set("Consultando SMART, particoes e volumes Windows 11...")
        threading.Thread(target=self._load_health_worker, daemon=True).start()

    def _load_health_worker(self):
        win_disks = get_windows_disk_map()
        drives = smartctl_list_drives()
        results = []

        if drives:
            for dev in drives:
                info = smartctl_info_json(dev)
                matched = None
                sn = info["serial"].upper()
                for wd in win_disks:
                    if sn and wd["serial"] and (sn in wd["serial"].upper() or wd["serial"].upper() in sn):
                        matched = wd
                        break
                if not matched:
                    for wd in win_disks:
                        if info["model"] and wd["model"] and info["model"].lower() in wd["model"].lower():
                            matched = wd
                            break
                if not matched and dev.startswith("/dev/sd") and len(dev) >= 8:
                    idx = ord(dev[7]) - ord("a")
                    for wd in win_disks:
                        if wd["number"] == idx:
                            matched = wd
                            break
                if matched:
                    info["letters"] = matched["letters"]
                    info["disk_number"] = matched["number"]
                    info["style"] = matched["style"]
                    info["is_boot"] = matched["is_boot"]
                    if not info["capacity_bytes"] and matched["size"]:
                        info["capacity_bytes"] = matched["size"]
                        info["capacity"] = self.fmt(matched["size"])
                save_reading(info)
                results.append(info)
        else:
            for wd in win_disks:
                info = {
                    "device": f"Disk {wd['number']}", "model": wd["model"], "serial": wd["serial"],
                    "capacity_bytes": wd["size"], "capacity": self.fmt(wd["size"]),
                    "health": wd["health"] or "Healthy", "temp": None, "hours": None, "attributes": [],
                    "type": wd["bus"], "nvme": {}, "raw_json": wd, "letters": wd["letters"],
                    "score": 100, "disk_number": wd["number"], "style": wd["style"], "is_boot": wd["is_boot"],
                }
                save_reading(info)
                results.append(info)

        def update_ui():
            self._win_disks = win_disks
            for r in self.htree.get_children():
                self.htree.delete(r)
            self._health_data = results
            alerts = []
            for info in results:
                parts_str = ", ".join(info["letters"]) if info["letters"] else "-"
                t_str = f"{info['temp']} C" if info["temp"] is not None else "n/d"
                h_str = f"{info['hours']:,}" if info["hours"] is not None else "n/d"
                self.htree.insert("", "end", values=(
                    info["device"], parts_str, info["model"], info["type"],
                    info["capacity"], info["health"], f"{info['score']}%", t_str, h_str, info["serial"],
                ))
                lim = self.temp_alert_ssd if "SSD" in info["type"].upper() else self.temp_alert_hdd
                if info["temp"] is not None and info["temp"] >= lim:
                    alerts.append(f"{info['model']} ({info['temp']} C >= {lim} C)")

            msg = f"{len(results)} disco(s) analisado(s) via {'smartctl JSON' if drives else 'Windows WMI'}."
            if alerts:
                msg += " ALERTA DE TEMPERATURA: " + "; ".join(alerts)
            self.health_status_var.set(msg)
            self.h_refresh_btn.config(state="normal")
            children = self.htree.get_children()
            if children:
                self.htree.selection_set(children[0])
                self._on_health_select(None)
            self._refresh_disk_combos()

        self.after(0, update_ui)

    def _on_health_select(self, event):
        sel = self.htree.selection()
        if not sel:
            return
        idx = self.htree.index(sel[0])
        if idx >= len(self._health_data):
            return
        info = self._health_data[idx]
        self.health_detail.delete("1.0", "end")
        lines = [
            f"Dispositivo: {info['device']}  |  Disk #: {info.get('disk_number')}  |  Tabela: {info.get('style') or 'n/d'}  |  Boot: {'Sim' if info.get('is_boot') else 'Nao'}",
            f"Modelo: {info['model']}  |  Serial: {info['serial']}  |  Tipo: {info['type'] or 'n/d'}",
            f"Capacidade: {info['capacity']}  |  Saude: {info['health']}  |  Score preditivo: {info['score']}%",
            f"Temperatura: {info['temp']} C" if info["temp"] is not None else "Temperatura: n/d",
            f"Horas de uso: {info['hours']:,}" if info["hours"] is not None else "Horas de uso: n/d",
            "",
        ]
        if info["letters"]:
            for letter in info["letters"]:
                try:
                    u = psutil.disk_usage(letter)
                    lines.append(f"Particao {letter}: Total {self.fmt(u.total)} | Usado {self.fmt(u.used)} | Livre {self.fmt(u.free)} ({u.percent}%)")
                except Exception as e:
                    lines.append(f"Particao {letter}: erro ({e})")
        else:
            lines.append("Particoes mapeadas: nenhuma letra montada encontrada.")

        nv = info.get("nvme") or {}
        if nv:
            lines.append("")
            lines.append("Metricas NVMe:")
            lines.append(f"  Desgaste (Percentage Used): {nv.get('percentage_used', 'n/d')}% (Vida restante: {100 - nv.get('percentage_used', 0)}%)")
            lines.append(f"  Reserva disponivel: {nv.get('available_spare', 'n/d')}% (Minimo: {nv.get('available_spare_threshold', 'n/d')}%)")
            duw = nv.get("data_units_written")
            if isinstance(duw, int):
                lines.append(f"  Total gravado (TBW): {self.fmt(duw * 512000)}")
            lines.append(f"  Erros de midia: {nv.get('media_errors', 0)} | Desligamentos inseguros: {nv.get('unsafe_shutdowns', 0)}")

        if info["attributes"]:
            lines.append("")
            lines.append("Atributos SMART (ATA):")
            for aid, name, raw in info["attributes"]:
                lines.append(f"  {aid:3d}  {name:32s}  {raw}")

        self.health_detail.insert("1.0", "\n".join(lines))
        self._draw_health_gauge(info)

    def _draw_health_gauge(self, info):
        self.h_fig.clear()
        self.h_ax = self.h_fig.add_subplot(111)
        plot_bg = "#252526" if self.dark_mode else "#ffffff"
        plot_fg = "#e6e6e6" if self.dark_mode else "#111111"
        self.h_fig.patch.set_facecolor(plot_bg)
        self.h_ax.set_facecolor(plot_bg)

        labels, vals, colors = ["Score Saude"], [info["score"]], ["#5cb85c" if info["score"] >= 80 else ("#f0ad4e" if info["score"] >= 50 else "#d9534f")]
        nv = info.get("nvme") or {}
        if isinstance(nv.get("percentage_used"), (int, float)):
            labels.append("Vida Util SSD")
            vals.append(max(0, 100 - int(nv["percentage_used"])))
            colors.append("#4C72B0")
        if info["letters"]:
            try:
                u = psutil.disk_usage(info["letters"][0])
                labels.append(f"Espaco Livre ({info['letters'][0]})")
                vals.append(max(0, 100 - u.percent))
                colors.append("#17a2b8" if u.percent < 85 else "#d9534f")
            except Exception:
                pass

        self.h_ax.barh(labels[::-1], vals[::-1], color=colors[::-1])
        self.h_ax.set_xlim(0, 100)
        self.h_ax.set_xlabel("%", color=plot_fg)
        self.h_ax.set_title(info["model"][:28] or info["device"], color=plot_fg)
        for i, v in enumerate(vals[::-1]):
            self.h_ax.text(min(v + 2, 88), i, f"{v:.0f}%", va="center", color=plot_fg, fontsize=9)
        self.h_ax.tick_params(colors=plot_fg)
        for sp in self.h_ax.spines.values():
            sp.set_color(plot_fg)
        self.h_fig.tight_layout()
        self.h_canvas.draw_idle()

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
        win.title(f"Historico de Saude - {dev}")
        win.geometry("760x540")
        fig = Figure(figsize=(7, 3.2), dpi=90)
        ax1 = fig.add_subplot(111)
        x = list(range(len(rows)))
        temps = [r[3] if r[3] is not None else 0 for r in rows]
        scores = [r[2] if r[2] is not None else 100 for r in rows]
        ax1.plot(x, temps, marker="o", color="#d9534f")
        ax1.set_ylabel("Temp (C)", color="#d9534f")
        ax2 = ax1.twinx()
        ax2.plot(x, scores, marker="s", color="#4C72B0", linestyle="--")
        ax2.set_ylabel("Score (%)", color="#4C72B0")
        ax2.set_ylim(0, 105)
        ax1.set_title(f"Tendencia: {dev}")
        fig.tight_layout()
        canvas = FigureCanvasTkAgg(fig, master=win)
        canvas.get_tk_widget().pack(fill="both", expand=True)
        canvas.draw()

        txt = tk.Text(win, height=10, wrap="none")
        txt.pack(fill="x")
        txt.insert("end", f"{'Data/Hora':20s} {'Saude':10s} {'Score':7s} {'Temp':6s} {'Horas':8s} {'Desgaste':8s}\n" + "-" * 68 + "\n")
        for ts, health, score, temp, hours, wear in reversed(rows):
            txt.insert("end", f"{str(ts)[:19]:20s} {str(health):10s} {str(score):7s} {str(temp):6s} {str(hours):8s} {str(wear):8s}\n")

    def _run_smart_selftest(self, mode):
        sel = self.htree.selection()
        if not sel:
            messagebox.showinfo("Info", "Selecione um disco na aba Saude SMART.")
            return
        dev = self._health_data[self.htree.index(sel[0])]["device"]
        smartctl = find_smartctl()
        if not smartctl or not dev.startswith("/dev/"):
            messagebox.showerror("Erro", "smartctl nao disponivel para este dispositivo.")
            return
        if not messagebox.askyesno("Confirmar", f"Iniciar auto-teste '{mode}' em {dev}?"):
            return
        out = subprocess.run([smartctl, "-t", mode, dev], capture_output=True, text=True, timeout=20, creationflags=NO_WIN)
        messagebox.showinfo("Auto-teste SMART", out.stdout or out.stderr or "Comando enviado.")

    def _show_raw_json(self):
        sel = self.htree.selection()
        if not sel:
            messagebox.showinfo("Info", "Selecione um disco na aba Saude SMART.")
            return
        info = self._health_data[self.htree.index(sel[0])]
        win = tk.Toplevel(self)
        win.title(f"SMART JSON - {info['device']}")
        win.geometry("760x520")
        txt = tk.Text(win, wrap="none")
        txt.pack(fill="both", expand=True)
        txt.insert("1.0", json.dumps(info.get("raw_json") or {}, indent=2, ensure_ascii=False))

    def _config_temp_alerts(self):
        hdd = simpledialog.askinteger("Alerta HDD", "Temperatura maxima HDD (C):", initialvalue=self.temp_alert_hdd, minvalue=30, maxvalue=90)
        if hdd is not None:
            self.temp_alert_hdd = hdd
        ssd = simpledialog.askinteger("Alerta SSD/NVMe", "Temperatura maxima SSD/NVMe (C):", initialvalue=self.temp_alert_ssd, minvalue=30, maxvalue=100)
        if ssd is not None:
            self.temp_alert_ssd = ssd

    # ===== 3. PARTICOES & CONVERSOES =====
    def _build_partitions(self):
        top = ttk.Frame(self.part_tab)
        top.pack(fill="x", padx=4, pady=4)
        ttk.Button(top, text="Atualizar Particoes", command=self._load_partitions).pack(side="left")
        ttk.Button(top, text="Validar MBR -> GPT", command=lambda: self._mbr2gpt(False)).pack(side="left", padx=4)
        ttk.Button(top, text="Converter MBR -> GPT", command=lambda: self._mbr2gpt(True)).pack(side="left", padx=2)
        ttk.Button(top, text="FAT32 -> NTFS", command=self._fat32_to_ntfs).pack(side="left", padx=4)
        ttk.Button(top, text="Redimensionar", command=self._resize_part_ui).pack(side="left", padx=4)
        ttk.Button(top, text="Formatar Volume...", command=self._format_part_ui).pack(side="left", padx=4)
        ttk.Button(top, text="Renomear Rotulo", command=self._rename_part_ui).pack(side="left", padx=2)

        self.part_status = tk.StringVar(value="Pronto.")
        ttk.Label(self.part_tab, textvariable=self.part_status).pack(anchor="w", padx=4)

        cols = ("disk", "part", "letra", "rotulo", "fs", "estilo", "tamanho", "livre", "alinh4k", "tipo")
        self.ptree = ttk.Treeview(self.part_tab, columns=cols, show="headings")
        for c, w, t in (
            ("disk", 60, "Disco"), ("part", 55, "Part."), ("letra", 55, "Letra"),
            ("rotulo", 130, "Rotulo"), ("fs", 70, "Sistema"), ("estilo", 65, "Tabela"),
            ("tamanho", 100, "Tamanho"), ("livre", 100, "Livre"), ("alinh4k", 95, "Alinh. 4K"),
            ("tipo", 160, "Tipo"),
        ):
            self.ptree.heading(c, text=t)
            self.ptree.column(c, width=w)
        self.ptree.pack(fill="both", expand=True, padx=4, pady=4)
        self._parts_data = []
        self._load_partitions()

    def _load_partitions(self):
        def worker():
            try:
                parts = list_partitions_detailed()
                def ui():
                    self._parts_data = parts
                    self.ptree.delete(*self.ptree.get_children())
                    for p in parts:
                        self.ptree.insert("", "end", values=(
                            p.get("DiskNumber"), p.get("PartitionNumber"),
                            p.get("DriveLetter") or "-", p.get("Label") or "-",
                            p.get("FileSystem") or "-", p.get("Style") or "-",
                            self.fmt(p.get("Size")), self.fmt(p.get("Free")),
                            "OK (4K)" if p.get("Aligned4K") else "Desalinhado",
                            p.get("Type") or "-",
                        ))
                    self.part_status.set(f"{len(parts)} particao(oes) carregada(s).")
                self.after(0, ui)
            except Exception as e:
                self.after(0, lambda err=e: self.part_status.set(f"Erro: {err}"))
        threading.Thread(target=worker, daemon=True).start()

    def _selected_part(self):
        sel = self.ptree.selection()
        if not sel:
            messagebox.showinfo("Info", "Selecione uma particao na tabela.")
            return None
        return self._parts_data[self.ptree.index(sel[0])]

    def _mbr2gpt(self, convert):
        p = self._selected_part()
        if not p or not self._ensure_admin("Conversao MBR -> GPT"):
            return
        dn = p["DiskNumber"]
        if convert and not messagebox.askyesno("Confirmar MBR -> GPT", f"Converter Disk {dn} de MBR para GPT sem perda de dados?\n(Recomendado validar primeiro e garantir boot UEFI na BIOS.)"):
            return
        rc, out = validate_or_convert_mbr2gpt(dn, convert=convert)
        messagebox.showinfo("MBR2GPT", out or f"Codigo: {rc}")
        self._load_partitions()

    def _fat32_to_ntfs(self):
        p = self._selected_part()
        if not p or not self._ensure_admin("Converter FAT32 -> NTFS"):
            return
        dl = p.get("DriveLetter")
        if not dl:
            messagebox.showerror("Erro", "Selecione uma particao com letra de unidade.")
            return
        if not messagebox.askyesno("Confirmar", f"Converter volume {dl}: para NTFS sem formatar?"):
            return
        rc, out = convert_fat32_to_ntfs(dl)
        messagebox.showinfo("FAT32 -> NTFS", out or f"Codigo: {rc}")
        self._load_partitions()

    def _resize_part_ui(self):
        p = self._selected_part()
        if not p or not self._ensure_admin("Redimensionar Particao"):
            return
        try:
            lim = get_partition_supported_size(p["DiskNumber"], p["PartitionNumber"])
            min_gb = lim["SizeMin"] / (1024 ** 3)
            max_gb = lim["SizeMax"] / (1024 ** 3)
            cur_gb = p["Size"] / (1024 ** 3)
        except Exception as e:
            messagebox.showerror("Erro", f"Nao foi possivel consultar limites: {e}")
            return
        new_gb = simpledialog.askfloat(
            "Redimensionar Particao",
            f"Novo tamanho em GiB (atual: {cur_gb:.2f} GiB)\nMinimo: {min_gb:.2f} GiB | Maximo: {max_gb:.2f} GiB",
            initialvalue=round(cur_gb, 2), minvalue=min_gb, maxvalue=max_gb,
        )
        if new_gb is None:
            return
        rc, out = resize_partition(p["DiskNumber"], p["PartitionNumber"], int(new_gb * (1024 ** 3)))
        messagebox.showinfo("Redimensionar", out or ("Concluido!" if rc == 0 else f"Erro {rc}"))
        self._load_partitions()

    def _format_part_ui(self):
        p = self._selected_part()
        if not p or not self._ensure_admin("Formatar Volume"):
            return
        dl = p.get("DriveLetter")
        if not dl:
            messagebox.showerror("Erro", "Selecione uma particao com letra de unidade.")
            return
        if dl.upper() == "C" or p.get("IsBoot"):
            messagebox.showerror("Bloqueado por Seguranca", "Nao e permitido formatar o volume do Windows (C:).")
            return
        fs = simpledialog.askstring("Formatar", f"Sistema de arquivos para {dl}: (NTFS, exFAT ou FAT32):", initialvalue="NTFS")
        if not fs or fs.upper() not in ("NTFS", "EXFAT", "FAT32"):
            return
        lbl = simpledialog.askstring("Formatar", "Novo rotulo do volume:", initialvalue=p.get("Label") or "Dados") or ""
        if not messagebox.askyesno("ATENCAO - FORMATACAO", f"TODOS os dados de {dl}: serao APAGADOS.\nFormatar {dl}: como {fs.upper()}?"):
            return
        rc, out = format_volume_pro(dl, fs=fs.upper(), label=lbl)
        messagebox.showinfo("Formatar Volume", out or ("Formatado com sucesso!" if rc == 0 else f"Erro {rc}"))
        self._load_partitions()

    def _rename_part_ui(self):
        p = self._selected_part()
        if not p or not self._ensure_admin("Renomear Volume"):
            return
        dl = p.get("DriveLetter")
        if not dl:
            return
        lbl = simpledialog.askstring("Renomear", f"Novo rotulo para {dl}:", initialvalue=p.get("Label") or "")
        if lbl is None:
            return
        rc, out = set_volume_label(dl, lbl)
        if rc != 0:
            messagebox.showerror("Erro", out)
        self._load_partitions()

    # ===== 4. DUPLICATAS =====
    def _build_dup(self):
        top = ttk.Frame(self.dup_tab)
        top.pack(fill="x", padx=4, pady=4)
        ttk.Label(top, text="Pasta:").pack(side="left")
        self.dup_path = tk.StringVar(value="C:\\")
        ttk.Entry(top, textvariable=self.dup_path, width=36).pack(side="left", padx=4)
        ttk.Button(top, text="Procurar...", command=lambda: self._browse_to(self.dup_path)).pack(side="left")
        ttk.Button(top, text="Buscar duplicatas", command=self._start_dup).pack(side="left", padx=4)
        ttk.Button(top, text="Parar", command=lambda: getattr(self, "_dup_cancel", None) and self._dup_cancel.set()).pack(side="left", padx=4)
        ttk.Button(top, text="Selecionar todos", command=lambda: self.dup_tree.selection_set(self.dup_tree.get_children())).pack(side="left", padx=4)
        ttk.Button(top, text="Enviar selecionados p/ Lixeira", command=self._trash_dup).pack(side="left", padx=4)

        self.dup_status = tk.StringVar(value="Pronto.")
        ttk.Label(self.dup_tab, textvariable=self.dup_status).pack(anchor="w", padx=4)
        self.dup_progress = ttk.Progressbar(self.dup_tab, mode="determinate", maximum=100)
        self.dup_progress.pack(fill="x", padx=4, pady=2)
        self.dup_dir_var = tk.StringVar(value="")
        ttk.Label(self.dup_tab, textvariable=self.dup_dir_var, foreground="gray").pack(anchor="w", padx=4)

        cols = ("arquivo1", "arquivo2", "tamanho")
        self.dup_tree = ttk.Treeview(self.dup_tab, columns=cols, show="headings", selectmode="extended")
        self.dup_tree.heading("arquivo1", text="Original (mais novo - mantido)")
        self.dup_tree.heading("arquivo2", text="Duplicado (para remover)")
        self.dup_tree.heading("tamanho", text="Tamanho")
        self.dup_tree.column("arquivo1", width=440)
        self.dup_tree.column("arquivo2", width=440)
        self.dup_tree.column("tamanho", width=110, anchor="e")
        vsb = ttk.Scrollbar(self.dup_tab, orient="vertical", command=self.dup_tree.yview)
        self.dup_tree.configure(yscrollcommand=vsb.set)
        self.dup_tree.pack(side="left", fill="both", expand=True, padx=4, pady=4)
        vsb.pack(side="right", fill="y", pady=4)
        self._bind_context_menu(self.dup_tree, path_col=1)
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
        self.dup_status.set("Indexando arquivos...")
        self.dup_progress["value"] = 0
        threading.Thread(target=self._find_dup, args=(path,), daemon=True).start()

    @staticmethod
    def _quick_sig(fp, sz):
        h = hashlib.md5()
        with open(fp, "rb") as fh:
            h.update(fh.read(4096))
            if sz > 8192:
                fh.seek(-4096, os.SEEK_END)
                h.update(fh.read(4096))
        return h.hexdigest()

    @staticmethod
    def _full_hash(fp):
        h = hashlib.md5()
        with open(fp, "rb") as fh:
            for chunk in iter(lambda: fh.read(65536), b""):
                h.update(chunk)
        return h.hexdigest()

    def _find_dup(self, root):
        by_size = {}
        dir_count = 0
        for dp, _, fns in os.walk(root, onerror=lambda e: None):
            if self._dup_cancel.is_set():
                break
            for f in fns:
                fp = os.path.join(dp, f)
                try:
                    sz = os.path.getsize(fp)
                    if sz > 0:
                        by_size.setdefault(sz, []).append(fp)
                except OSError:
                    continue
            dir_count += 1
            if dir_count % 25 == 0:
                self.after(0, lambda d=dp, c=dir_count: (
                    self.dup_dir_var.set(f"Lendo ({c} pastas): {d}"),
                    self.dup_progress.__setitem__("value", min(40, c % 40)),
                ))
        if self._dup_cancel.is_set():
            self.after(0, lambda: (self.dup_status.set("Interrompido."), self.dup_progress.__setitem__("value", 0)))
            return
        candidates = {sz: files for sz, files in by_size.items() if len(files) > 1}
        groups = []
        total_cand = len(candidates) or 1
        for i, (sz, files) in enumerate(candidates.items(), 1):
            if self._dup_cancel.is_set():
                break
            by_sig = {}
            for fp in files:
                try:
                    by_sig.setdefault(self._quick_sig(fp, sz), []).append(fp)
                except OSError:
                    pass
            for sig_files in by_sig.values():
                if len(sig_files) < 2:
                    continue
                by_hash = {}
                for fp in sig_files:
                    try:
                        by_hash.setdefault(self._full_hash(fp), []).append(fp)
                    except OSError:
                        pass
                for fs in by_hash.values():
                    if len(fs) > 1:
                        fs.sort(key=lambda p: os.path.getmtime(p) if os.path.exists(p) else 0, reverse=True)
                        groups.append((fs, sz))
            self.after(0, lambda p=40 + int(i / total_cand * 60): self.dup_progress.__setitem__("value", p))

        self._dup_groups = groups
        def update_ui():
            self.dup_tree.delete(*self.dup_tree.get_children())
            count, reclaim = 0, 0
            for fs, sz in groups:
                for idx in range(1, len(fs)):
                    self.dup_tree.insert("", "end", values=(fs[0], fs[idx], self.fmt(sz)))
                    count += 1
                    reclaim += sz
            self.dup_status.set(f"Encontrados {len(groups)} grupos ({count} duplicados, {self.fmt(reclaim)} recuperaveis).")
            self.dup_progress["value"] = 100
            self.dup_dir_var.set("")
        self.after(0, update_ui)

    def _trash_dup(self):
        sel = self.dup_tree.selection()
        if not sel:
            messagebox.showinfo("Info", "Selecione um ou mais pares.")
            return
        files = [self.dup_tree.item(s, "values")[1] for s in sel]
        if not messagebox.askyesno("Confirmar", f"Enviar {len(files)} arquivo(s) para a Lixeira?"):
            return
        for s, f2 in zip(sel, files):
            try:
                send2trash(f2)
                self.dup_tree.delete(s)
            except Exception as e:
                messagebox.showerror("Erro", f"{f2}\n{e}")
                return
        messagebox.showinfo("OK", f"{len(files)} arquivo(s) enviados para a Lixeira.")

    # ===== 5. LIMPEZA =====
    def _build_clean(self):
        top = ttk.Frame(self.clean_tab)
        top.pack(fill="x", padx=4, pady=4)
        ttk.Label(top, text="Pasta:").pack(side="left")
        self.clean_path = tk.StringVar(value="C:\\")
        ttk.Entry(top, textvariable=self.clean_path, width=28).pack(side="left", padx=4)
        ttk.Button(top, text="Procurar...", command=lambda: self._browse_to(self.clean_path)).pack(side="left")
        ttk.Label(top, text="Min:").pack(side="left", padx=(6, 2))
        self.clean_min_mb = tk.StringVar(value="100 MB")
        ttk.Combobox(top, textvariable=self.clean_min_mb, state="readonly", width=9, values=["50 MB", "100 MB", "500 MB", "1 GB"]).pack(side="left")
        ttk.Label(top, text="Idade:").pack(side="left", padx=(6, 2))
        self.clean_age = tk.StringVar(value="Qualquer")
        ttk.Combobox(top, textvariable=self.clean_age, state="readonly", width=11, values=["Qualquer", "> 30 dias", "> 180 dias", "> 1 ano"]).pack(side="left")
        ttk.Button(top, text="Buscar", command=self._find_large).pack(side="left", padx=4)
        ttk.Button(top, text="Parar", command=lambda: getattr(self, "_clean_cancel", None) and self._clean_cancel.set()).pack(side="left", padx=2)
        ttk.Button(top, text="Enviar p/ Lixeira", command=self._trash_selected).pack(side="left", padx=4)

        self.clean_status = tk.StringVar(value="Pronto.")
        ttk.Label(self.clean_tab, textvariable=self.clean_status).pack(anchor="w", padx=4)
        self.clean_progress = ttk.Progressbar(self.clean_tab, mode="indeterminate")
        self.clean_progress.pack(fill="x", padx=4, pady=2)

        cols = ("arquivo", "tamanho", "modificado")
        self.clean_tree = ttk.Treeview(self.clean_tab, columns=cols, show="headings", selectmode="extended")
        self.clean_tree.heading("arquivo", text="Arquivo")
        self.clean_tree.heading("tamanho", text="Tamanho")
        self.clean_tree.heading("modificado", text="Modificado em")
        self.clean_tree.column("arquivo", width=700)
        self.clean_tree.column("tamanho", width=110, anchor="e")
        self.clean_tree.column("modificado", width=160)
        vsb = ttk.Scrollbar(self.clean_tab, orient="vertical", command=self.clean_tree.yview)
        self.clean_tree.configure(yscrollcommand=vsb.set)
        self.clean_tree.pack(side="left", fill="both", expand=True, padx=4, pady=4)
        vsb.pack(side="right", fill="y", pady=4)
        self._bind_context_menu(self.clean_tree, path_col=0)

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
        mb_map = {"50 MB": 50, "100 MB": 100, "500 MB": 500, "1 GB": 1024}
        threshold = mb_map.get(self.clean_min_mb.get(), 100) * 1024 * 1024
        age_map = {"> 30 dias": 30, "> 180 dias": 180, "> 1 ano": 365}
        days = age_map.get(self.clean_age.get(), 0)
        cutoff = (datetime.now() - timedelta(days=days)).timestamp() if days else None
        found = []
        for dp, _, fns in os.walk(root, onerror=lambda e: None):
            if self._clean_cancel.is_set():
                break
            for f in fns:
                fp = os.path.join(dp, f)
                try:
                    st = os.stat(fp)
                except OSError:
                    continue
                if st.st_size >= threshold and (cutoff is None or st.st_mtime <= cutoff):
                    found.append((fp, st.st_size, datetime.fromtimestamp(st.st_mtime).strftime("%d/%m/%Y %H:%M")))
        found.sort(key=lambda x: x[1], reverse=True)
        if self._clean_cancel.is_set():
            self.after(0, lambda: (self.clean_status.set("Interrompido."), self.clean_progress.stop()))
            return
        def update_ui():
            self.clean_tree.delete(*self.clean_tree.get_children())
            for fp, sz, mt in found:
                self.clean_tree.insert("", "end", values=(fp, self.fmt(sz), mt))
            self.clean_status.set(f"{len(found)} arquivos encontrados (Total: {self.fmt(sum(x[1] for x in found))}).")
            self.clean_progress.stop()
        self.after(0, update_ui)

    def _trash_selected(self):
        sel = self.clean_tree.selection()
        if not sel:
            return
        files = [self.clean_tree.item(s, "values")[0] for s in sel]
        if not messagebox.askyesno("Confirmar", f"Enviar {len(files)} arquivo(s) para a Lixeira?"):
            return
        for s, f in zip(sel, files):
            try:
                send2trash(f)
                self.clean_tree.delete(s)
            except Exception as e:
                messagebox.showerror("Erro", f"{f}\n{e}")
                return
        messagebox.showinfo("OK", "Arquivos enviados para a Lixeira.")

    def _quick_clean_temp(self):
        temp_dir = os.environ.get("TEMP")
        if not temp_dir or not os.path.exists(temp_dir):
            return
        if not messagebox.askyesno("Limpeza rapida", f"Enviar arquivos temporarios de\n{temp_dir}\npara a Lixeira?"):
            return
        removed = 0
        for name in os.listdir(temp_dir):
            try:
                send2trash(os.path.join(temp_dir, name))
                removed += 1
            except Exception:
                pass
        messagebox.showinfo("OK", f"{removed} item(ns) enviado(s) para a Lixeira.")

    # ===== 6. BENCHMARK & SUPERFICIE =====
    def _build_bench(self):
        frm = ttk.Frame(self.bench_tab, padding=6)
        frm.pack(fill="both", expand=True)
        b_box = ttk.LabelFrame(frm, text="Benchmark de Velocidade (estilo CrystalDiskMark)", padding=8)
        b_box.pack(fill="x", pady=(0, 8))
        row = ttk.Frame(b_box)
        row.pack(fill="x")
        ttk.Label(row, text="Pasta:").pack(side="left")
        self.bench_path = tk.StringVar(value="C:\\")
        ttk.Entry(row, textvariable=self.bench_path, width=32).pack(side="left", padx=4)
        ttk.Button(row, text="Procurar...", command=lambda: self._browse_to(self.bench_path)).pack(side="left")
        ttk.Label(row, text="Tamanho:").pack(side="left", padx=(8, 2))
        self.bench_size = tk.StringVar(value="128 MB")
        ttk.Combobox(row, textvariable=self.bench_size, state="readonly", width=9, values=["64 MB", "128 MB", "256 MB", "512 MB"]).pack(side="left")
        ttk.Button(row, text="Iniciar Benchmark", command=self._start_bench).pack(side="left", padx=6)
        ttk.Button(row, text="Parar", command=lambda: getattr(self, "_bench_cancel", None) and self._bench_cancel.set()).pack(side="left")

        self.bench_prog = ttk.Progressbar(b_box, mode="determinate", maximum=100)
        self.bench_prog.pack(fill="x", pady=4)
        self.bench_res_var = tk.StringVar(value="Pronto.")
        ttk.Label(b_box, textvariable=self.bench_res_var, font=("Segoe UI", 10, "bold")).pack(anchor="w")

        s_box = ttk.LabelFrame(frm, text="Teste de Superficie (Leitura nao-destrutiva de setores - requer Admin)", padding=8)
        s_box.pack(fill="both", expand=True)
        srow = ttk.Frame(s_box)
        srow.pack(fill="x")
        ttk.Label(srow, text="Disco:").pack(side="left")
        self.surf_disk_var = tk.StringVar()
        self.surf_combo = ttk.Combobox(srow, textvariable=self.surf_disk_var, state="readonly", width=48)
        self.surf_combo.pack(side="left", padx=4)
        ttk.Button(srow, text="Iniciar Teste de Superficie", command=self._start_surface).pack(side="left", padx=4)
        ttk.Button(srow, text="Parar", command=lambda: getattr(self, "_surf_cancel", None) and self._surf_cancel.set()).pack(side="left")

        self.surf_prog = ttk.Progressbar(s_box, mode="determinate", maximum=100)
        self.surf_prog.pack(fill="x", pady=4)
        self.surf_status = tk.StringVar(value="Verde (<30ms) | Amarelo (30-150ms) | Laranja (>150ms) | Vermelho (Erro)")
        ttk.Label(s_box, textvariable=self.surf_status).pack(anchor="w")
        self.surf_fig = Figure(figsize=(8, 3.2), dpi=90)
        self.surf_ax = self.surf_fig.add_subplot(111)
        self.surf_canvas = FigureCanvasTkAgg(self.surf_fig, master=s_box)
        self.surf_canvas.get_tk_widget().pack(fill="both", expand=True, pady=4)

    def _start_bench(self):
        p = self.bench_path.get().strip()
        if not p or not os.path.exists(p):
            return
        sz = int(self.bench_size.get().split()[0])
        self._bench_cancel = threading.Event()
        self.bench_prog["value"] = 0
        def worker():
            try:
                res = run_benchmark(
                    p, size_mb=sz,
                    progress_cb=lambda pct, msg: self.after(0, lambda: (self.bench_prog.__setitem__("value", pct), self.bench_res_var.set(msg))),
                    cancel=self._bench_cancel,
                )
                if res:
                    txt = f"Escrita Seq: {res['seq_write_mb_s']:.1f} MB/s  |  Leitura Seq: {res['seq_read_mb_s']:.1f} MB/s  |  4K: {res['rand4k_iops']:.0f} IOPS ({res['rand4k_mb_s']:.2f} MB/s)"
                    self.after(0, lambda: self.bench_res_var.set(txt))
            except Exception as e:
                self.after(0, lambda err=e: self.bench_res_var.set(f"Erro: {err}"))
        threading.Thread(target=worker, daemon=True).start()

    def _start_surface(self):
        if not self._ensure_admin("Teste de Superficie") or not self.surf_disk_var.get():
            return
        disk_num = self._parse_disk_num(self.surf_disk_var.get())
        wd = next((d for d in self._win_disks if d["number"] == disk_num), None)
        if not wd:
            return
        self._surf_cancel = threading.Event()
        def worker():
            try:
                blocks = run_surface_scan(
                    f"\\\\.\\PhysicalDrive{disk_num}", wd["size"], num_blocks=200,
                    progress_cb=lambda pct, b: (pct % 10 == 0 or pct == 100) and self.after(0, lambda p=pct, bl=list(b): self._render_surface_grid(p, bl)),
                    cancel=self._surf_cancel,
                )
                self.after(0, lambda: self._render_surface_grid(100, blocks))
            except Exception as e:
                self.after(0, lambda err=e: self.surf_status.set(f"Erro: {err}"))
        threading.Thread(target=worker, daemon=True).start()

    def _render_surface_grid(self, pct, blocks):
        self.surf_prog["value"] = pct
        self.surf_ax.clear()
        cols, rows = 20, 10
        errs = sum(1 for _, _, ok in blocks if not ok)
        slow = sum(1 for _, ms, ok in blocks if ok and ms >= 150)
        for idx, ms, ok in blocks:
            r, c = divmod(idx, cols)
            col = "#d9534f" if not ok else ("#fd7e14" if ms >= 150 else ("#f0ad4e" if ms >= 30 else "#5cb85c"))
            self.surf_ax.add_patch(matplotlib.patches.Rectangle((c, rows - 1 - r), 0.9, 0.85, color=col))
        self.surf_ax.set_xlim(0, cols)
        self.surf_ax.set_ylim(0, rows)
        self.surf_ax.axis("off")
        self.surf_ax.set_title(f"Blocos: {len(blocks)}/200 | Lentos: {slow} | Erros: {errs}")
        self.surf_canvas.draw_idle()
        self.surf_status.set(f"Progresso: {pct}% | Erros: {errs}")

    # ===== 7. CLONAGEM & BACKUP VHDX =====
    def _build_clone(self):
        frm = ttk.Frame(self.clone_tab, padding=6)
        frm.pack(fill="both", expand=True)

        # Backup VHDX Montavel + Incremental
        v_box = ttk.LabelFrame(frm, text="Backup Profissional em VHDX Montavel (Incremental, funciona no Windows 11 Home/Pro - requer Admin)", padding=8)
        v_box.pack(fill="x", pady=(0, 6))
        rv1 = ttk.Frame(v_box)
        rv1.pack(fill="x", pady=2)
        ttk.Label(rv1, text="Origem:").pack(side="left")
        self.vhdx_src = tk.StringVar()
        ttk.Entry(rv1, textvariable=self.vhdx_src, width=28).pack(side="left", padx=4)
        ttk.Button(rv1, text="...", command=lambda: self._browse_to(self.vhdx_src)).pack(side="left")
        ttk.Label(rv1, text="Arquivo .VHDX:").pack(side="left", padx=(8, 2))
        self.vhdx_dst = tk.StringVar()
        ttk.Entry(rv1, textvariable=self.vhdx_dst, width=32).pack(side="left", padx=4)
        ttk.Button(rv1, text="Salvar como...", command=self._pick_vhdx_save).pack(side="left")
        self.vhdx_inc = tk.BooleanVar(value=True)
        ttk.Checkbutton(rv1, text="Incremental", variable=self.vhdx_inc).pack(side="left", padx=6)

        rv2 = ttk.Frame(v_box)
        rv2.pack(fill="x", pady=4)
        ttk.Button(rv2, text="Executar Backup VHDX", command=self._start_vhdx_backup).pack(side="left")
        ttk.Button(rv2, text="Montar VHDX...", command=self._mount_vhdx_ui).pack(side="left", padx=4)
        ttk.Button(rv2, text="Desmontar VHDX...", command=self._dismount_vhdx_ui).pack(side="left", padx=2)
        ttk.Button(rv2, text="Agendar Backup Diario (Windows)", command=self._schedule_backup_ui).pack(side="left", padx=8)

        # Clonagem Direta Disco -> Disco & IMG
        c_box = ttk.LabelFrame(frm, text="Clonagem Setor-a-Setor e Imagem Bruta (.IMG) (requer Admin)", padding=8)
        c_box.pack(fill="x", pady=(0, 6))
        r1 = ttk.Frame(c_box)
        r1.pack(fill="x", pady=2)
        ttk.Label(r1, text="Origem:").pack(side="left")
        self.clone_src_var = tk.StringVar()
        self.clone_src_cb = ttk.Combobox(r1, textvariable=self.clone_src_var, state="readonly", width=42)
        self.clone_src_cb.pack(side="left", padx=4)
        ttk.Label(r1, text="Destino:").pack(side="left", padx=(8, 2))
        self.clone_dst_var = tk.StringVar()
        self.clone_dst_cb = ttk.Combobox(r1, textvariable=self.clone_dst_var, state="readonly", width=42)
        self.clone_dst_cb.pack(side="left", padx=4)
        r2 = ttk.Frame(c_box)
        r2.pack(fill="x", pady=4)
        ttk.Button(r2, text="Clonar Disco -> Disco", command=self._start_disk_clone).pack(side="left")
        ttk.Button(r2, text="Gerar Imagem Bruta .IMG (da Origem)...", command=self._start_disk_image).pack(side="left", padx=8)

        # Espelhamento Inteligente (somente usados)
        m_box = ttk.LabelFrame(frm, text="Copia Inteligente / Espelhamento (somente arquivos usados, permite SSD menor)", padding=8)
        m_box.pack(fill="x", pady=(0, 6))
        r3 = ttk.Frame(m_box)
        r3.pack(fill="x")
        ttk.Label(r3, text="Origem:").pack(side="left")
        self.mir_src = tk.StringVar()
        ttk.Entry(r3, textvariable=self.mir_src, width=28).pack(side="left", padx=4)
        ttk.Button(r3, text="...", command=lambda: self._browse_to(self.mir_src)).pack(side="left")
        ttk.Label(r3, text="Destino:").pack(side="left", padx=(8, 2))
        self.mir_dst = tk.StringVar()
        ttk.Entry(r3, textvariable=self.mir_dst, width=28).pack(side="left", padx=4)
        ttk.Button(r3, text="...", command=lambda: self._browse_to(self.mir_dst)).pack(side="left")
        ttk.Button(r3, text="Espelhar Dados", command=self._start_folder_mirror).pack(side="left", padx=6)

        self.clone_prog = ttk.Progressbar(frm, mode="determinate", maximum=100)
        self.clone_prog.pack(fill="x", pady=4)
        self.clone_status = tk.StringVar(value="Pronto. Trava de seguranca: o disco de boot do Windows nunca pode ser sobrescrito.")
        ttk.Label(frm, textvariable=self.clone_status).pack(anchor="w")
        ttk.Button(frm, text="Parar Operacao Atual", command=lambda: getattr(self, "_clone_cancel", None) and self._clone_cancel.set()).pack(anchor="w", pady=4)

    def _refresh_disk_combos(self):
        opts = [
            f"Disk {d['number']}: {d['model']} ({self.fmt(d['size'])}) [{', '.join(d['letters']) or 'sem letra'}]"
            for d in self._win_disks if d.get("number") is not None
        ]
        for cb in (self.surf_combo, self.clone_src_cb, self.clone_dst_cb):
            cb["values"] = opts
        if opts:
            if not self.surf_disk_var.get():
                self.surf_disk_var.set(opts[0])
            if not self.clone_src_var.get():
                self.clone_src_var.set(opts[0])

    def _parse_disk_num(self, val):
        return int(val.split(":")[0].replace("Disk ", "").strip())

    def _pick_vhdx_save(self):
        f = filedialog.asksaveasfilename(defaultextension=".vhdx", filetypes=[("Disco Virtual VHDX", "*.vhdx")])
        if f:
            self.vhdx_dst.set(f)

    def _start_vhdx_backup(self):
        if not self._ensure_admin("Backup em VHDX"):
            return
        s, v = self.vhdx_src.get().strip(), self.vhdx_dst.get().strip()
        if not s or not os.path.exists(s) or not v:
            messagebox.showerror("Erro", "Informe pasta de origem e caminho do .vhdx.")
            return
        self._clone_cancel = threading.Event()
        self.clone_status.set("Iniciando backup em VHDX...")
        def worker():
            rc, msg = create_or_update_vhdx_backup(
                s, v, incremental=self.vhdx_inc.get(),
                progress_cb=lambda m: self.after(0, lambda txt=m: self.clone_status.set(txt)),
                cancel=self._clone_cancel,
            )
            self.after(0, lambda: self.clone_status.set(msg))
        threading.Thread(target=worker, daemon=True).start()

    def _mount_vhdx_ui(self):
        if not self._ensure_admin("Montar VHDX"):
            return
        f = filedialog.askopenfilename(filetypes=[("Disco Virtual VHDX", "*.vhdx")])
        if not f:
            return
        rc, letter, out = mount_vhdx(f)
        if rc == 0 and os.path.exists(f"{letter}:\\"):
            messagebox.showinfo("VHDX Montado", f"Montado na unidade {letter}:\\")
            subprocess.Popen(["explorer", f"{letter}:\\"])
        else:
            messagebox.showerror("Erro", out)

    def _dismount_vhdx_ui(self):
        if not self._ensure_admin("Desmontar VHDX"):
            return
        f = filedialog.askopenfilename(filetypes=[("Disco Virtual VHDX", "*.vhdx")])
        if not f:
            return
        rc, out = dismount_vhdx(f)
        messagebox.showinfo("Desmontar VHDX", out or ("Desmontado!" if rc == 0 else f"Erro {rc}"))

    def _schedule_backup_ui(self):
        if not self._ensure_admin("Agendar Backup no Windows"):
            return
        s, d = self.mir_src.get().strip() or self.vhdx_src.get().strip(), self.mir_dst.get().strip()
        if not s or not d:
            messagebox.showinfo("Info", "Preencha Origem e Destino na secao 'Copia Inteligente' abaixo para agendar.")
            return
        hhmm = simpledialog.askstring("Agendar Backup", "Horario diario (HH:MM):", initialvalue="02:00")
        if not hhmm:
            return
        rc, out = schedule_backup_task("GestorDeDisco_Backup", s, d, schedule="DAILY", time_str=hhmm)
        messagebox.showinfo("Agendador de Tarefas", out or f"Codigo: {rc}")

    def _start_disk_clone(self):
        if not self._ensure_admin("Clonagem de Disco"):
            return
        if not self.clone_src_var.get() or not self.clone_dst_var.get():
            return
        s_num = self._parse_disk_num(self.clone_src_var.get())
        d_num = self._parse_disk_num(self.clone_dst_var.get())
        if s_num == d_num:
            messagebox.showerror("Erro", "Origem e destino devem ser discos diferentes.")
            return
        src_d = next(d for d in self._win_disks if d["number"] == s_num)
        dst_d = next(d for d in self._win_disks if d["number"] == d_num)
        if dst_d.get("is_boot") or dst_d.get("is_system") or any(l.startswith("C:") for l in dst_d.get("letters", [])):
            messagebox.showerror("Bloqueado", "O destino contem o Windows/Boot. Clonagem bloqueada.")
            return
        if dst_d["size"] < src_d["size"]:
            messagebox.showerror("Erro", "Destino menor que a origem.")
            return
        if not messagebox.askyesno("ATENCAO", f"Sobrescrever TODOS os dados de Disk {d_num} ({dst_d['model']})?"):
            return
        self._clone_cancel = threading.Event()
        def worker():
            try:
                copied, ok = clone_physical_disk(
                    s_num, d_num, src_d["size"],
                    progress_cb=lambda pct, c, mb_s: self.after(0, lambda: (
                        self.clone_prog.__setitem__("value", pct),
                        self.clone_status.set(f"Clonando: {pct}% ({self.fmt(c)}) - {mb_s:.1f} MB/s"),
                    )),
                    cancel=self._clone_cancel,
                )
                self.after(0, lambda: self.clone_status.set(f"Clonagem {'concluida' if ok else 'interrompida'} ({self.fmt(copied)})."))
            except Exception as e:
                self.after(0, lambda err=e: self.clone_status.set(f"Erro: {err}"))
        threading.Thread(target=worker, daemon=True).start()

    def _start_disk_image(self):
        if not self._ensure_admin("Backup em Imagem .IMG") or not self.clone_src_var.get():
            return
        s_num = self._parse_disk_num(self.clone_src_var.get())
        src_d = next(d for d in self._win_disks if d["number"] == s_num)
        img_path = filedialog.asksaveasfilename(defaultextension=".img", filetypes=[("Imagem de Disco", "*.img")])
        if not img_path:
            return
        self._clone_cancel = threading.Event()
        def worker():
            try:
                copied, ok = create_disk_image(
                    s_num, img_path, src_d["size"],
                    progress_cb=lambda pct, c, mb_s: self.after(0, lambda: (
                        self.clone_prog.__setitem__("value", pct),
                        self.clone_status.set(f"Gerando .IMG: {pct}% ({self.fmt(c)}) - {mb_s:.1f} MB/s"),
                    )),
                    cancel=self._clone_cancel,
                )
                self.after(0, lambda: self.clone_status.set(f"Imagem {'salva' if ok else 'interrompida'}: {self.fmt(copied)}."))
            except Exception as e:
                self.after(0, lambda err=e: self.clone_status.set(f"Erro: {err}"))
        threading.Thread(target=worker, daemon=True).start()

    def _start_folder_mirror(self):
        s, d = self.mir_src.get().strip(), self.mir_dst.get().strip()
        if not s or not d or not os.path.exists(s):
            return
        self._clone_cancel = threading.Event()
        def worker():
            rc, _ = clone_folder_mirror(
                s, d,
                progress_cb=lambda line: self.after(0, lambda l=line: self.clone_status.set(f"Robocopy: {l}")),
                cancel=self._clone_cancel,
            )
            self.after(0, lambda: self.clone_status.set(f"Copia finalizada (codigo {rc})."))
        threading.Thread(target=worker, daemon=True).start()

    # ===== 8. CRIPTOGRAFIA (BITLOCKER) =====
    def _build_bitlocker(self):
        top = ttk.Frame(self.bit_tab)
        top.pack(fill="x", padx=4, pady=4)
        ttk.Button(top, text="Analisar Criptografia (BitLocker)", command=self._load_bitlocker).pack(side="left")
        ttk.Button(top, text="Ver Protetores / Chave", command=self._show_bitlocker_protectors).pack(side="left", padx=4)
        ttk.Button(top, text="Suspender Protecao", command=lambda: self._bitlocker_toggle_suspend(True)).pack(side="left", padx=4)
        ttk.Button(top, text="Retomar Protecao", command=lambda: self._bitlocker_toggle_suspend(False)).pack(side="left", padx=2)
        ttk.Button(top, text="Descriptografar Disco (BitLocker OFF)", command=self._decrypt_bitlocker).pack(side="left", padx=8)

        self.bit_status = tk.StringVar(value="Clique em 'Analisar Criptografia (BitLocker)' (requer Administrador).")
        ttk.Label(self.bit_tab, textvariable=self.bit_status).pack(anchor="w", padx=4)

        cols = ("mount", "tipo", "status", "pct", "metodo", "protecao", "bloqueio", "protetores")
        self.bit_tree = ttk.Treeview(self.bit_tab, columns=cols, show="headings", height=7)
        for c, w, t in (
            ("mount", 70, "Volume"), ("tipo", 110, "Tipo"), ("status", 200, "Status Conversao"),
            ("pct", 70, "% Cript."), ("metodo", 130, "Algoritmo"), ("protecao", 100, "Protecao"),
            ("bloqueio", 110, "Bloqueio"), ("protetores", 220, "Protetores"),
        ):
            self.bit_tree.heading(c, text=t)
            self.bit_tree.column(c, width=w)
        self.bit_tree.pack(fill="x", padx=4, pady=4)

        self.bit_detail = tk.Text(self.bit_tab, height=14, wrap="word")
        self.bit_detail.pack(fill="both", expand=True, padx=4, pady=4)

    def _load_bitlocker(self):
        if not self._ensure_admin("Analise BitLocker"):
            return
        self.bit_status.set("Consultando BitLocker nos volumes do Windows 11...")
        threading.Thread(target=self._load_bitlocker_worker, daemon=True).start()

    def _load_bitlocker_worker(self):
        try:
            vols = get_bitlocker_status()
            def ui():
                self.bit_tree.delete(*self.bit_tree.get_children())
                for v in vols:
                    self.bit_tree.insert("", "end", values=(
                        v["mount"], v["volume_type"], v["status"], f"{v['pct']}%",
                        v["method"], v["protection"], v["lock"], v["protectors"],
                    ))
                enc_count = sum(1 for v in vols if (v["pct"] or 0) > 0)
                self.bit_status.set(f"{len(vols)} volume(s) | {enc_count} com criptografia ativa/em andamento.")
            self.after(0, ui)
        except Exception as e:
            self.after(0, lambda err=e: self.bit_status.set(f"Erro BitLocker: {err}"))

    def _selected_bitlocker_mount(self):
        sel = self.bit_tree.selection()
        if not sel:
            messagebox.showinfo("Info", "Selecione um volume na tabela acima.")
            return None
        return self.bit_tree.item(sel[0], "values")[0]

    def _show_bitlocker_protectors(self):
        if not self._ensure_admin("Ver Protetores BitLocker"):
            return
        m = self._selected_bitlocker_mount()
        if m:
            self.bit_detail.delete("1.0", "end")
            self.bit_detail.insert("1.0", get_bitlocker_protectors(m))

    def _bitlocker_toggle_suspend(self, suspend):
        if not self._ensure_admin("Suspender/Retomar BitLocker"):
            return
        m = self._selected_bitlocker_mount()
        if m:
            _, out = suspend_or_resume_bitlocker(m, suspend=suspend)
            self.bit_detail.delete("1.0", "end")
            self.bit_detail.insert("1.0", out)
            self._load_bitlocker()

    def _decrypt_bitlocker(self):
        if not self._ensure_admin("Descriptografar BitLocker"):
            return
        m = self._selected_bitlocker_mount()
        if m and messagebox.askyesno("Descriptografar", f"Iniciar descriptografia oficial do Windows em {m} (manage-bde -off)?"):
            _, out = decrypt_bitlocker_volume(m)
            self.bit_detail.delete("1.0", "end")
            self.bit_detail.insert("1.0", out)
            self._load_bitlocker()

    # ===== 9. SEGURANCA & VSS =====
    def _build_security(self):
        frm = ttk.Frame(self.sec_tab, padding=8)
        frm.pack(fill="both", expand=True)

        w_box = ttk.LabelFrame(frm, text="Limpeza Segura de Espaco Livre (Secure Wipe - nao apaga arquivos existentes)", padding=8)
        w_box.pack(fill="x", pady=(0, 8))
        rw = ttk.Frame(w_box)
        rw.pack(fill="x")
        ttk.Label(rw, text="Unidade:").pack(side="left")
        self.wipe_drive = tk.StringVar(value="D:\\")
        ttk.Entry(rw, textvariable=self.wipe_drive, width=14).pack(side="left", padx=4)
        ttk.Label(rw, text="Passadas:").pack(side="left", padx=(6, 2))
        self.wipe_passes = tk.StringVar(value="1 (Zeros)")
        ttk.Combobox(rw, textvariable=self.wipe_passes, state="readonly", width=16, values=["1 (Zeros)", "3 (DoD Aleatorio)"]).pack(side="left")
        ttk.Button(rw, text="Limpar Espaco Livre", command=self._start_wipe).pack(side="left", padx=6)
        ttk.Button(rw, text="Parar", command=lambda: getattr(self, "_wipe_cancel", None) and self._wipe_cancel.set()).pack(side="left")
        ttk.Button(rw, text="Destruir Arquivo (Shredder)...", command=self._shred_file_ui).pack(side="left", padx=12)

        self.wipe_prog = ttk.Progressbar(w_box, mode="determinate", maximum=100)
        self.wipe_prog.pack(fill="x", pady=4)
        self.wipe_status = tk.StringVar(value="Pronto. Sobrescreve apenas blocos livres para impedir recuperacao de arquivos ja apagados.")
        ttk.Label(w_box, textvariable=self.wipe_status).pack(anchor="w")

        v_box = ttk.LabelFrame(frm, text="Recuperacao: Copias de Sombra do Windows (VSS / Versoes Anteriores - requer Admin)", padding=8)
        v_box.pack(fill="both", expand=True)
        ttk.Button(v_box, text="Listar Pontos de Restauracao / Shadow Copies", command=self._load_vss).pack(anchor="w", pady=(0, 4))
        self.vss_text = tk.Text(v_box, wrap="word")
        self.vss_text.pack(fill="both", expand=True)

    def _start_wipe(self):
        dr = self.wipe_drive.get().strip()
        if not dr or not os.path.exists(dr):
            messagebox.showerror("Erro", "Unidade invalida.")
            return
        passes = 3 if self.wipe_passes.get().startswith("3") else 1
        if not messagebox.askyesno("Confirmar Secure Wipe", f"Sobrescrever o espaco livre de {dr} ({passes} passada(s))?\nArquivos existentes NAO serao apagados."):
            return
        self._wipe_cancel = threading.Event()
        self.wipe_prog["value"] = 0
        def worker():
            ok, msg = wipe_free_space(
                dr, passes=passes,
                progress_cb=lambda pct, txt: self.after(0, lambda: (self.wipe_prog.__setitem__("value", pct), self.wipe_status.set(txt))),
                cancel=self._wipe_cancel,
            )
            self.after(0, lambda: self.wipe_status.set(msg))
        threading.Thread(target=worker, daemon=True).start()

    def _shred_file_ui(self):
        f = filedialog.askopenfilename(title="Escolha o arquivo para destruir permanentemente")
        if not f:
            return
        if not messagebox.askyesno("ATENCAO - IRREVERSIVEL", f"Sobrescrever e destruir permanentemente (sem Lixeira)?\n{f}"):
            return
        try:
            shred_file(f, passes=3)
            messagebox.showinfo("Concluido", "Arquivo destruido com seguranca.")
        except Exception as e:
            messagebox.showerror("Erro", str(e))

    def _load_vss(self):
        if not self._ensure_admin("Listar Shadow Copies (VSS)"):
            return
        self.vss_text.delete("1.0", "end")
        self.vss_text.insert("1.0", list_vss_shadows())

    # ===== 10. SISTEMAS DE ARQUIVOS LINUX / MACOS =====
    def _build_filesystems(self):
        frm = ttk.Frame(self.fs_tab, padding=8)
        frm.pack(fill="both", expand=True)

        top = ttk.Frame(frm)
        top.pack(fill="x", pady=(0, 4))
        ttk.Button(top, text="Analisar discos e particoes", command=self._load_filesystems).pack(side="left")
        ttk.Button(top, text="Abrir imagem (.img / .iso)...", command=self._open_image_probe).pack(side="left", padx=6)
        ttk.Button(top, text="Navegar / Extrair (ext2/3/4)", command=self._browse_selected_fs).pack(side="left")
        ttk.Label(top, text="Leitura direta dos superblocos: ext2/3/4, Btrfs, XFS, F2FS, LUKS, APFS, HFS+, ISO, swap",
                  foreground="#666").pack(side="left", padx=12)

        self.fs_status = tk.StringVar(value="Pronto. Use Administrador para ler particoes sem letra (Linux/macOS).")
        ttk.Label(frm, textvariable=self.fs_status).pack(anchor="w")

        cols = ("disk", "part", "letra", "modelo", "fs", "rotulo", "tamanho", "livre", "cripto", "detalhe")
        self.fstree = ttk.Treeview(frm, columns=cols, show="headings")
        for c, w, t in (
            ("disk", 55, "Disco"), ("part", 50, "Part."), ("letra", 50, "Letra"),
            ("modelo", 150, "Modelo"), ("fs", 130, "Sistema"), ("rotulo", 110, "Rotulo"),
            ("tamanho", 95, "Tamanho"), ("livre", 95, "Livre"), ("cripto", 80, "Cripto"),
            ("detalhe", 280, "Detalhes"),
        ):
            self.fstree.heading(c, text=t)
            self.fstree.column(c, width=w)
        self.fstree.pack(fill="both", expand=True, pady=4)
        self.fstree.bind("<Double-1>", lambda e: self._browse_selected_fs())
        self._fs_data = []

        info = (
            "Dica: particoes Linux aparecem sem letra no Windows. O app identifica o tipo pelo superbloco "
            "e, para ext2/ext3/ext4, permite abrir pastas e extrair arquivos sem driver ou WSL. "
            "Volumes LUKS/FileVault sao identificados como criptografados (a senha nao e pedida)."
        )
        ttk.Label(frm, text=info, wraplength=1100, foreground="#555").pack(anchor="w")

    def _load_filesystems(self):
        if not self._ensure_admin("Analisar sistemas de arquivos de outros SO"):
            return
        self.fs_status.set("Lendo superblocos de todas as particoes...")
        def worker():
            try:
                parts = analyze_disks()
                self.after(0, lambda: self._render_filesystems(parts))
            except Exception as e:
                self.after(0, lambda err=e: self.fs_status.set(f"Erro: {err}"))
        threading.Thread(target=worker, daemon=True).start()

    def _render_filesystems(self, parts):
        self._fs_data = parts
        self.fstree.delete(*self.fstree.get_children())
        known = 0
        for p in parts:
            fs = p.get("fs") or FS_UNKNOWN
            if fs != FS_UNKNOWN:
                known += 1
            self.fstree.insert("", "end", values=(
                p.get("DiskNumber"), p.get("PartitionNumber"),
                p.get("DriveLetter") or "-", (p.get("Model") or "")[:38],
                fs, p.get("label") or "-", self.fmt(p.get("total") or 0),
                self.fmt(p.get("free") or 0) if p.get("free") else "-",
                "SIM" if p.get("encrypted") else "-",
                p.get("error") or p.get("detail") or "-",
            ))
        self.fs_status.set(f"{len(parts)} particao(oes) analisada(s); {known} com sistema reconhecido.")

    def _selected_fs(self):
        sel = self.fstree.selection()
        if not sel:
            messagebox.showinfo("Info", "Selecione uma particao na tabela.")
            return None
        return self._fs_data[self.fstree.index(sel[0])]

    def _browse_selected_fs(self):
        p = self._selected_fs()
        if not p:
            return
        if (p.get("fs") or "") not in (FS_EXT2, FS_EXT3, FS_EXT4):
            messagebox.showinfo("Navegador ext", f"Esta particao e {p.get('fs')}.\nO navegador interno le ext2/ext3/ext4 (ou imagens .img).")
            return
        if not p.get("Offset"):
            messagebox.showerror("Erro", "Offset da particao indisponivel.")
            return
        dev = f"\\\\.\\PhysicalDrive{int(p['DiskNumber'])}"
        self._open_ext_browser(dev, int(p["Offset"]),
                               f"{p.get('label') or 'ext'} - Disco {p.get('DiskNumber')} Particao {p.get('PartitionNumber')}")

    def _open_image_probe(self):
        path = filedialog.askopenfilename(
            title="Abrir imagem de disco (.img, .iso, .dd)",
            filetypes=[("Imagens de disco", "*.img *.iso *.dd *.raw *.bin"), ("Todos", "*.*")],
        )
        if not path:
            return
        self.fs_status.set("Analisando imagem...")
        def worker():
            try:
                info = probe_image(path)
                def ui():
                    desc = (f"Sistema: {info.get('fs')}\nRotulo: {info.get('label') or '-'}\n"
                            f"Tamanho: {self.fmt(info.get('total') or 0)}\nBloco: {info.get('block_size')} bytes\n"
                            f"Criptografado: {'Sim' if info.get('encrypted') else 'Nao'}\n"
                            f"Detalhes: {info.get('detail') or '-'}\nRecursos: {', '.join(info.get('features') or []) or '-'}")
                    self.fs_status.set(f"Imagem: {os.path.basename(path)} - {info.get('fs')}")
                    messagebox.showinfo("Analise da imagem", desc)
                    if (info.get("fs") or "") in (FS_EXT2, FS_EXT3, FS_EXT4):
                        self._open_ext_browser(path, 0, f"Imagem {os.path.basename(path)}")
                self.after(0, ui)
            except Exception as e:
                self.after(0, lambda err=e: messagebox.showerror("Erro", f"Nao foi possivel analisar a imagem:\n{err}"))
        threading.Thread(target=worker, daemon=True).start()

    def _open_ext_browser(self, path, offset, title):
        try:
            vol, src = open_ext(path, offset)
        except Exception as e:
            messagebox.showerror("Erro", f"Nao foi possivel abrir o volume ext:\n{e}")
            return
        win = tk.Toplevel(self)
        win.title(f"Navegador ext - {title}")
        win.geometry("960x600")
        bar = ttk.Frame(win, padding=6)
        bar.pack(fill="x")
        path_var = tk.StringVar(value="/")
        status_var = tk.StringVar(value="")
        back_btn = ttk.Button(bar, text="Voltar (..)")
        back_btn.pack(side="left")
        ttk.Label(bar, textvariable=path_var).pack(side="left", padx=10)
        extract_btn = ttk.Button(bar, text="Extrair selecionado...")
        extract_btn.pack(side="right", padx=4)

        cols = ("tipo", "tamanho", "inode")
        tree = ttk.Treeview(win, columns=cols, show="tree headings")
        tree.heading("#0", text="Nome")
        tree.heading("tipo", text="Tipo")
        tree.heading("tamanho", text="Tamanho")
        tree.heading("inode", text="Inode")
        tree.column("#0", width=520)
        tree.column("tipo", width=100)
        tree.column("tamanho", width=120)
        tree.column("inode", width=80)
        tree.pack(fill="both", expand=True, padx=6)
        sb = ttk.Scrollbar(win, orient="vertical", command=tree.yview)
        sb.place(relx=1.0, rely=0.5, anchor="e")
        tree.configure(yscrollcommand=sb.set)
        ttk.Label(win, textvariable=status_var, padding=6).pack(fill="x")

        state = {"stack": [(2, "/")], "entries": []}
        info = vol.volume_info()
        status_var.set(f"{info['fs'].upper()} {info.get('label') or ''} | {len(info.get('features') or [])} recursos | "
                       f"livre {self.fmt(info.get('free') or 0)} de {self.fmt(info.get('total') or 0)}")

        def load(ino, display):
            status_var.set("Lendo diretorio...")

            def worker():
                try:
                    entries = vol.listdir(ino)
                    def ui():
                        tree.delete(*tree.get_children())
                        state["entries"] = entries
                        for e in entries:
                            tree.insert("", "end", text=e["name"], values=(
                                e["type"],
                                self.fmt(e["size"]) if e["type"] != "Pasta" else "<pasta>",
                                e["inode"],
                            ))
                        path_var.set(display)
                        status_var.set(f"{len(entries)} item(ns). Duplo clique abre pastas ou extrai arquivos.")
                    self.after(0, ui)
                except Exception as e:
                    self.after(0, lambda err=e: status_var.set(f"Erro ao ler pasta: {err}"))
            threading.Thread(target=worker, daemon=True).start()

        def go_back():
            if len(state["stack"]) > 1:
                state["stack"].pop()
                ino, display = state["stack"][-1]
                load(ino, display)

        def open_sel(event=None):
            sel = tree.selection()
            if not sel:
                return
            idx = tree.index(sel[0])
            e = state["entries"][idx]
            if e["type"] == "Pasta":
                new_display = path_var.get().rstrip("/") + "/" + e["name"]
                state["stack"].append((e["inode"], new_display))
                load(e["inode"], new_display)
            else:
                extract(e)

        def extract(e=None):
            sel = tree.selection()
            if not sel and e is None:
                return
            if e is None:
                e = state["entries"][tree.index(sel[0])]
            dest = filedialog.askdirectory(parent=win, title="Pasta de destino para extracao")
            if not dest:
                return
            status_var.set("Extraindo...")

            def worker():
                try:
                    counter = extract_tree(vol, e["inode"], e["name"], dest,
                                           progress_cb=lambda pct: self.after(0, lambda: status_var.set(f"Extraindo... {pct}%")))
                    self.after(0, lambda: status_var.set(
                        f"Extraido: {counter['files']} arquivo(s), {self.fmt(counter['bytes'])} em {dest}"))
                except Exception as err:
                    self.after(0, lambda: status_var.set(f"Erro na extracao: {err}"))
            threading.Thread(target=worker, daemon=True).start()

        back_btn.configure(command=go_back)
        tree.bind("<Double-1>", open_sel)
        extract_btn.configure(command=extract)

        def on_close():
            try:
                src.close()
            except Exception:
                pass
            win.destroy()

        win.protocol("WM_DELETE_WINDOW", on_close)
        load(2, "/")

    # ===== 11. MIDIAS REMOVIVEIS =====
    def _build_media(self):
        frm = ttk.Frame(self.media_tab, padding=8)
        frm.pack(fill="both", expand=True)

        row1 = ttk.Frame(frm)
        row1.pack(fill="x", pady=2)
        ttk.Button(row1, text="Atualizar midias", command=self._load_media).pack(side="left")
        ttk.Button(row1, text="Detalhes / Saude (SMART)", command=self._media_details).pack(side="left", padx=4)
        ttk.Button(row1, text="Teste de velocidade", command=self._media_speed).pack(side="left", padx=2)
        ttk.Button(row1, text="Verificar superficie (Admin)", command=self._media_surface).pack(side="left", padx=4)
        ttk.Button(row1, text="Verificar sistema de arquivos (chkdsk)", command=self._media_check).pack(side="left")

        row2 = ttk.Frame(frm)
        row2.pack(fill="x", pady=2)
        ttk.Button(row2, text="Formatar volume...", command=self._media_format).pack(side="left")
        ttk.Button(row2, text="Apagar e reparticionar...", command=self._media_prepare).pack(side="left", padx=4)
        ttk.Button(row2, text="Gravar ISO (criar USB bootavel)...", command=self._media_write_iso).pack(side="left")
        ttk.Button(row2, text="Ejetar com seguranca", command=self._media_eject).pack(side="left", padx=4)
        ttk.Button(row2, text="Proteger / Desproteger escrita", command=self._media_write_protect).pack(side="left")
        ttk.Button(row2, text="Analisar espaco da midia", command=self._media_space).pack(side="left", padx=4)

        self.media_status = tk.StringVar(value="Conecte um pendrive ou cartao SD e clique em Atualizar midias.")
        ttk.Label(frm, textvariable=self.media_status).pack(anchor="w", pady=(2, 2))

        cols = ("disk", "modelo", "barramento", "tipo", "capacidade", "letras", "fs", "livre", "protecao", "saude")
        self.mtree = ttk.Treeview(frm, columns=cols, show="headings", height=8)
        for c, w, t in (
            ("disk", 50, "Disco"), ("modelo", 220, "Modelo"), ("barramento", 90, "Conexao"),
            ("tipo", 100, "Tipo"), ("capacidade", 100, "Capacidade"), ("letras", 80, "Letras"),
            ("fs", 110, "Sistema"), ("livre", 100, "Livre"), ("protecao", 80, "Escrita"),
            ("saude", 100, "Saude"),
        ):
            self.mtree.heading(c, text=t)
            self.mtree.column(c, width=w)
        self.mtree.pack(fill="x", pady=4)
        self.mtree.bind("<<TreeviewSelect>>", self._media_show_selected)
        self._media_data = []

        self.media_prog = ttk.Progressbar(frm, mode="determinate", maximum=100)
        self.media_prog.pack(fill="x", pady=(2, 4))

        self.media_text = tk.Text(frm, height=12, wrap="word")
        self.media_text.pack(fill="both", expand=True)
        self._load_media()

    def _load_media(self):
        self.media_status.set("Procurando midias removiveis...")
        def worker():
            try:
                items = list_removable_media()
                def ui():
                    self._media_data = items
                    self.mtree.delete(*self.mtree.get_children())
                    for m in items:
                        parts = m.get("Partitions") or []
                        letters = ", ".join(f"{p.get('DriveLetter')}:" for p in parts if p.get("DriveLetter")) or "-"
                        fs = ", ".join(sorted({p.get("FileSystem") for p in parts if p.get("FileSystem")})) or "-"
                        free = sum(int(p.get("Free") or 0) for p in parts)
                        self.mtree.insert("", "end", values=(
                            m.get("Number"), (m.get("Model") or "")[:40], m.get("BusType") or "-",
                            m.get("MediaType") or "Removivel", self.fmt(m.get("Size") or 0),
                            letters, fs, self.fmt(free) if free else "-",
                            "Somente leitura" if m.get("IsReadOnly") else "Livre",
                            m.get("Health") or "-",
                        ))
                    if items:
                        self.media_status.set(f"{len(items)} midia(s) removivel(is) detectada(s).")
                    else:
                        self.media_status.set("Nenhuma midia removivel detectada. Conecte um pendrive ou cartao SD.")
                self.after(0, ui)
            except Exception as e:
                self.after(0, lambda err=e: self.media_status.set(f"Erro: {err}"))
        threading.Thread(target=worker, daemon=True).start()

    def _selected_media(self):
        sel = self.mtree.selection()
        if not sel:
            messagebox.showinfo("Info", "Selecione uma midia na tabela.")
            return None
        idx = self.mtree.index(sel[0])
        if idx >= len(self._media_data):
            return None
        return self._media_data[idx]

    def _media_letter(self, media):
        for p in media.get("Partitions") or []:
            if p.get("DriveLetter"):
                return p["DriveLetter"]
        return None

    def _media_show_selected(self, event=None):
        m = self._selected_media()
        if not m:
            return
        lines = [
            f"Modelo: {m.get('Model') or '-'}",
            f"Numero do disco: {m.get('Number')}   Conexao: {m.get('BusType')}   Tipo: {m.get('MediaType') or '-'}",
            f"Serial: {m.get('Serial') or '-'}   Tabela: {m.get('PartitionStyle') or '-'}",
            f"Capacidade: {self.fmt(m.get('Size') or 0)}   Saude: {m.get('Health') or '-'}   Estado: {m.get('Operational') or '-'}",
            f"Protecao contra escrita: {'ATIVA (somente leitura)' if m.get('IsReadOnly') else 'desativada'}",
            "",
            "Particoes:",
        ]
        for p in m.get("Partitions") or []:
            lines.append(
                f"  #{p.get('PartitionNumber')}  {p.get('DriveLetter') or '-'}:  "
                f"{p.get('FileSystem') or '-'}  {p.get('Label') or ''}  "
                f"{self.fmt(p.get('Size') or 0)}  livre {self.fmt(p.get('Free') or 0)}"
            )
        if not (m.get("Partitions") or []):
            lines.append("  (sem particoes / midia virgem)")
        self.media_text.delete("1.0", "end")
        self.media_text.insert("1.0", "\n".join(lines))

    def _media_details(self):
        m = self._selected_media()
        if not m:
            return
        self.media_status.set("Lendo SMART e detalhes da midia...")
        def worker():
            try:
                d = get_media_details(int(m["Number"]))
                def ui():
                    if d.get("error"):
                        self.media_status.set(d["error"])
                        return
                    s = d.get("smart") or {}
                    lines = [
                        f"Modelo: {d.get('Model') or '-'}",
                        f"Serial: {d.get('Serial') or '-'}   Conexao: {d.get('BusType')}",
                        f"Capacidade: {self.fmt(d.get('Size') or 0)}   Alocado: {self.fmt(d.get('allocated') or 0)}   "
                        f"Nao alocado: {self.fmt(d.get('unallocated') or 0)}",
                        f"Saude informada pelo Windows: {d.get('Health') or '-'}",
                        "",
                        "Diagnostico SMART:",
                    ]
                    if s:
                        lines += [
                            f"  Modelo interno: {s.get('model') or '-'}   Firmware: {s.get('firmware') or '-'}",
                            f"  Temperatura: {s.get('temperature') if s.get('temperature') is not None else 'n/d'} C",
                            f"  Horas ligado: {s.get('hours') if s.get('hours') is not None else 'n/d'}",
                            f"  Saude SMART: {'APROVADO' if s.get('health') else ('FALHOU' if s.get('health') is False else 'n/d')}",
                            f"  Score estimado: {s.get('score')}%   Desgaste: {s.get('wear') if s.get('wear') is not None else 'n/d'}%",
                        ]
                        if s.get("messages"):
                            lines += ["  " + msg for msg in s["messages"]]
                    else:
                        lines.append(f"  {d.get('smart_message') or 'SMART nao disponivel (comum em pendrives e cartoes).'}")
                    lines += ["", "Dica: para testar o desempenho real use 'Teste de velocidade'; para setores use 'Verificar superficie'."]
                    self.media_text.delete("1.0", "end")
                    self.media_text.insert("1.0", "\n".join(lines))
                    self.media_status.set("Detalhes atualizados.")
                self.after(0, ui)
            except Exception as e:
                self.after(0, lambda err=e: self.media_status.set(f"Erro: {err}"))
        threading.Thread(target=worker, daemon=True).start()

    def _media_speed(self):
        m = self._selected_media()
        if not m:
            return
        letter = self._media_letter(m)
        if not letter:
            messagebox.showerror("Erro", "A midia nao tem volume com letra. Formate-a primeiro.")
            return
        self.media_prog["value"] = 0
        self.media_status.set(f"Testando velocidade de {letter}: (64 MB)...")
        def worker():
            try:
                res = run_benchmark(f"{letter}:\\", size_mb=64,
                                    progress_cb=lambda pct, txt: self.after(0, lambda: (self.media_prog.__setitem__("value", pct), self.media_status.set(txt))))
                def ui():
                    lines = [
                        f"Teste de velocidade em {letter}:",
                        f"  Escrita sequencial: {res.get('seq_write_mb_s', 0):.2f} MB/s",
                        f"  Leitura sequencial: {res.get('seq_read_mb_s', 0):.2f} MB/s",
                        f"  Leitura aleatoria 4K: {res.get('rand4k_iops', 0):.0f} IOPS ({res.get('rand4k_mb_s', 0):.2f} MB/s)",
                        "",
                        "Referencia: USB 2.0 ~ 20-40 MB/s; USB 3.0 ~ 80-150 MB/s; SSD externo ~ 400+ MB/s.",
                    ]
                    self.media_text.delete("1.0", "end")
                    self.media_text.insert("1.0", "\n".join(lines))
                    self.media_status.set("Teste de velocidade concluido.")
                self.after(0, ui)
            except Exception as e:
                self.after(0, lambda err=e: self.media_status.set(f"Erro no teste: {err}"))
        threading.Thread(target=worker, daemon=True).start()

    def _media_surface(self):
        m = self._selected_media()
        if not m or not self._ensure_admin("Verificar superficie da midia"):
            return
        dev = f"\\\\.\\PhysicalDrive{int(m['Number'])}"
        self.media_prog["value"] = 0
        self.media_status.set("Verificando superficie (nao destrutivo)...")
        def worker():
            try:
                res = run_surface_scan(dev, int(m.get("Size") or 0), num_blocks=200,
                                       progress_cb=lambda pct, blocks: self.after(0, lambda: (self.media_prog.__setitem__("value", pct), self.media_status.set(f"Superficie: {pct}%"))))
                def ui():
                    total = len(res) if res else 0
                    bad = sum(1 for _i, _ms, ok in res if not ok)
                    slow = sum(1 for _i, ms, ok in res if ok and ms > 150)
                    lines = [f"Superficie: {total} blocos testados",
                             f"  Lentos (>150 ms): {slow}",
                             f"  Erros de leitura: {bad}",
                             "",
                             "Resultado: " + ("ATENCAO - possiveis setores defeituosos." if bad or slow > 5 else "midia saudavel.")]
                    self.media_text.delete("1.0", "end")
                    self.media_text.insert("1.0", "\n".join(lines))
                    self.media_status.set("Verificacao de superficie concluida.")
                self.after(0, ui)
            except Exception as e:
                self.after(0, lambda err=e: self.media_status.set(f"Erro: {err}"))
        threading.Thread(target=worker, daemon=True).start()

    def _media_check(self):
        m = self._selected_media()
        if not m:
            return
        letter = self._media_letter(m)
        if not letter:
            messagebox.showerror("Erro", "A midia nao tem volume com letra.")
            return
        self.media_status.set(f"Executando chkdsk {letter}: (somente leitura)...")
        def worker():
            rc, out = check_filesystem(letter, fix=False)
            def ui():
                self.media_text.delete("1.0", "end")
                self.media_text.insert("1.0", out[-8000:])
                self.media_status.set(f"chkdsk concluido (codigo {rc}).")
            self.after(0, ui)
        threading.Thread(target=worker, daemon=True).start()

    def _media_format(self):
        m = self._selected_media()
        if not m:
            return
        letter = self._media_letter(m)
        if not letter:
            messagebox.showerror("Erro", "A midia nao tem volume com letra. Use 'Apagar e reparticionar'.")
            return
        fs = simpledialog.askstring("Formatar midia", "Sistema de arquivos (exFAT, NTFS ou FAT32):", initialvalue="exFAT")
        if not fs:
            return
        fs = fs.upper()
        if fs not in ("EXFAT", "NTFS", "FAT32"):
            messagebox.showerror("Erro", "Escolha exFAT, NTFS ou FAT32.")
            return
        label = simpledialog.askstring("Formatar midia", "Rotulo do volume:", initialvalue=m.get("Model") or "MIDIA") or ""
        if not messagebox.askyesno("ATENCAO - FORMATAR", f"Todos os dados de {letter}: serao APAGADOS.\nFormatar como {fs}?"):
            return
        self.media_status.set(f"Formatando {letter}: como {fs}...")
        self.media_prog["value"] = 20
        def worker():
            ok, out = format_media(letter, fs=fs, label=label)
            def ui():
                self.media_prog["value"] = 100 if ok else 0
                self.media_status.set("Formatacao concluida." if ok else f"Falha: {out}")
                if not ok:
                    messagebox.showerror("Formatar", out)
                self._load_media()
            self.after(0, ui)
        threading.Thread(target=worker, daemon=True).start()

    def _media_prepare(self):
        m = self._selected_media()
        if not m:
            return
        if not self._ensure_admin("Apagar e reparticionar midia"):
            return
        if m.get("IsBoot") or m.get("IsSystem"):
            messagebox.showerror("BLOQUEADO", "Esta midia contem o Windows em execucao.")
            return
        fs = simpledialog.askstring("Reparticionar", "Sistema de arquivos (exFAT, NTFS, FAT32):", initialvalue="exFAT")
        if not fs:
            return
        style = simpledialog.askstring("Reparticionar", "Tabela de particoes (MBR ou GPT):", initialvalue="MBR")
        if not style:
            return
        label = simpledialog.askstring("Reparticionar", "Rotulo do volume:", initialvalue="MIDIA") or ""
        typed = simpledialog.askstring("CONFIRMACAO FINAL",
                                       f"Todos os dados e particoes de {m.get('Model')} ({self.fmt(m.get('Size') or 0)}) serao APAGADOS.\n"
                                       "Digite APAGAR para continuar:")
        if (typed or "").strip().upper() != "APAGAR":
            return
        self.media_status.set("Apagando e recriando particao...")
        self.media_prog["value"] = 15
        def worker():
            ok, out = wipe_and_partition(int(m["Number"]), fs=fs, label=label, partition_style=style)
            def ui():
                self.media_prog["value"] = 100 if ok else 0
                self.media_status.set("Midia reparticionada com sucesso." if ok else f"Falha: {out[-500:]}")
                refresh_volumes()
                self._load_media()
            self.after(0, ui)
        threading.Thread(target=worker, daemon=True).start()

    def _media_write_iso(self):
        m = self._selected_media()
        if not m or not self._ensure_admin("Gravar ISO em USB"):
            return
        if m.get("IsBoot") or m.get("IsSystem"):
            messagebox.showerror("BLOQUEADO", "Esta midia contem o Windows em execucao.")
            return
        iso = filedialog.askopenfilename(title="Escolha a ISO ou imagem para gravar",
                                         filetypes=[("Imagens", "*.iso *.img *.raw *.bin"), ("Todos", "*.*")])
        if not iso:
            return
        typed = simpledialog.askstring("CONFIRMACAO FINAL",
                                       f"Gravar {os.path.basename(iso)} em {m.get('Model')}?\n"
                                       "Todas as particoes e dados da midia serao APAGADOS.\nDigite APAGAR para continuar:")
        if (typed or "").strip().upper() != "APAGAR":
            return
        self._iso_cancel = threading.Event()
        self.media_prog["value"] = 0
        self.media_status.set("Gravando imagem na midia...")
        def worker():
            ok, msg = write_iso_to_media(iso, int(m["Number"]),
                                         progress_cb=lambda pct, txt: self.after(0, lambda: (self.media_prog.__setitem__("value", pct), self.media_status.set(txt))),
                                         cancel=self._iso_cancel)
            def ui():
                self.media_status.set(msg)
                if ok:
                    self.media_prog["value"] = 100
                self._load_media()
            self.after(0, ui)
        threading.Thread(target=worker, daemon=True).start()

    def _media_eject(self):
        m = self._selected_media()
        if not m:
            return
        letter = self._media_letter(m)
        if not letter:
            messagebox.showerror("Erro", "Nao ha volume montado para ejetar.")
            return
        if not messagebox.askyesno("Ejetar", f"Ejetar {letter}: com seguranca?\nFeche arquivos abertos na midia antes."):
            return
        ok, msg = eject_media(letter)
        self.media_status.set(msg)
        if not ok:
            messagebox.showerror("Ejetar", msg)
        self._load_media()

    def _media_write_protect(self):
        m = self._selected_media()
        if not m or not self._ensure_admin("Protecao contra escrita"):
            return
        locked = not bool(m.get("IsReadOnly"))
        if locked and not messagebox.askyesno("Protecao contra escrita", f"Tornar {m.get('Model')} somente leitura?"):
            return
        ok, msg = set_write_protection(int(m["Number"]), locked)
        self.media_status.set("Protecao ativada." if ok and locked else ("Protecao removida." if ok else f"Falha: {msg}"))
        self._load_media()

    def _media_space(self):
        m = self._selected_media()
        if not m:
            return
        letter = self._media_letter(m)
        if not letter:
            messagebox.showerror("Erro", "A midia nao tem volume com letra.")
            return
        self.media_status.set(f"Analisando espaco de {letter}:...")
        def worker():
            try:
                rep = media_space_report(letter)
                def ui():
                    if not rep:
                        self.media_status.set("Nao foi possivel analisar o espaco.")
                        return
                    lines = [f"Midia {rep['root']}: {rep['files']} arquivos, {self.fmt(rep['total'])}",
                             "", "Maiores pastas:"]
                    for t in rep["top"]:
                        lines.append(f"  {self.fmt(t['size']):>12}  {t['name']}  ({t['files']} arquivos)")
                    self.media_text.delete("1.0", "end")
                    self.media_text.insert("1.0", "\n".join(lines))
                    self.media_status.set("Analise de espaco concluida.")
                self.after(0, ui)
            except Exception as e:
                self.after(0, lambda err=e: self.media_status.set(f"Erro: {err}"))
        threading.Thread(target=worker, daemon=True).start()

    # ===== CONTEXT MENU & ABOUT =====
    def _bind_context_menu(self, tree, path_col, allow_drill=False):
        menu = tk.Menu(tree, tearoff=0)
        def get_sel_path():
            sel = tree.selection()
            if not sel:
                return None
            vals = tree.item(sel[0], "values")
            return vals[path_col] if len(vals) > path_col else None
        menu.add_command(label="Abrir no Windows Explorer", command=lambda: get_sel_path() and os.path.exists(get_sel_path()) and subprocess.Popen(["explorer", "/select,", os.path.normpath(get_sel_path())]))
        menu.add_command(label="Copiar caminho", command=lambda: get_sel_path() and (self.clipboard_clear(), self.clipboard_append(get_sel_path())))
        if allow_drill:
            menu.add_command(label="Analisar esta subpasta", command=lambda: self._on_space_double_click(None))
        menu.add_separator()
        def trash_item():
            p = get_sel_path()
            if p and os.path.exists(p) and messagebox.askyesno("Confirmar", f"Enviar para a Lixeira?\n{p}"):
                send2trash(p)
                tree.delete(tree.selection()[0])
        menu.add_command(label="Enviar para Lixeira", command=trash_item)
        tree.bind("<Button-3>", lambda e: tree.identify_row(e.y) and (tree.selection_set(tree.identify_row(e.y)), menu.tk_popup(e.x_root, e.y_root)))

    def _show_about(self):
        messagebox.showinfo("Sobre", f"{APP_NAME}\nVersao: {VERSION}\nData de compilacao: {BUILD_DATE}\nAutor: {AUTHOR}")


if __name__ == "__main__":
    app = DiskManagerApp()
    app.mainloop()
