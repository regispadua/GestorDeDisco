# -*- coding: utf-8 -*-
"""Gestor de Disco v6.0 - Suite completa estilo Pro para Windows 11."""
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
    write_iso_to_media, media_space_report, refresh_volumes, secure_erase_disk,
)
from disk_timemachine import (
    list_snapshots, create_snapshot, delete_snapshot, mount_snapshot,
    unmount_snapshot, mount_point_for, restore_file, create_restore_point,
    list_restore_points,
)
from disk_mft import (
    build_index as build_mft_index, index_status, search_index, parse_query,
)
from disk_monitor import Monitor, diagnose, quick_diagnosis
from disk_backup import (
    backup as run_backup, verify as verify_backup, restore as restore_backup,
    list_files as list_backup_files, last_backup_info, load_manifest,
)
from disk_photos import scan_photos
from disk_report import gather_passport, write_pdf, write_html, assess_disk
from disk_updater import (
    check_latest, download_asset, expected_sha256, find_asset, sha256_file, is_newer,
)

SMART_GUIDE = """Guia Rápido de Atributos SMART / NVMe:
- 05 (Reallocated Sectors Count): Setores defeituosos já substituídos. Ideal: 0.
- 09 (Power-On Hours): Total de horas ligado.
- BB (Reported Uncorrectable Errors): Erros não corrigiveis por ECC. Ideal: 0.
- C5 (Current Pending Sector Count): Setores instaveis aguardando remapeamento. Alerta se > 0.
- C6 (Offline Uncorrectable): Setores irrecuperaveis. Alerta se > 0.
- C2 / BE (Temperature / Airflow): Temperatura em Celsius. Ideal: HDD < 45 C, NVMe < 65 C.
- NVMe Percentage Used: Desgaste da memória flash (0% = novo, 100% = fim da vida util).
- NVMe Available Spare: Reserva de blocos sobressalentes (ideal: 100%).
- NVMe Media and Data Integrity Errors: Erros de integridade na mídia. Ideal: 0.
"""


class DiskManagerApp(tk.Tk):
    def __init__(self):
        super().__init__()
        admin_tag = " [Administrador]" if is_admin() else " [Usuário Padrão]"
        self.title(f"{APP_NAME} v{VERSION}{admin_tag}")
        self.geometry("1280x840")
        self.minsize(1040, 680)

        self._init_state()
        self._build_menus()
        self._build_top_banner()
        self._build_shell()

        self.dashboard_tab = ttk.Frame(self.nb)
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
        self.timemachine_tab = ttk.Frame(self.nb)
        self.search_tab = ttk.Frame(self.nb)
        self.monitor_tab = ttk.Frame(self.nb)
        self.backup_tab = ttk.Frame(self.nb)
        self.photos_tab = ttk.Frame(self.nb)

        self.nb.add(self.dashboard_tab, text="Visão Geral")
        self.nb.add(self.space_tab, text="Espaço")
        self.nb.add(self.health_tab, text="Saúde SMART")
        self.nb.add(self.part_tab, text="Partições & Conversões")
        self.nb.add(self.dup_tab, text="Duplicatas")
        self.nb.add(self.clean_tab, text="Limpeza")
        self.nb.add(self.bench_tab, text="Benchmark & Superfície")
        self.nb.add(self.clone_tab, text="Clonagem & Backup VHDX")
        self.nb.add(self.bit_tab, text="Criptografia (BitLocker)")
        self.nb.add(self.sec_tab, text="Segurança & VSS")
        self.nb.add(self.fs_tab, text="FS Linux & macOS")
        self.nb.add(self.media_tab, text="Mídias Removíveis")
        self.nb.add(self.timemachine_tab, text="Time Machine (VSS)")
        self.nb.add(self.search_tab, text="Busca Instantânea")
        self.nb.add(self.monitor_tab, text="Monitor ao Vivo")
        self.nb.add(self.backup_tab, text="Backup Verificado")
        self.nb.add(self.photos_tab, text="Fotos Semelhantes")

        self._build_dashboard()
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
        self._build_timemachine()
        self._build_search()
        self._build_monitor()
        self._build_backup()
        self._build_photos()
        self._build_sidebar()
        self._apply_theme()
        self._show_tab(self.dashboard_tab, "Visão Geral")
        self.after(600, self._load_dashboard)
        self.after(1600, self._init_tray)
        self.bind_all("<Control-k>", self._palette_event)
        self.protocol("WM_DELETE_WINDOW", self._on_close)

    def _init_state(self):
        self.style = ttk.Style(self)
        try:
            self.style.theme_use("clam")
        except Exception:
            pass
        self.dark_mode = False
        self.binary_units = True
        self.temp_alert_hdd = 50
        self.temp_alert_ssd = 68
        self.monitor_active = False
        self.nav_buttons = {}
        self._active_tab = None
        self._dash_busy = False
        self._monitor = Monitor()
        self._monitor_running = False
        self._monitor_job = None
        self._mon_busy = False
        self._tm_snapshots = []
        self._tm_mounts = {}
        self._search_cancel = None
        self._search_busy = False
        self._backup_cancel = None
        self._backup_busy = False
        self._photo_cancel = None
        self._photo_busy = False
        self._photos_groups = []
        self._photo_thumbs = []
        self._tray_icon = None
        self._palette = None
        self._closing = False
        self._settings = self._load_settings()

    def _build_shell(self):
        self.shell = ttk.Frame(self)
        self.shell.pack(fill="both", expand=True, padx=6, pady=(0, 6))
        self.sidebar = tk.Frame(self.shell, width=214, bg="#0f172a")
        self.sidebar.pack(side="left", fill="y")
        self.sidebar.pack_propagate(False)
        self.style.layout("Hidden.TNotebook.Tab", [])
        self.style.configure("Hidden.TNotebook", tabmargins=0, borderwidth=0)
        self.nb = ttk.Notebook(self.shell, style="Hidden.TNotebook")
        self.nb.pack(side="left", fill="both", expand=True)

    def _build_sidebar(self):
        bg = "#0f172a"
        fg = "#cbd5e1"
        header = tk.Frame(self.sidebar, bg=bg)
        header.pack(fill="x", padx=12, pady=(14, 8))
        tk.Label(header, text="GESTOR", bg=bg, fg="#ffffff",
                 font=("Segoe UI", 15, "bold"), anchor="w").pack(fill="x")
        tk.Label(header, text=f"DE DISCO  v{VERSION}", bg=bg, fg="#60a5fa",
                 font=("Segoe UI", 9, "bold"), anchor="w").pack(fill="x")
        groups = [
            ("PRINCIPAL", [(self.dashboard_tab, "Visão Geral")]),
            ("ARMAZENAMENTO", [
                (self.space_tab, "Espaço em Disco"),
                (self.dup_tab, "Duplicatas"),
                (self.clean_tab, "Limpeza"),
                (self.photos_tab, "Fotos Semelhantes"),
            ]),
            ("SAÚDE & DESEMPENHO", [
                (self.health_tab, "Saúde SMART"),
                (self.monitor_tab, "Monitor ao Vivo"),
                (self.bench_tab, "Benchmark & Superfície"),
            ]),
            ("PARTIÇÕES & MÍDIA", [
                (self.part_tab, "Partições & Conversões"),
                (self.fs_tab, "FS Linux & macOS"),
                (self.media_tab, "Mídias Removíveis"),
            ]),
            ("PROTEÇÃO & RECUPERAÇÃO", [
                (self.clone_tab, "Clonagem & Backup"),
                (self.timemachine_tab, "Time Machine (VSS)"),
                (self.backup_tab, "Backup Verificado"),
                (self.bit_tab, "BitLocker"),
                (self.sec_tab, "Segurança & Sanitize"),
            ]),
            ("FERRAMENTAS", [(self.search_tab, "Busca Instantânea")]),
        ]
        for title, items in groups:
            tk.Label(self.sidebar, text=title, bg=bg, fg="#64748b",
                     font=("Segoe UI", 7, "bold"), anchor="w").pack(fill="x", padx=14, pady=(8, 2))
            for tab, label in items:
                btn = tk.Button(
                    self.sidebar, text="  " + label, anchor="w", bd=0, relief="flat",
                    bg=bg, fg=fg, activebackground="#1e293b", activeforeground="#ffffff",
                    font=("Segoe UI", 9), cursor="hand2", padx=10, pady=4,
                    command=lambda t=tab, l=label: self._show_tab(t, l),
                )
                btn.pack(fill="x", padx=6, pady=0)
                self.nav_buttons[tab] = btn
        footer = tk.Frame(self.sidebar, bg=bg)
        footer.pack(side="bottom", fill="x", padx=12, pady=10)
        tk.Label(footer, text=("Administrador" if is_admin() else "Usuário padrão"),
                 bg=bg, fg="#34d399" if is_admin() else "#fbbf24",
                 font=("Segoe UI", 8, "bold"), anchor="w").pack(fill="x")
        tk.Label(footer, text="Ctrl+K  comandos", bg=bg, fg="#64748b",
                 font=("Segoe UI", 7), anchor="w").pack(fill="x")

    def _show_tab(self, tab, label=None):
        try:
            self.nb.select(tab)
        except Exception:
            return
        self._active_tab = tab
        for t, btn in self.nav_buttons.items():
            selected = (t is tab)
            btn.configure(bg="#2563eb" if selected else "#0f172a",
                          fg="#ffffff" if selected else "#cbd5e1")
        try:
            if tab is self.dashboard_tab:
                self._load_dashboard()
            elif tab is self.monitor_tab:
                self._monitor_start()
            elif tab is self.timemachine_tab:
                self._tm_load()
            elif tab is self.search_tab:
                self._search_status()
            elif tab is self.backup_tab:
                self._backup_refresh()
        except Exception:
            pass

    def _settings_path(self):
        return os.path.join(APP_DATA_DIR, "settings.json")

    def _load_settings(self):
        try:
            with open(self._settings_path(), "r", encoding="utf-8") as f:
                return json.load(f)
        except Exception:
            return {}

    def _save_settings(self):
        try:
            os.makedirs(APP_DATA_DIR, exist_ok=True)
            with open(self._settings_path(), "w", encoding="utf-8") as f:
                json.dump(self._settings, f, ensure_ascii=False, indent=2)
        except Exception:
            pass

    # ===== COMMAND PALETTE =====
    def _palette_event(self, event=None):
        self._open_palette()
        return "break"

    def _palette_commands(self):
        return [
            ("Ir para: Visão Geral", lambda: self._show_tab(self.dashboard_tab)),
            ("Ir para: Espaço em Disco", lambda: self._show_tab(self.space_tab)),
            ("Ir para: Saúde SMART", lambda: self._show_tab(self.health_tab)),
            ("Ir para: Partições", lambda: self._show_tab(self.part_tab)),
            ("Ir para: Mídias Removíveis", lambda: self._show_tab(self.media_tab)),
            ("Ir para: Time Machine (VSS)", lambda: self._show_tab(self.timemachine_tab)),
            ("Ir para: Busca Instantânea", lambda: self._show_tab(self.search_tab)),
            ("Ir para: Monitor ao Vivo", lambda: self._show_tab(self.monitor_tab)),
            ("Ir para: Backup Verificado", lambda: self._show_tab(self.backup_tab)),
            ("Ir para: Fotos Semelhantes", lambda: self._show_tab(self.photos_tab)),
            ("Analisar uma pasta...", self._menu_analyze),
            ("Gerar Disk Passport (PDF/HTML)...", self._generate_passport),
            ("Criar snapshot VSS...", lambda: self._show_tab(self.timemachine_tab)),
            ("Fazer backup agora...", lambda: self._show_tab(self.backup_tab)),
            ("Diagnosticar lentidão", lambda: (self._show_tab(self.monitor_tab), self._monitor_diagnose())),
            ("Verificar atualizações", self._check_updates),
            ("Alternar tema claro/escuro", self._toggle_theme),
            ("Abrir pasta de dados", lambda: os.startfile(APP_DATA_DIR)),
        ]

    def _open_palette(self):
        if self._palette is not None and self._palette.winfo_exists():
            self._palette.lift()
            return
        top = tk.Toplevel(self)
        self._palette = top
        top.title("Comandos - Gestor de Disco")
        top.geometry("640x430+220+140")
        top.transient(self)
        top.configure(bg="#0f172a")
        tk.Label(top, text="Digite um comando ou nome de aba", bg="#0f172a", fg="#cbd5e1",
                 font=("Segoe UI", 9)).pack(anchor="w", padx=12, pady=(12, 4))
        var = tk.StringVar()
        entry = tk.Entry(top, textvariable=var, font=("Segoe UI", 12), bg="#1e293b", fg="#ffffff",
                         insertbackground="#ffffff", relief="flat")
        entry.pack(fill="x", padx=12, pady=(0, 8), ipady=7)
        lb = tk.Listbox(top, bg="#111827", fg="#e5e7eb", selectbackground="#2563eb",
                        selectforeground="#ffffff", font=("Segoe UI", 10), bd=0,
                        highlightthickness=0, activestyle="none")
        lb.pack(fill="both", expand=True, padx=12, pady=(0, 12))
        commands = self._palette_commands()

        def refresh(*_):
            term = var.get().strip().lower()
            lb.delete(0, "end")
            for label, _ in commands:
                if not term or term in label.lower():
                    lb.insert("end", label)
            if lb.size():
                lb.selection_set(0)

        def run(*_):
            sel = lb.curselection()
            if not sel:
                return
            label = lb.get(sel[0])
            top.destroy()
            self._palette = None
            for lab, fn in commands:
                if lab == label:
                    try:
                        fn()
                    except Exception as e:
                        messagebox.showerror("Comando", str(e))
                    break

        var.trace_add("write", refresh)
        entry.bind("<Return>", run)
        entry.bind("<Down>", lambda e: (lb.focus_set(), lb.selection_clear(0, "end"), lb.selection_set(0)))
        lb.bind("<Double-1>", run)
        lb.bind("<Return>", run)
        top.bind("<Escape>", lambda e: (top.destroy(), setattr(self, "_palette", None)))
        refresh()
        entry.focus_set()

    # ===== TRAY / NOTIFICACOES =====
    def _init_tray(self):
        try:
            import pystray
            from PIL import Image, ImageDraw
        except Exception:
            return
        try:
            img = Image.new("RGBA", (64, 64), (15, 23, 42, 255))
            d = ImageDraw.Draw(img)
            d.ellipse((8, 8, 56, 56), outline=(96, 165, 250, 255), width=5)
            d.ellipse((22, 22, 42, 42), fill=(37, 99, 235, 255))
            d.rectangle((29, 6, 35, 20), fill=(96, 165, 250, 255))
            menu = pystray.Menu(
                pystray.MenuItem("Abrir Gestor de Disco", lambda icon, item: self.after(0, self._restore_from_tray), default=True),
                pystray.MenuItem("Verificar atualizações", lambda icon, item: self.after(0, self._check_updates)),
                pystray.MenuItem("Sair", lambda icon, item: self.after(0, self._quit_app)),
            )
            self._tray_icon = pystray.Icon("GestorDeDisco", img, "Gestor de Disco", menu)
            threading.Thread(target=self._tray_icon.run, daemon=True).start()
        except Exception:
            self._tray_icon = None

    def _notify(self, title, message):
        try:
            if self._tray_icon is not None:
                self._tray_icon.notify(message, title)
                return
        except Exception:
            pass

    def _hide_to_tray(self):
        if self._tray_icon is None:
            self._init_tray()
        if self._tray_icon is not None:
            self.withdraw()
            self._notify("Gestor de Disco", "O app continua rodando na bandeja.")
        else:
            self.iconify()

    def _restore_from_tray(self):
        try:
            self.deiconify()
            self.lift()
            self.focus_force()
        except Exception:
            pass

    def _quit_app(self):
        self._closing = True
        try:
            if self._tray_icon is not None:
                self._tray_icon.stop()
        except Exception:
            pass
        try:
            self.destroy()
        except Exception:
            pass

    def _on_close(self):
        self._quit_app()

    def fmt(self, b):
        return fmt_size(b, binary=self.binary_units)

    def _ensure_admin(self, feature_name):
        if is_admin():
            return True
        if messagebox.askyesno(
            "Privilegios de Administrador",
            f"A função '{feature_name}' exige privilegios de Administrador no Windows 11.\n\nDeseja reiniciar como Administrador agora?",
        ):
            if relaunch_as_admin():
                self.destroy()
        return False

    def _build_top_banner(self):
        bar = ttk.Frame(self)
        bar.pack(fill="x", padx=8, pady=(4, 2))
        smart_ok = "Embutido/OK" if find_smartctl() else "Não encontrado (WMI)"
        priv = "Administrador" if is_admin() else "Padrão (algumas funções exigem UAC)"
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
        m_file.add_command(label="Gerar Disk Passport (PDF/HTML)...", command=self._generate_passport)
        m_file.add_separator()
        m_file.add_command(label="Sair", command=self.destroy)
        menubar.add_cascade(label="Arquivo", menu=m_file)

        m_disk = tk.Menu(menubar, tearoff=0)
        m_disk.add_command(label="Atualizar discos e partições", command=self._refresh_all_disks)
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
        m_tools.add_command(label="Limpeza rápida (%TEMP%)", command=self._quick_clean_temp)
        m_tools.add_separator()
        m_tools.add_command(label="Salvar snapshot do scan atual", command=self._save_snapshot)
        m_tools.add_command(label="Comparar com snapshot (Antes x Depois)", command=self._compare_snapshot)
        m_tools.add_separator()
        m_tools.add_command(label="Time Machine (snapshots VSS)...", command=lambda: self._show_tab(self.timemachine_tab))
        m_tools.add_command(label="Backup incremental verificado...", command=lambda: self._show_tab(self.backup_tab))
        m_tools.add_command(label="Fotos semelhantes...", command=lambda: self._show_tab(self.photos_tab))
        m_tools.add_separator()
        m_tools.add_command(label="Minimizar para a bandeja", command=self._hide_to_tray)
        m_tools.add_command(label="Abrir pasta de histórico e dados", command=lambda: os.startfile(APP_DATA_DIR))
        menubar.add_cascade(label="Ferramentas", menu=m_tools)

        m_view = tk.Menu(menubar, tearoff=0)
        m_view.add_command(label="Alternar Tema Claro / Escuro", command=self._toggle_theme)
        m_view.add_command(label="Alternar Unidade (GiB / GB)", command=self._toggle_units)
        menubar.add_cascade(label="Visualizar", menu=m_view)

        m_help = tk.Menu(menubar, tearoff=0)
        m_help.add_command(label="Verificar atualizações...", command=self._check_updates)
        m_help.add_separator()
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
        for name in ("backup_log", "monitor_diag", "search_help"):
            w = getattr(self, name, None)
            if w is not None:
                try:
                    w.configure(bg=entry_bg, fg=fg, insertbackground=fg)
                except Exception:
                    pass
        for name in ("part_canvas", "photo_canvas", "dash_spark"):
            w = getattr(self, name, None)
            if w is not None:
                try:
                    w.configure(bg=entry_bg, highlightbackground=entry_bg)
                except Exception:
                    pass
        if hasattr(self, "_style_dashboard"):
            self._style_dashboard(bg, fg, entry_bg, plot_bg)

        figs = [
            (self.fig, self.ax, self.canvas),
            (self.h_fig, self.h_ax, self.h_canvas),
            (self.surf_fig, self.surf_ax, self.surf_canvas),
        ]
        if hasattr(self, "mon_fig"):
            figs.append((self.mon_fig, self.mon_ax, self.mon_canvas))
        for fig, ax, canvas in figs:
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
        messagebox.showinfo("Otimizar Volume", out or f"Código de saida: {rc}")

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
            values=["Top 15 Pastas", "Tipos de Arquivo (Rosca)", "Partições do Sistema"]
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
            messagebox.showerror("Erro", "Caminho inválido.")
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
                    self.status_var.set("Interrompido pelo usuário.")
                else:
                    self._render_space_node(root_node)
                    self.status_var.set(f"Concluído: {len(children)} itens | {files:,} arquivos | Total: {self.fmt(total)}")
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
                self.ax.set_title("Espaço por pasta (top 15)", color=plot_fg)
        elif mode == "Tipos de Arquivo (Rosca)":
            cats = [(k, v) for k, v in self._scan_categories.items() if v > 0]
            cats.sort(key=lambda x: x[1], reverse=True)
            if cats:
                labels = [f"{k} ({self.fmt(v)})" for k, v in cats]
                vals = [v for _, v in cats]
                wedges, _ = self.ax.pie(vals, startangle=140, wedgeprops=dict(width=0.42))
                self.ax.legend(wedges, labels, loc="lower center", bbox_to_anchor=(0.5, -0.22), fontsize=8)
                self.ax.set_title("Distribuicao por tipo de arquivo", color=plot_fg)
        elif mode == "Partições do Sistema":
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
                self.ax.set_title("Ocupação das partições", color=plot_fg)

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
                f"<body><h2>Relatorio de espaço em disco ({APP_NAME} v{VERSION})</h2>"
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
        ttk.Button(top, text="Histórico (grafico)", command=self._show_history).pack(side="left", padx=4)
        ttk.Button(top, text="Auto-teste Curto", command=lambda: self._run_smart_selftest("short")).pack(side="left", padx=4)

        self.health_status_var = tk.StringVar(value="Pronto.")
        ttk.Label(self.health_tab, textvariable=self.health_status_var).pack(anchor="w", padx=4)

        cols = ("disco", "partições", "modelo", "tipo", "tamanho", "status", "score", "temp", "horas", "serial")
        self.htree = ttk.Treeview(self.health_tab, columns=cols, show="headings", height=7)
        for c, w, t in (
            ("disco", 75, "Disco"), ("partições", 85, "Partições"), ("modelo", 210, "Modelo"),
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
        self.health_status_var.set("Consultando SMART, partições e volumes Windows 11...")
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
            f"Dispositivo: {info['device']}  |  Disk #: {info.get('disk_number')}  |  Tabela: {info.get('style') or 'n/d'}  |  Boot: {'Sim' if info.get('is_boot') else 'Não'}",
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
                    lines.append(f"Partição {letter}: Total {self.fmt(u.total)} | Usado {self.fmt(u.used)} | Livre {self.fmt(u.free)} ({u.percent}%)")
                except Exception as e:
                    lines.append(f"Partição {letter}: erro ({e})")
        else:
            lines.append("Partições mapeadas: nenhuma letra montada encontrada.")

        nv = info.get("nvme") or {}
        if nv:
            lines.append("")
            lines.append("Metricas NVMe:")
            lines.append(f"  Desgaste (Percentage Used): {nv.get('percentage_used', 'n/d')}% (Vida restante: {100 - nv.get('percentage_used', 0)}%)")
            lines.append(f"  Reserva disponível: {nv.get('available_spare', 'n/d')}% (Mínimo: {nv.get('available_spare_threshold', 'n/d')}%)")
            duw = nv.get("data_units_written")
            if isinstance(duw, int):
                lines.append(f"  Total gravado (TBW): {self.fmt(duw * 512000)}")
            lines.append(f"  Erros de mídia: {nv.get('media_errors', 0)} | Desligamentos inseguros: {nv.get('unsafe_shutdowns', 0)}")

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
                labels.append(f"Espaço Livre ({info['letters'][0]})")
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
            messagebox.showinfo("Info", "Sem histórico para este disco.")
            return

        win = tk.Toplevel(self)
        win.title(f"Histórico de Saude - {dev}")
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
            messagebox.showinfo("Info", "Selecione um disco na aba Saúde SMART.")
            return
        dev = self._health_data[self.htree.index(sel[0])]["device"]
        smartctl = find_smartctl()
        if not smartctl or not dev.startswith("/dev/"):
            messagebox.showerror("Erro", "smartctl não disponível para este dispositivo.")
            return
        if not messagebox.askyesno("Confirmar", f"Iniciar auto-teste '{mode}' em {dev}?"):
            return
        out = subprocess.run([smartctl, "-t", mode, dev], capture_output=True, text=True, timeout=20, creationflags=NO_WIN)
        messagebox.showinfo("Auto-teste SMART", out.stdout or out.stderr or "Comando enviado.")

    def _show_raw_json(self):
        sel = self.htree.selection()
        if not sel:
            messagebox.showinfo("Info", "Selecione um disco na aba Saúde SMART.")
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
        ttk.Button(top, text="Atualizar Partições", command=self._load_partitions).pack(side="left")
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
                    self.part_status.set(f"{len(parts)} partição(oes) carregada(s).")
                self.after(0, ui)
            except Exception as e:
                self.after(0, lambda err=e: self.part_status.set(f"Erro: {err}"))
        threading.Thread(target=worker, daemon=True).start()

    def _selected_part(self):
        sel = self.ptree.selection()
        if not sel:
            messagebox.showinfo("Info", "Selecione uma partição na tabela.")
            return None
        return self._parts_data[self.ptree.index(sel[0])]

    def _mbr2gpt(self, convert):
        p = self._selected_part()
        if not p or not self._ensure_admin("Conversão MBR -> GPT"):
            return
        dn = p["DiskNumber"]
        if convert and not messagebox.askyesno("Confirmar MBR -> GPT", f"Converter Disk {dn} de MBR para GPT sem perda de dados?\n(Recomendado validar primeiro e garantir boot UEFI na BIOS.)"):
            return
        rc, out = validate_or_convert_mbr2gpt(dn, convert=convert)
        messagebox.showinfo("MBR2GPT", out or f"Código: {rc}")
        self._load_partitions()

    def _fat32_to_ntfs(self):
        p = self._selected_part()
        if not p or not self._ensure_admin("Converter FAT32 -> NTFS"):
            return
        dl = p.get("DriveLetter")
        if not dl:
            messagebox.showerror("Erro", "Selecione uma partição com letra de unidade.")
            return
        if not messagebox.askyesno("Confirmar", f"Converter volume {dl}: para NTFS sem formatar?"):
            return
        rc, out = convert_fat32_to_ntfs(dl)
        messagebox.showinfo("FAT32 -> NTFS", out or f"Código: {rc}")
        self._load_partitions()

    def _resize_part_ui(self):
        p = self._selected_part()
        if not p or not self._ensure_admin("Redimensionar Partição"):
            return
        try:
            lim = get_partition_supported_size(p["DiskNumber"], p["PartitionNumber"])
            min_gb = lim["SizeMin"] / (1024 ** 3)
            max_gb = lim["SizeMax"] / (1024 ** 3)
            cur_gb = p["Size"] / (1024 ** 3)
        except Exception as e:
            messagebox.showerror("Erro", f"Não foi possível consultar limites: {e}")
            return
        new_gb = simpledialog.askfloat(
            "Redimensionar Partição",
            f"Novo tamanho em GiB (atual: {cur_gb:.2f} GiB)\nMinimo: {min_gb:.2f} GiB | Máximo: {max_gb:.2f} GiB",
            initialvalue=round(cur_gb, 2), minvalue=min_gb, maxvalue=max_gb,
        )
        if new_gb is None:
            return
        rc, out = resize_partition(p["DiskNumber"], p["PartitionNumber"], int(new_gb * (1024 ** 3)))
        messagebox.showinfo("Redimensionar", out or ("Concluído!" if rc == 0 else f"Erro {rc}"))
        self._load_partitions()

    def _format_part_ui(self):
        p = self._selected_part()
        if not p or not self._ensure_admin("Formatar Volume"):
            return
        dl = p.get("DriveLetter")
        if not dl:
            messagebox.showerror("Erro", "Selecione uma partição com letra de unidade.")
            return
        if dl.upper() == "C" or p.get("IsBoot"):
            messagebox.showerror("Bloqueado por Segurança", "Não e permitido formatar o volume do Windows (C:).")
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
            messagebox.showerror("Erro", "Caminho inválido.")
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
            messagebox.showerror("Erro", "Caminho inválido.")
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
        if not messagebox.askyesno("Limpeza rápida", f"Enviar arquivos temporarios de\n{temp_dir}\npara a Lixeira?"):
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

        s_box = ttk.LabelFrame(frm, text="Teste de Superfície (Leitura não-destrutiva de setores - requer Admin)", padding=8)
        s_box.pack(fill="both", expand=True)
        srow = ttk.Frame(s_box)
        srow.pack(fill="x")
        ttk.Label(srow, text="Disco:").pack(side="left")
        self.surf_disk_var = tk.StringVar()
        self.surf_combo = ttk.Combobox(srow, textvariable=self.surf_disk_var, state="readonly", width=48)
        self.surf_combo.pack(side="left", padx=4)
        ttk.Button(srow, text="Iniciar Teste de Superfície", command=self._start_surface).pack(side="left", padx=4)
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
        if not self._ensure_admin("Teste de Superfície") or not self.surf_disk_var.get():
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
        m_box = ttk.LabelFrame(frm, text="Cópia Inteligente / Espelhamento (somente arquivos usados, permite SSD menor)", padding=8)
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
        self.clone_status = tk.StringVar(value="Pronto. Trava de segurança: o disco de boot do Windows nunca pode ser sobrescrito.")
        ttk.Label(frm, textvariable=self.clone_status).pack(anchor="w")
        ttk.Button(frm, text="Parar Operação Atual", command=lambda: getattr(self, "_clone_cancel", None) and self._clone_cancel.set()).pack(anchor="w", pady=4)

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
            messagebox.showinfo("Info", "Preencha Origem e Destino na seção 'Cópia Inteligente' abaixo para agendar.")
            return
        hhmm = simpledialog.askstring("Agendar Backup", "Horario diario (HH:MM):", initialvalue="02:00")
        if not hhmm:
            return
        rc, out = schedule_backup_task("GestorDeDisco_Backup", s, d, schedule="DAILY", time_str=hhmm)
        messagebox.showinfo("Agendador de Tarefas", out or f"Código: {rc}")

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
            messagebox.showerror("Bloqueado", "O destino contém o Windows/Boot. Clonagem bloqueada.")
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
                self.after(0, lambda: self.clone_status.set(f"Clonagem {'concluída' if ok else 'interrompida'} ({self.fmt(copied)})."))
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
            self.after(0, lambda: self.clone_status.set(f"Cópia finalizada (código {rc})."))
        threading.Thread(target=worker, daemon=True).start()

    # ===== 8. CRIPTOGRAFIA (BITLOCKER) =====
    def _build_bitlocker(self):
        top = ttk.Frame(self.bit_tab)
        top.pack(fill="x", padx=4, pady=4)
        ttk.Button(top, text="Analisar Criptografia (BitLocker)", command=self._load_bitlocker).pack(side="left")
        ttk.Button(top, text="Ver Protetores / Chave", command=self._show_bitlocker_protectors).pack(side="left", padx=4)
        ttk.Button(top, text="Suspender Proteção", command=lambda: self._bitlocker_toggle_suspend(True)).pack(side="left", padx=4)
        ttk.Button(top, text="Retomar Proteção", command=lambda: self._bitlocker_toggle_suspend(False)).pack(side="left", padx=2)
        ttk.Button(top, text="Descriptografar Disco (BitLocker OFF)", command=self._decrypt_bitlocker).pack(side="left", padx=8)

        self.bit_status = tk.StringVar(value="Clique em 'Analisar Criptografia (BitLocker)' (requer Administrador).")
        ttk.Label(self.bit_tab, textvariable=self.bit_status).pack(anchor="w", padx=4)

        cols = ("mount", "tipo", "status", "pct", "metodo", "proteção", "bloqueio", "protetores")
        self.bit_tree = ttk.Treeview(self.bit_tab, columns=cols, show="headings", height=7)
        for c, w, t in (
            ("mount", 70, "Volume"), ("tipo", 110, "Tipo"), ("status", 200, "Status Conversão"),
            ("pct", 70, "% Cript."), ("metodo", 130, "Algoritmo"), ("proteção", 100, "Proteção"),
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

        w_box = ttk.LabelFrame(frm, text="Limpeza Segura de Espaço Livre (Secure Wipe - não apaga arquivos existentes)", padding=8)
        w_box.pack(fill="x", pady=(0, 8))
        rw = ttk.Frame(w_box)
        rw.pack(fill="x")
        ttk.Label(rw, text="Unidade:").pack(side="left")
        self.wipe_drive = tk.StringVar(value="D:\\")
        ttk.Entry(rw, textvariable=self.wipe_drive, width=14).pack(side="left", padx=4)
        ttk.Label(rw, text="Passadas:").pack(side="left", padx=(6, 2))
        self.wipe_passes = tk.StringVar(value="1 (Zeros)")
        ttk.Combobox(rw, textvariable=self.wipe_passes, state="readonly", width=16, values=["1 (Zeros)", "3 (DoD Aleatorio)"]).pack(side="left")
        ttk.Button(rw, text="Limpar Espaço Livre", command=self._start_wipe).pack(side="left", padx=6)
        ttk.Button(rw, text="Parar", command=lambda: getattr(self, "_wipe_cancel", None) and self._wipe_cancel.set()).pack(side="left")
        ttk.Button(rw, text="Destruir Arquivo (Shredder)...", command=self._shred_file_ui).pack(side="left", padx=12)

        self.wipe_prog = ttk.Progressbar(w_box, mode="determinate", maximum=100)
        self.wipe_prog.pack(fill="x", pady=4)
        self.wipe_status = tk.StringVar(value="Pronto. Sobrescreve apenas blocos livres para impedir recuperação de arquivos já apagados.")
        ttk.Label(w_box, textvariable=self.wipe_status).pack(anchor="w")

        v_box = ttk.LabelFrame(frm, text="Recuperação: Cópias de Sombra do Windows (VSS / Versões Anteriores - requer Admin)", padding=8)
        v_box.pack(fill="both", expand=True)
        ttk.Button(v_box, text="Listar Pontos de Restauração / Shadow Copies", command=self._load_vss).pack(anchor="w", pady=(0, 4))
        self.vss_text = tk.Text(v_box, wrap="word")
        self.vss_text.pack(fill="both", expand=True)

    def _start_wipe(self):
        dr = self.wipe_drive.get().strip()
        if not dr or not os.path.exists(dr):
            messagebox.showerror("Erro", "Unidade inválida.")
            return
        passes = 3 if self.wipe_passes.get().startswith("3") else 1
        if not messagebox.askyesno("Confirmar Secure Wipe", f"Sobrescrever o espaço livre de {dr} ({passes} passada(s))?\nArquivos existentes NAO serao apagados."):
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
            messagebox.showinfo("Concluído", "Arquivo destruido com segurança.")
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
        ttk.Button(top, text="Analisar discos e partições", command=self._load_filesystems).pack(side="left")
        ttk.Button(top, text="Abrir imagem (.img / .iso)...", command=self._open_image_probe).pack(side="left", padx=6)
        ttk.Button(top, text="Navegar / Extrair (ext2/3/4)", command=self._browse_selected_fs).pack(side="left")
        ttk.Label(top, text="Leitura direta dos superblocos: ext2/3/4, Btrfs, XFS, F2FS, LUKS, APFS, HFS+, ISO, swap",
                  foreground="#666").pack(side="left", padx=12)

        self.fs_status = tk.StringVar(value="Pronto. Use Administrador para ler partições sem letra (Linux/macOS).")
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
            "Dica: partições Linux aparecem sem letra no Windows. O app identifica o tipo pelo superbloco "
            "e, para ext2/ext3/ext4, permite abrir pastas e extrair arquivos sem driver ou WSL. "
            "Volumes LUKS/FileVault sao identificados como criptografados (a senha não e pedida)."
        )
        ttk.Label(frm, text=info, wraplength=1100, foreground="#555").pack(anchor="w")

    def _load_filesystems(self):
        if not self._ensure_admin("Analisar sistemas de arquivos de outros SO"):
            return
        self.fs_status.set("Lendo superblocos de todas as partições...")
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
        self.fs_status.set(f"{len(parts)} partição(oes) analisada(s); {known} com sistema reconhecido.")

    def _selected_fs(self):
        sel = self.fstree.selection()
        if not sel:
            messagebox.showinfo("Info", "Selecione uma partição na tabela.")
            return None
        return self._fs_data[self.fstree.index(sel[0])]

    def _browse_selected_fs(self):
        p = self._selected_fs()
        if not p:
            return
        if (p.get("fs") or "") not in (FS_EXT2, FS_EXT3, FS_EXT4):
            messagebox.showinfo("Navegador ext", f"Esta partição e {p.get('fs')}.\nO navegador interno le ext2/ext3/ext4 (ou imagens .img).")
            return
        if not p.get("Offset"):
            messagebox.showerror("Erro", "Offset da partição indisponível.")
            return
        dev = f"\\\\.\\PhysicalDrive{int(p['DiskNumber'])}"
        self._open_ext_browser(dev, int(p["Offset"]),
                               f"{p.get('label') or 'ext'} - Disco {p.get('DiskNumber')} Partição {p.get('PartitionNumber')}")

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
                            f"Criptografado: {'Sim' if info.get('encrypted') else 'Não'}\n"
                            f"Detalhes: {info.get('detail') or '-'}\nRecursos: {', '.join(info.get('features') or []) or '-'}")
                    self.fs_status.set(f"Imagem: {os.path.basename(path)} - {info.get('fs')}")
                    messagebox.showinfo("Analise da imagem", desc)
                    if (info.get("fs") or "") in (FS_EXT2, FS_EXT3, FS_EXT4):
                        self._open_ext_browser(path, 0, f"Imagem {os.path.basename(path)}")
                self.after(0, ui)
            except Exception as e:
                self.after(0, lambda err=e: messagebox.showerror("Erro", f"Não foi possível analisar a imagem:\n{err}"))
        threading.Thread(target=worker, daemon=True).start()

    def _open_ext_browser(self, path, offset, title):
        try:
            vol, src = open_ext(path, offset)
        except Exception as e:
            messagebox.showerror("Erro", f"Não foi possível abrir o volume ext:\n{e}")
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
        ttk.Button(row1, text="Atualizar mídias", command=self._load_media).pack(side="left")
        ttk.Button(row1, text="Detalhes / Saude (SMART)", command=self._media_details).pack(side="left", padx=4)
        ttk.Button(row1, text="Teste de velocidade", command=self._media_speed).pack(side="left", padx=2)
        ttk.Button(row1, text="Verificar superfície (Admin)", command=self._media_surface).pack(side="left", padx=4)
        ttk.Button(row1, text="Verificar sistema de arquivos (chkdsk)", command=self._media_check).pack(side="left")

        row2 = ttk.Frame(frm)
        row2.pack(fill="x", pady=2)
        ttk.Button(row2, text="Formatar volume...", command=self._media_format).pack(side="left")
        ttk.Button(row2, text="Apagar e reparticionar...", command=self._media_prepare).pack(side="left", padx=4)
        ttk.Button(row2, text="Apagamento seguro (sanitize)...", command=self._media_secure_erase).pack(side="left")
        ttk.Button(row2, text="Gravar ISO (criar USB bootavel)...", command=self._media_write_iso).pack(side="left", padx=4)
        ttk.Button(row2, text="Ejetar com segurança", command=self._media_eject).pack(side="left", padx=4)
        ttk.Button(row2, text="Proteger / Desproteger escrita", command=self._media_write_protect).pack(side="left")
        ttk.Button(row2, text="Analisar espaço da mídia", command=self._media_space).pack(side="left", padx=4)

        self.media_status = tk.StringVar(value="Conecte um pendrive ou cartão SD e clique em Atualizar mídias.")
        ttk.Label(frm, textvariable=self.media_status).pack(anchor="w", pady=(2, 2))

        cols = ("disk", "modelo", "barramento", "tipo", "capacidade", "letras", "fs", "livre", "proteção", "saude")
        self.mtree = ttk.Treeview(frm, columns=cols, show="headings", height=8)
        for c, w, t in (
            ("disk", 50, "Disco"), ("modelo", 220, "Modelo"), ("barramento", 90, "Conexão"),
            ("tipo", 100, "Tipo"), ("capacidade", 100, "Capacidade"), ("letras", 80, "Letras"),
            ("fs", 110, "Sistema"), ("livre", 100, "Livre"), ("proteção", 80, "Escrita"),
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
        self.media_status.set("Procurando mídias removíveis...")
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
                            m.get("MediaType") or "Removível", self.fmt(m.get("Size") or 0),
                            letters, fs, self.fmt(free) if free else "-",
                            "Somente leitura" if m.get("IsReadOnly") else "Livre",
                            m.get("Health") or "-",
                        ))
                    if items:
                        self.media_status.set(f"{len(items)} mídia(s) removível(is) detectada(s).")
                    else:
                        self.media_status.set("Nenhuma mídia removível detectada. Conecte um pendrive ou cartão SD.")
                self.after(0, ui)
            except Exception as e:
                self.after(0, lambda err=e: self.media_status.set(f"Erro: {err}"))
        threading.Thread(target=worker, daemon=True).start()

    def _selected_media(self):
        sel = self.mtree.selection()
        if not sel:
            messagebox.showinfo("Info", "Selecione uma mídia na tabela.")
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
            f"Numero do disco: {m.get('Number')}   Conexão: {m.get('BusType')}   Tipo: {m.get('MediaType') or '-'}",
            f"Serial: {m.get('Serial') or '-'}   Tabela: {m.get('PartitionStyle') or '-'}",
            f"Capacidade: {self.fmt(m.get('Size') or 0)}   Saude: {m.get('Health') or '-'}   Estado: {m.get('Operational') or '-'}",
            f"Proteção contra escrita: {'ATIVA (somente leitura)' if m.get('IsReadOnly') else 'desativada'}",
            "",
            "Partições:",
        ]
        for p in m.get("Partitions") or []:
            lines.append(
                f"  #{p.get('PartitionNumber')}  {p.get('DriveLetter') or '-'}:  "
                f"{p.get('FileSystem') or '-'}  {p.get('Label') or ''}  "
                f"{self.fmt(p.get('Size') or 0)}  livre {self.fmt(p.get('Free') or 0)}"
            )
        if not (m.get("Partitions") or []):
            lines.append("  (sem partições / mídia virgem)")
        self.media_text.delete("1.0", "end")
        self.media_text.insert("1.0", "\n".join(lines))

    def _media_details(self):
        m = self._selected_media()
        if not m:
            return
        self.media_status.set("Lendo SMART e detalhes da mídia...")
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
                        f"Serial: {d.get('Serial') or '-'}   Conexão: {d.get('BusType')}",
                        f"Capacidade: {self.fmt(d.get('Size') or 0)}   Alocado: {self.fmt(d.get('allocated') or 0)}   "
                        f"Não alocado: {self.fmt(d.get('unallocated') or 0)}",
                        f"Saude informada pelo Windows: {d.get('Health') or '-'}",
                        "",
                        "Diagnóstico SMART:",
                    ]
                    if s:
                        lines += [
                            f"  Modelo interno: {s.get('model') or '-'}   Firmware: {s.get('firmware') or '-'}",
                            f"  Temperatura: {s.get('temperature') if s.get('temperature') is not None else 'n/d'} C",
                            f"  Horas ligado: {s.get('hours') if s.get('hours') is not None else 'n/d'}",
                            f"  Saúde SMART: {'APROVADO' if s.get('health') else ('FALHOU' if s.get('health') is False else 'n/d')}",
                            f"  Score estimado: {s.get('score')}%   Desgaste: {s.get('wear') if s.get('wear') is not None else 'n/d'}%",
                        ]
                        if s.get("messages"):
                            lines += ["  " + msg for msg in s["messages"]]
                    else:
                        lines.append(f"  {d.get('smart_message') or 'SMART não disponível (comum em pendrives e cartões).'}")
                    lines += ["", "Dica: para testar o desempenho real use 'Teste de velocidade'; para setores use 'Verificar superfície'."]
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
            messagebox.showerror("Erro", "A mídia não tem volume com letra. Formate-a primeiro.")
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
                    self.media_status.set("Teste de velocidade concluído.")
                self.after(0, ui)
            except Exception as e:
                self.after(0, lambda err=e: self.media_status.set(f"Erro no teste: {err}"))
        threading.Thread(target=worker, daemon=True).start()

    def _media_surface(self):
        m = self._selected_media()
        if not m or not self._ensure_admin("Verificar superfície da mídia"):
            return
        dev = f"\\\\.\\PhysicalDrive{int(m['Number'])}"
        self.media_prog["value"] = 0
        self.media_status.set("Verificando superfície (não destrutivo)...")
        def worker():
            try:
                res = run_surface_scan(dev, int(m.get("Size") or 0), num_blocks=200,
                                       progress_cb=lambda pct, blocks: self.after(0, lambda: (self.media_prog.__setitem__("value", pct), self.media_status.set(f"Superfície: {pct}%"))))
                def ui():
                    total = len(res) if res else 0
                    bad = sum(1 for _i, _ms, ok in res if not ok)
                    slow = sum(1 for _i, ms, ok in res if ok and ms > 150)
                    lines = [f"Superfície: {total} blocos testados",
                             f"  Lentos (>150 ms): {slow}",
                             f"  Erros de leitura: {bad}",
                             "",
                             "Resultado: " + ("ATENCAO - possiveis setores defeituosos." if bad or slow > 5 else "mídia saudável.")]
                    self.media_text.delete("1.0", "end")
                    self.media_text.insert("1.0", "\n".join(lines))
                    self.media_status.set("Verificação de superfície concluída.")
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
            messagebox.showerror("Erro", "A mídia não tem volume com letra.")
            return
        self.media_status.set(f"Executando chkdsk {letter}: (somente leitura)...")
        def worker():
            rc, out = check_filesystem(letter, fix=False)
            def ui():
                self.media_text.delete("1.0", "end")
                self.media_text.insert("1.0", out[-8000:])
                self.media_status.set(f"chkdsk concluído (código {rc}).")
            self.after(0, ui)
        threading.Thread(target=worker, daemon=True).start()

    def _media_format(self):
        m = self._selected_media()
        if not m:
            return
        letter = self._media_letter(m)
        if not letter:
            messagebox.showerror("Erro", "A mídia não tem volume com letra. Use 'Apagar e reparticionar'.")
            return
        fs = simpledialog.askstring("Formatar mídia", "Sistema de arquivos (exFAT, NTFS ou FAT32):", initialvalue="exFAT")
        if not fs:
            return
        fs = fs.upper()
        if fs not in ("EXFAT", "NTFS", "FAT32"):
            messagebox.showerror("Erro", "Escolha exFAT, NTFS ou FAT32.")
            return
        label = simpledialog.askstring("Formatar mídia", "Rotulo do volume:", initialvalue=m.get("Model") or "MIDIA") or ""
        if not messagebox.askyesno("ATENCAO - FORMATAR", f"Todos os dados de {letter}: serao APAGADOS.\nFormatar como {fs}?"):
            return
        self.media_status.set(f"Formatando {letter}: como {fs}...")
        self.media_prog["value"] = 20
        def worker():
            ok, out = format_media(letter, fs=fs, label=label)
            def ui():
                self.media_prog["value"] = 100 if ok else 0
                self.media_status.set("Formatação concluída." if ok else f"Falha: {out}")
                if not ok:
                    messagebox.showerror("Formatar", out)
                self._load_media()
            self.after(0, ui)
        threading.Thread(target=worker, daemon=True).start()

    def _media_prepare(self):
        m = self._selected_media()
        if not m:
            return
        if not self._ensure_admin("Apagar e reparticionar mídia"):
            return
        if m.get("IsBoot") or m.get("IsSystem"):
            messagebox.showerror("BLOQUEADO", "Esta mídia contém o Windows em execução.")
            return
        fs = simpledialog.askstring("Reparticionar", "Sistema de arquivos (exFAT, NTFS, FAT32):", initialvalue="exFAT")
        if not fs:
            return
        style = simpledialog.askstring("Reparticionar", "Tabela de partições (MBR ou GPT):", initialvalue="MBR")
        if not style:
            return
        label = simpledialog.askstring("Reparticionar", "Rotulo do volume:", initialvalue="MIDIA") or ""
        typed = simpledialog.askstring("CONFIRMAÇÃO FINAL",
                                       f"Todos os dados e partições de {m.get('Model')} ({self.fmt(m.get('Size') or 0)}) serao APAGADOS.\n"
                                       "Digite APAGAR para continuar:")
        if (typed or "").strip().upper() != "APAGAR":
            return
        self.media_status.set("Apagando e recriando partição...")
        self.media_prog["value"] = 15
        def worker():
            ok, out = wipe_and_partition(int(m["Number"]), fs=fs, label=label, partition_style=style)
            def ui():
                self.media_prog["value"] = 100 if ok else 0
                self.media_status.set("Mídia reparticionada com sucesso." if ok else f"Falha: {out[-500:]}")
                refresh_volumes()
                self._load_media()
            self.after(0, ui)
        threading.Thread(target=worker, daemon=True).start()

    def _media_secure_erase(self):
        m = self._selected_media()
        if not m or not self._ensure_admin("Apagamento seguro da mídia"):
            return
        if m.get("IsBoot") or m.get("IsSystem"):
            messagebox.showerror("BLOQUEADO", "Esta mídia contém o Windows em execução.")
            return
        method = simpledialog.askstring(
            "Apagamento seguro",
            "Método:\n\nzeros  - sobrescreve todos os setores com zero (lento, funciona em qualquer mídia)\n"
            "sanitize - SANITIZE BLOCK/CRYPTO via smartctl (rápido, exige suporte do controlador)\n\n"
            "Digite zeros ou sanitize:",
            initialvalue="zeros",
        )
        if not method:
            return
        method = method.strip().lower()
        if method not in ("zeros", "sanitize"):
            messagebox.showerror("Apagamento seguro", "Método inválido. Use zeros ou sanitize.")
            return
        typed = simpledialog.askstring(
            "CONFIRMAÇÃO FINAL",
            f"Todos os dados de {m.get('Model')} ({self.fmt(m.get('Size') or 0)}) serão destruídos.\n"
            f"Método: {method}\nNão há como desfazer.\n\nDigite APAGAR para continuar:",
        )
        if (typed or "").strip().upper() != "APAGAR":
            return
        self.media_status.set("Executando apagamento seguro...")
        self.media_prog["value"] = 2

        def prog(pct, msg):
            self.after(0, lambda: (self.media_prog.configure(value=pct), self.media_status.set(msg)))

        def worker():
            ok, out = secure_erase_disk(int(m["Number"]), method=method, progress_cb=prog)
            def ui():
                self.media_prog["value"] = 100 if ok else 0
                self.media_status.set("Apagamento seguro concluído." if ok else "Falha no apagamento seguro.")
                self.media_text.delete("1.0", "end")
                self.media_text.insert("1.0", out or "")
                refresh_volumes()
                self._load_media()
            self.after(0, ui)
        threading.Thread(target=worker, daemon=True).start()

    def _media_write_iso(self):
        m = self._selected_media()
        if not m or not self._ensure_admin("Gravar ISO em USB"):
            return
        if m.get("IsBoot") or m.get("IsSystem"):
            messagebox.showerror("BLOQUEADO", "Esta mídia contém o Windows em execução.")
            return
        iso = filedialog.askopenfilename(title="Escolha a ISO ou imagem para gravar",
                                         filetypes=[("Imagens", "*.iso *.img *.raw *.bin"), ("Todos", "*.*")])
        if not iso:
            return
        typed = simpledialog.askstring("CONFIRMAÇÃO FINAL",
                                       f"Gravar {os.path.basename(iso)} em {m.get('Model')}?\n"
                                       "Todas as partições e dados da mídia serao APAGADOS.\nDigite APAGAR para continuar:")
        if (typed or "").strip().upper() != "APAGAR":
            return
        self._iso_cancel = threading.Event()
        self.media_prog["value"] = 0
        self.media_status.set("Gravando imagem na mídia...")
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
            messagebox.showerror("Erro", "Não ha volume montado para ejetar.")
            return
        if not messagebox.askyesno("Ejetar", f"Ejetar {letter}: com segurança?\nFeche arquivos abertos na mídia antes."):
            return
        ok, msg = eject_media(letter)
        self.media_status.set(msg)
        if not ok:
            messagebox.showerror("Ejetar", msg)
        self._load_media()

    def _media_write_protect(self):
        m = self._selected_media()
        if not m or not self._ensure_admin("Proteção contra escrita"):
            return
        locked = not bool(m.get("IsReadOnly"))
        if locked and not messagebox.askyesno("Proteção contra escrita", f"Tornar {m.get('Model')} somente leitura?"):
            return
        ok, msg = set_write_protection(int(m["Number"]), locked)
        self.media_status.set("Proteção ativada." if ok and locked else ("Proteção removida." if ok else f"Falha: {msg}"))
        self._load_media()

    def _media_space(self):
        m = self._selected_media()
        if not m:
            return
        letter = self._media_letter(m)
        if not letter:
            messagebox.showerror("Erro", "A mídia não tem volume com letra.")
            return
        self.media_status.set(f"Analisando espaço de {letter}:...")
        def worker():
            try:
                rep = media_space_report(letter)
                def ui():
                    if not rep:
                        self.media_status.set("Não foi possível analisar o espaço.")
                        return
                    lines = [f"Mídia {rep['root']}: {rep['files']} arquivos, {self.fmt(rep['total'])}",
                             "", "Maiores pastas:"]
                    for t in rep["top"]:
                        lines.append(f"  {self.fmt(t['size']):>12}  {t['name']}  ({t['files']} arquivos)")
                    self.media_text.delete("1.0", "end")
                    self.media_text.insert("1.0", "\n".join(lines))
                    self.media_status.set("Analise de espaço concluída.")
                self.after(0, ui)
            except Exception as e:
                self.after(0, lambda err=e: self.media_status.set(f"Erro: {err}"))
        threading.Thread(target=worker, daemon=True).start()

    # ===== CONTEXT MENU & ABOUT =====
    # ===== 12. DASHBOARD =====
    def _build_dashboard(self):
        frm = ttk.Frame(self.dashboard_tab, padding=10)
        frm.pack(fill="both", expand=True)
        head = ttk.Frame(frm)
        head.pack(fill="x")
        ttk.Label(head, text="Visão geral do sistema", font=("Segoe UI", 18, "bold")).pack(side="left")
        ttk.Button(head, text="Atualizar", command=self._load_dashboard).pack(side="right")
        ttk.Button(head, text="Disk Passport", command=self._generate_passport).pack(side="right", padx=4)
        ttk.Button(head, text="Atualizações", command=self._check_updates).pack(side="right", padx=4)
        self.dash_sub = tk.StringVar(value="Coletando dados...")
        ttk.Label(frm, textvariable=self.dash_sub, foreground="#64748b").pack(anchor="w", pady=(2, 8))

        cards = tk.Frame(frm)
        cards.pack(fill="x")
        specs = [
            ("health", "SAÚDE DO SISTEMA", "-", "-"),
            ("free", "ESPAÇO LIVRE", "-", "-"),
            ("temp", "TEMPERATURA MAX.", "-", "-"),
            ("media", "MÍDIAS REMOVÍVEIS", "-", "-"),
            ("backup", "ÚLTIMO BACKUP", "-", "-"),
            ("alerts", "ALERTAS", "-", "-"),
        ]
        self.dash_cards = {}
        for i, (key, title, val, sub) in enumerate(specs):
            card = tk.Frame(cards, bg="#ffffff", highlightthickness=1, highlightbackground="#e2e8f0")
            card.grid(row=0, column=i, sticky="nsew", padx=4, pady=2)
            cards.grid_columnconfigure(i, weight=1)
            tk.Label(card, text=title, bg="#ffffff", fg="#64748b", font=("Segoe UI", 7, "bold"),
                     anchor="w").pack(fill="x", padx=10, pady=(8, 0))
            vl = tk.Label(card, text=val, bg="#ffffff", fg="#0f172a", font=("Segoe UI", 18, "bold"), anchor="w")
            vl.pack(fill="x", padx=10)
            sl = tk.Label(card, text=sub, bg="#ffffff", fg="#64748b", font=("Segoe UI", 8),
                          anchor="w", wraplength=160, justify="left")
            sl.pack(fill="x", padx=10, pady=(0, 8))
            self.dash_cards[key] = (card, vl, sl)

        mid = ttk.Frame(frm)
        mid.pack(fill="both", expand=True, pady=(8, 4))
        left = ttk.LabelFrame(mid, text="Discos físicos", padding=4)
        left.pack(side="left", fill="both", expand=True)
        cols = ("modelo", "tipo", "capacidade", "saude", "temp", "score", "risco")
        self.dash_tree = ttk.Treeview(left, columns=cols, show="headings", height=7)
        for c, w, t in (("modelo", 230, "Modelo"), ("tipo", 90, "Tipo"), ("capacidade", 90, "Capacidade"),
                        ("saude", 80, "SMART"), ("temp", 60, "Temp."), ("score", 60, "Score"),
                        ("risco", 80, "Risco")):
            self.dash_tree.heading(c, text=t)
            self.dash_tree.column(c, width=w)
        self.dash_tree.pack(fill="both", expand=True)

        right = ttk.LabelFrame(mid, text="Previsão de espaço", padding=8)
        right.pack(side="left", fill="both", padx=(6, 0))
        right.pack_propagate(False)
        right.configure(width=300)
        self.dash_forecast = tk.StringVar(value="Coletando histórico...")
        ttk.Label(right, textvariable=self.dash_forecast, wraplength=270,
                  justify="left").pack(anchor="w")
        self.dash_spark = tk.Canvas(right, height=90, width=280, highlightthickness=0, bg="#ffffff")
        self.dash_spark.pack(fill="x", pady=6)
        self.dash_alerts = tk.StringVar(value="")
        ttk.Label(right, textvariable=self.dash_alerts, wraplength=270, justify="left",
                  foreground="#b42318").pack(anchor="w")

        bottom = ttk.Frame(frm)
        bottom.pack(fill="x", pady=(4, 0))
        for text, cmd in (
            ("Analisar C:", lambda: (self._show_tab(self.space_tab), self._browse_to(self.path_var) if hasattr(self, "path_var") else None, self._start_scan())),
            ("Criar snapshot VSS", lambda: self._show_tab(self.timemachine_tab)),
            ("Backup agora", lambda: self._show_tab(self.backup_tab)),
            ("Busca instantânea", lambda: self._show_tab(self.search_tab)),
            ("Monitor ao vivo", lambda: self._show_tab(self.monitor_tab)),
            ("Fotos semelhantes", lambda: self._show_tab(self.photos_tab)),
        ):
            ttk.Button(bottom, text=text, command=cmd).pack(side="left", padx=3)

    def _style_dashboard(self, bg, fg, entry_bg, plot_bg):
        border = "#334155" if self.dark_mode else "#e2e8f0"
        subfg = "#94a3b8" if self.dark_mode else "#64748b"
        for card, vl, sl in getattr(self, "dash_cards", {}).values():
            card.configure(bg=entry_bg, highlightbackground=border)
            vl.configure(bg=entry_bg, fg=fg)
            sl.configure(bg=entry_bg, fg=subfg)
        if hasattr(self, "dash_spark"):
            self.dash_spark.configure(bg=entry_bg)

    def _space_history_path(self):
        return os.path.join(APP_DATA_DIR, "space_history.json")

    def _space_history_update(self, free, total):
        path = self._space_history_path()
        points = []
        try:
            with open(path, "r", encoding="utf-8") as f:
                points = json.load(f)
        except Exception:
            points = []
        now = datetime.now()
        if not points or (now - datetime.fromisoformat(points[-1]["ts"])).total_seconds() > 3600:
            points.append({"ts": now.isoformat(timespec="seconds"), "free": int(free), "total": int(total)})
        points = points[-720:]
        try:
            os.makedirs(APP_DATA_DIR, exist_ok=True)
            with open(path, "w", encoding="utf-8") as f:
                json.dump(points, f)
        except Exception:
            pass
        return points

    def _forecast(self, points):
        if len(points) < 3:
            return "Coletando histórico. A previsão fica mais precisa após alguns dias de uso."
        try:
            t0 = datetime.fromisoformat(points[0]["ts"])
            xs = [(datetime.fromisoformat(p["ts"]) - t0).total_seconds() / 86400 for p in points]
            ys = [p["free"] for p in points]
            n = len(xs)
            mx = sum(xs) / n
            my = sum(ys) / n
            var = sum((x - mx) ** 2 for x in xs)
            if var <= 0:
                return "Dados insuficientes para calcular tendência."
            slope = sum((x - mx) * (y - my) for x, y in zip(xs, ys)) / var
            if slope < -50 * 1024 * 1024:
                days = ys[-1] / (-slope)
                if days < 3650:
                    return (f"Tendência: perda de {(-slope) / (1024 ** 3):.2f} GiB por dia.\n"
                            f"No ritmo atual, o espaço livre chega a zero em ~{days:.0f} dias.")
                return f"Tendência leve de queda ({(-slope) / (1024 ** 2):.0f} MiB/dia)."
            if slope > 50 * 1024 * 1024:
                return f"Tendência de crescimento: +{slope / (1024 ** 3):.2f} GiB por dia."
            return "Espaço estável nas últimas medições."
        except Exception:
            return "Não foi possível calcular a tendência."

    def _draw_spark(self, points):
        c = getattr(self, "dash_spark", None)
        if c is None:
            return
        c.delete("all")
        vals = [p.get("free", 0) for p in points][-60:]
        if len(vals) < 2:
            c.create_text(10, 40, anchor="w", text="Sem histórico suficiente", fill="#64748b")
            return
        w = max(100, c.winfo_width() or 280)
        h = max(50, c.winfo_height() or 90)
        lo, hi = min(vals), max(vals)
        if hi == lo:
            hi = lo + 1
        coords = []
        for i, v in enumerate(vals):
            x = 4 + i * (w - 8) / (len(vals) - 1)
            y = h - 6 - (v - lo) * (h - 12) / (hi - lo)
            coords += [x, y]
        c.create_line(*coords, fill="#2563eb", width=2, smooth=True)
        bg = "#252526" if self.dark_mode else "#ffffff"
        c.create_rectangle(2, 2, 96, 18, fill=bg, outline="")
        c.create_text(4, 3, anchor="nw", text=self.fmt(vals[-1]), fill="#2563eb",
                      font=("Segoe UI", 8, "bold"))

    def _load_dashboard(self):
        if getattr(self, "_dash_busy", False):
            return
        self._dash_busy = True
        try:
            self.dash_sub.set("Coletando discos, SMART, mídias e backups...")
        except Exception:
            pass

        def worker():
            data = {"ts": datetime.now(), "disks": [], "media": [], "parts": [],
                    "free": 0, "total": 0, "alerts": [], "backup": None, "points": []}
            try:
                data["parts"] = list_partitions_detailed()
            except Exception:
                pass
            try:
                data["media"] = list_removable_media()
            except Exception:
                pass
            try:
                for dev in smartctl_list_drives()[:6]:
                    info = smartctl_info_json(dev)
                    info["risk"] = assess_disk(info)
                    info["history"] = load_history(dev, 20)
                    data["disks"].append(info)
            except Exception as e:
                data["alerts"].append(f"SMART: {e}")
            for p in psutil.disk_partitions(all=False):
                if "cdrom" in p.opts or not p.fstype or "removable" in p.opts:
                    continue
                try:
                    u = psutil.disk_usage(p.mountpoint)
                    data["free"] += u.free
                    data["total"] += u.total
                except Exception:
                    continue
            data["points"] = self._space_history_update(data["free"], data["total"])
            dest = (self._settings or {}).get("last_backup_dest")
            if dest:
                try:
                    data["backup"] = last_backup_info(dest)
                except Exception:
                    pass
            for d in data["disks"]:
                risk = d.get("risk") or {}
                if risk.get("level") in ("Alto", "Critico"):
                    data["alerts"].append(f"{d.get('model') or d.get('device')}: risco {risk.get('level')}")
                if isinstance(d.get("temp"), (int, float)) and d["temp"] >= 60:
                    data["alerts"].append(f"{d.get('model') or d.get('device')}: {d['temp']} C")
            if data["total"]:
                pct = data["free"] * 100 / data["total"]
                if pct < 10:
                    data["alerts"].append(f"Espaço livre baixo: {pct:.0f}%")
            for m in data["media"]:
                if m.get("IsReadOnly"):
                    data["alerts"].append(f"Mídia {m.get('Model')} protegida contra escrita")
            self.after(0, lambda: self._render_dashboard(data))

        threading.Thread(target=worker, daemon=True).start()

    def _render_dashboard(self, data):
        self._dash_busy = False
        try:
            self.dash_sub.set(f"Atualizado em {data['ts'].strftime('%d/%m/%Y %H:%M:%S')}  |  "
                              f"{len(data['disks'])} disco(s), {len(data['media'])} mídia(s)")
            disks = data["disks"]
            scores = [int((d.get("risk") or {}).get("score", d.get("score") or 0)) for d in disks]
            min_score = min(scores) if scores else 0
            if disks:
                level = "Baixo" if min_score >= 90 else "Medio" if min_score >= 70 else "Alto" if min_score >= 50 else "Critico"
                self._set_card("health", f"{min_score}/100", f"Risco {level} - pior disco da máquina",
                               "#067647" if min_score >= 90 else "#b45309" if min_score >= 70 else "#b42318")
            else:
                self._set_card("health", "Sem dados", "SMART indisponível", "#64748b")
            if data["total"]:
                pct = data["free"] * 100 / data["total"]
                self._set_card("free", self.fmt(data["free"]), f"{pct:.0f}% livre de {self.fmt(data['total'])}",
                               "#067647" if pct >= 20 else "#b45309" if pct >= 10 else "#b42318")
            else:
                self._set_card("free", "-", "Sem volumes fixos", "#64748b")
            temps = [d["temp"] for d in disks if isinstance(d.get("temp"), (int, float))]
            if temps:
                hot = max(temps)
                self._set_card("temp", f"{hot} C", "Maior temperatura entre os discos",
                               "#067647" if hot < 50 else "#b45309" if hot < 60 else "#b42318")
            else:
                self._set_card("temp", "-", "Sem leitura de temperatura", "#64748b")
            media = data["media"]
            letters = ", ".join(
                p.get("DriveLetter") for m in media for p in (m.get("Partitions") or []) if p.get("DriveLetter")
            )
            self._set_card("media", str(len(media)), letters or "Nenhuma mídia conectada", "#2563eb")
            b = data.get("backup")
            if b:
                self._set_card("backup", str(b.get("updated") or "-")[:10],
                               f"{b.get('files', 0)} arquivos, {self.fmt(b.get('bytes', 0))}", "#2563eb")
            else:
                self._set_card("backup", "Nunca", "Nenhum backup verificado configurado", "#b45309")
            alerts = data["alerts"]
            self._set_card("alerts", str(len(alerts)), alerts[0] if alerts else "Nenhum alerta crítico",
                           "#b42318" if alerts else "#067647")
            self.dash_tree.delete(*self.dash_tree.get_children())
            for d in disks:
                risk = d.get("risk") or {}
                self.dash_tree.insert("", "end", values=(
                    d.get("model") or d.get("device"), d.get("type") or "-", d.get("capacity") or "-",
                    d.get("health") or "-", f"{d.get('temp')} C" if d.get("temp") is not None else "-",
                    risk.get("score", "-"), risk.get("level", "-"),
                ))
            self.dash_forecast.set(self._forecast(data["points"]))
            self._draw_spark(data["points"])
            self.dash_alerts.set("\n".join(alerts[:4]))
        except Exception as e:
            try:
                self.dash_sub.set(f"Erro ao montar dashboard: {e}")
            except Exception:
                pass

    def _set_card(self, key, value, sub, color="#0f172a"):
        item = getattr(self, "dash_cards", {}).get(key)
        if not item:
            return
        _, vl, sl = item
        vl.configure(text=value, fg=color)
        sl.configure(text=sub)

    # ===== 13. TIME MACHINE (VSS) =====
    def _volume_letters(self):
        out = []
        try:
            for p in psutil.disk_partitions(all=False):
                if p.fstype and p.device:
                    letter = p.device.rstrip("\\").rstrip(":")
                    if len(letter) == 1 and letter.isalpha():
                        out.append(letter.upper())
        except Exception:
            pass
        return sorted(set(out)) or ["C"]

    def _build_timemachine(self):
        frm = ttk.Frame(self.timemachine_tab, padding=8)
        frm.pack(fill="both", expand=True)
        ttk.Label(frm, text="Time Machine local (Cópias de Sombra do Windows)",
                  font=("Segoe UI", 14, "bold")).pack(anchor="w")
        ttk.Label(frm, text="Crie snapshots instantâneos, monte como pasta e restaure arquivos de versões anteriores. "
                            "Criar/montar exige Administrador; snapshots ocupam espaço no volume.",
                  foreground="#64748b", wraplength=1100).pack(anchor="w", pady=(0, 6))
        top = ttk.Frame(frm)
        top.pack(fill="x", pady=4)
        ttk.Label(top, text="Volume:").pack(side="left")
        self.tm_volume = tk.StringVar(value=self._volume_letters()[0])
        ttk.Combobox(top, textvariable=self.tm_volume, values=self._volume_letters(),
                     state="readonly", width=6).pack(side="left", padx=4)
        ttk.Button(top, text="Criar snapshot", command=self._tm_create).pack(side="left", padx=4)
        ttk.Button(top, text="Criar ponto de restauração", command=self._tm_restore_point).pack(side="left", padx=4)
        ttk.Button(top, text="Atualizar", command=self._tm_load).pack(side="left", padx=4)
        self.tm_status = tk.StringVar(value="Pronto.")
        ttk.Label(frm, textvariable=self.tm_status, foreground="#475569").pack(anchor="w")

        cols = ("data", "volume", "id", "device", "status")
        self.tm_tree = ttk.Treeview(frm, columns=cols, show="headings", height=9)
        for c, w, t in (("data", 150, "Data"), ("volume", 70, "Volume"), ("id", 300, "ID"),
                        ("device", 300, "Dispositivo"), ("status", 80, "Status")):
            self.tm_tree.heading(c, text=t)
            self.tm_tree.column(c, width=w)
        self.tm_tree.pack(fill="both", expand=True, pady=6)
        self.tm_tree.bind("<Double-1>", lambda e: self._tm_mount())

        bar = ttk.Frame(frm)
        bar.pack(fill="x")
        ttk.Button(bar, text="Montar e abrir", command=self._tm_mount).pack(side="left", padx=2)
        ttk.Button(bar, text="Desmontar", command=self._tm_unmount).pack(side="left", padx=2)
        ttk.Button(bar, text="Restaurar arquivo...", command=self._tm_restore).pack(side="left", padx=2)
        ttk.Button(bar, text="Excluir snapshot", command=self._tm_delete).pack(side="left", padx=2)
        ttk.Label(bar, text="Dica: monte o snapshot e navegue como uma pasta normal.",
                  foreground="#64748b").pack(side="left", padx=12)

    def _tm_selected(self):
        sel = self.tm_tree.selection()
        if not sel:
            messagebox.showinfo("Time Machine", "Selecione um snapshot.")
            return None
        idx = self.tm_tree.index(sel[0])
        if idx >= len(self._tm_snapshots):
            return None
        return self._tm_snapshots[idx]

    def _tm_load(self):
        self.tm_status.set("Lendo snapshots VSS...")

        def worker():
            snaps = list_snapshots()
            self.after(0, lambda: self._tm_render(snaps))

        threading.Thread(target=worker, daemon=True).start()

    def _tm_render(self, snaps):
        self._tm_snapshots = snaps or []
        self.tm_tree.delete(*self.tm_tree.get_children())
        for s in self._tm_snapshots:
            self.tm_tree.insert("", "end", values=(
                s.get("InstallDate") or "-", s.get("DriveLetter") or "-", s.get("ID") or "-",
                s.get("DeviceObject") or "-", s.get("Status") or "-",
            ))
        if self._tm_snapshots:
            self.tm_status.set(f"{len(self._tm_snapshots)} snapshot(s). Monte para navegar ou restaurar arquivos.")
        else:
            self.tm_status.set("Nenhum snapshot encontrado. Crie um com Administrador (o Windows pode limitar a listagem).")

    def _tm_create(self):
        if not self._ensure_admin("Criar snapshot VSS"):
            return
        letter = self.tm_volume.get().strip().rstrip(":")
        if not messagebox.askyesno("Criar snapshot", f"Criar uma cópia de sombra do volume {letter}: agora?"):
            return
        self.tm_status.set("Criando snapshot VSS...")

        def worker():
            ok, data = create_snapshot(letter)
            if ok:
                msg = f"Snapshot criado: {data.get('ID', '')[:40]}"
            else:
                msg = f"Falha: {data}"
            self.after(0, lambda: (self.tm_status.set(msg), self._tm_load()))
            if ok:
                self.after(0, lambda: self._notify("Time Machine", "Snapshot criado com sucesso."))

        threading.Thread(target=worker, daemon=True).start()

    def _tm_mount(self):
        s = self._tm_selected()
        if not s or not self._ensure_admin("Montar snapshot VSS"):
            return
        sid = s.get("ID")
        self.tm_status.set("Montando snapshot...")

        def worker():
            ok, path = mount_snapshot(s.get("DeviceObject"), mount_point_for(sid), shadow_id=sid)
            if ok:
                self._tm_mounts[sid] = path
                try:
                    os.startfile(path)
                except Exception:
                    pass
                self.after(0, lambda: self.tm_status.set(f"Montado em {path}"))
            else:
                self.after(0, lambda: self.tm_status.set(f"Falha ao montar: {path}"))

        threading.Thread(target=worker, daemon=True).start()

    def _tm_unmount(self):
        s = self._tm_selected()
        if not s:
            return
        sid = s.get("ID")
        path = self._tm_mounts.pop(sid, None) or mount_point_for(sid)
        ok, msg = unmount_snapshot(path)
        self.tm_status.set(msg)
        if ok:
            self._notify("Time Machine", "Snapshot desmontado.")

    def _tm_restore(self):
        s = self._tm_selected()
        if not s:
            return
        sid = s.get("ID")
        mount = self._tm_mounts.get(sid) or mount_point_for(sid)
        if not os.path.isdir(mount):
            messagebox.showinfo("Time Machine", "Monte o snapshot primeiro (botão 'Montar e abrir').")
            return
        src = filedialog.askopenfilename(title="Arquivo dentro do snapshot", initialdir=mount)
        if not src:
            return
        dest = filedialog.asksaveasfilename(title="Salvar cópia restaurada como...",
                                            initialfile=os.path.basename(src))
        if not dest:
            return
        rel = os.path.relpath(src, mount)
        ok, msg = restore_file(mount, rel, dest)
        if ok:
            messagebox.showinfo("Time Machine", msg)
        else:
            messagebox.showerror("Time Machine", msg)

    def _tm_delete(self):
        s = self._tm_selected()
        if not s or not self._ensure_admin("Excluir snapshot VSS"):
            return
        if not messagebox.askyesno("Excluir snapshot", "Excluir este snapshot permanentemente?\n"
                                                        "Arquivos atuais não são afetados."):
            return
        ok, msg = delete_snapshot(s.get("ID"))
        self.tm_status.set(msg)
        if ok:
            self._tm_load()

    def _tm_restore_point(self):
        if not self._ensure_admin("Criar ponto de restauração"):
            return
        self.tm_status.set("Criando ponto de restauração do sistema...")

        def worker():
            ok, msg = create_restore_point()
            self.after(0, lambda: self.tm_status.set(msg if ok else f"Falha: {msg}"))

        threading.Thread(target=worker, daemon=True).start()

    # ===== 14. BUSCA INSTANTANEA (MFT) =====
    def _build_search(self):
        frm = ttk.Frame(self.search_tab, padding=8)
        frm.pack(fill="both", expand=True)
        ttk.Label(frm, text="Busca instantânea no volume", font=("Segoe UI", 14, "bold")).pack(anchor="w")
        ttk.Label(frm, text="Lê a MFT do NTFS com Administrador (milhões de arquivos em segundos) ou cria um índice "
                            "por varredura. Aceita linguagem natural: 'vídeos acima de 1 GB sem abrir há 2 anos'.",
                  foreground="#64748b", wraplength=1150).pack(anchor="w", pady=(0, 6))
        row = ttk.Frame(frm)
        row.pack(fill="x", pady=3)
        ttk.Label(row, text="Volume:").pack(side="left")
        self.search_volume = tk.StringVar(value=self._volume_letters()[0])
        ttk.Combobox(row, textvariable=self.search_volume, values=self._volume_letters(),
                     state="readonly", width=6).pack(side="left", padx=4)
        self.search_query = tk.StringVar()
        ent = ttk.Entry(row, textvariable=self.search_query, width=54)
        ent.pack(side="left", padx=4)
        ent.bind("<Return>", lambda e: self._search_do())
        ttk.Button(row, text="Buscar", command=self._search_do).pack(side="left", padx=2)
        ttk.Button(row, text="Indexar volume", command=self._search_build).pack(side="left", padx=2)
        self.search_cancel_btn = ttk.Button(row, text="Cancelar", command=lambda: self._search_cancel and self._search_cancel.set())
        self.search_cancel_btn.pack(side="left", padx=2)

        row2 = ttk.Frame(frm)
        row2.pack(fill="x", pady=3)
        ttk.Label(row2, text="Categoria:").pack(side="left")
        self.search_category = tk.StringVar(value="(todas)")
        ttk.Combobox(row2, textvariable=self.search_category, state="readonly", width=14,
                     values=["(todas)", "videos", "fotos", "imagens", "documentos", "musicas",
                             "compactados", "instaladores", "código"]).pack(side="left", padx=4)
        ttk.Label(row2, text="Min. MB:").pack(side="left", padx=(8, 2))
        self.search_min = tk.StringVar(value="")
        ttk.Entry(row2, textvariable=self.search_min, width=8).pack(side="left")
        ttk.Label(row2, text="Mais antigo que (dias):").pack(side="left", padx=(8, 2))
        self.search_older = tk.StringVar(value="")
        ttk.Entry(row2, textvariable=self.search_older, width=8).pack(side="left")
        self.search_dirs = tk.BooleanVar(value=True)
        ttk.Checkbutton(row2, text="Incluir pastas", variable=self.search_dirs).pack(side="left", padx=8)
        ttk.Button(row2, text="Abrir local", command=self._search_open).pack(side="right", padx=2)
        ttk.Button(row2, text="Exportar CSV", command=self._search_export).pack(side="right", padx=2)

        self.search_prog = ttk.Progressbar(frm, mode="determinate", maximum=100)
        self.search_prog.pack(fill="x", pady=(4, 2))
        self.search_status = tk.StringVar(value="Pronto.")
        ttk.Label(frm, textvariable=self.search_status, foreground="#475569").pack(anchor="w")

        cols = ("nome", "caminho", "tamanho", "modificado", "tipo")
        self.search_tree = ttk.Treeview(frm, columns=cols, show="headings")
        for c, w, t in (("nome", 220, "Nome"), ("caminho", 620, "Caminho"), ("tamanho", 100, "Tamanho"),
                        ("modificado", 140, "Modificado"), ("tipo", 70, "Tipo")):
            self.search_tree.heading(c, text=t)
            self.search_tree.column(c, width=w)
        self.search_tree.pack(fill="both", expand=True, pady=4)
        self.search_tree.bind("<Double-1>", lambda e: self._search_open())
        self._search_results = []
        self._search_build_then = False

    def _search_status(self):
        vol = self.search_volume.get().strip().rstrip(":")
        st = index_status(vol)
        if st:
            self.search_status.set(f"Índice de {vol}: {st.get('count', 0):,} itens | metodo {st.get('method')} | "
                                   f"criado em {st.get('built_at', '-')}")
        else:
            self.search_status.set(f"Volume {vol} ainda não indexado. Clique em 'Indexar volume'.")

    def _search_build(self, then_search=False):
        if self._search_busy:
            return
        vol = self.search_volume.get().strip().rstrip(":")
        self._search_build_then = then_search
        if not is_admin():
            if not messagebox.askyesno("Indexação sem Administrador",
                                       "Sem Administrador a MFT não pode ser lida. A varredura de nomes pode demorar "
                                       "e não cobre arquivos sem permissão.\n\nContinuar?"):
                return
        self._search_busy = True
        self._search_cancel = threading.Event()
        self.search_prog["value"] = 0
        self.search_status.set("Indexando...")

        def prog(pct, msg):
            self.after(0, lambda: (self.search_prog.configure(value=pct), self.search_status.set(msg)))

        def worker():
            r = build_mft_index(vol, progress_cb=prog, cancel=self._search_cancel)
            self._search_busy = False
            def done():
                if r.get("ok"):
                    self.search_status.set(f"Índice pronto: {r.get('count', 0):,} itens via {r.get('method')} "
                                           f"em {r.get('seconds')}s.")
                    self._notify("Busca instantânea", "Índice concluído.")
                    if self._search_build_then:
                        self._search_do()
                else:
                    self.search_status.set(f"Falha: {r.get('error')}")
            self.after(0, done)

        threading.Thread(target=worker, daemon=True).start()

    def _search_do(self):
        if self._search_busy:
            return
        vol = self.search_volume.get().strip().rstrip(":")
        st = index_status(vol)
        if not st:
            if messagebox.askyesno("Índice ausente", f"O volume {vol} ainda não foi indexado. Indexar agora?"):
                self._search_build(then_search=True)
            return
        parsed = parse_query(self.search_query.get())
        cat = self.search_category.get()
        if cat == "(todas)":
            cat = parsed["category"]
        try:
            min_mb = float(self.search_min.get().replace(",", ".")) if self.search_min.get().strip() else 0
        except ValueError:
            min_mb = 0
        try:
            older = int(self.search_older.get()) if self.search_older.get().strip() else parsed["older_days"]
        except ValueError:
            older = parsed["older_days"]
        self.search_status.set(f"Buscando '{parsed['query'] or '(filtros)'}' em {vol}...")

        def worker():
            results = search_index(
                vol, parsed["query"], category=cat,
                min_size=int(min_mb * 1024 * 1024) if min_mb else parsed["min_size"],
                max_size=parsed["max_size"], older_days=older,
                include_dirs=self.search_dirs.get(), limit=1000,
            )
            self.after(0, lambda: self._search_render(results, parsed, vol))

        threading.Thread(target=worker, daemon=True).start()

    def _search_render(self, results, parsed, vol):
        self._search_results = results
        self.search_tree.delete(*self.search_tree.get_children())
        for r in results:
            self.search_tree.insert("", "end", values=(
                r["name"], r["path"], self.fmt(r["size"]), r["modified"],
                "Pasta" if r["is_dir"] else "Arquivo",
            ))
        filt = []
        if parsed.get("category"):
            filt.append(f"categoria={parsed['category']}")
        if parsed.get("min_size"):
            filt.append(f">={self.fmt(parsed['min_size'])}")
        if parsed.get("max_size"):
            filt.append(f"<={self.fmt(parsed['max_size'])}")
        if parsed.get("older_days"):
            filt.append(f">{parsed['older_days']} dias")
        self.search_status.set(f"{len(results)} resultado(s) em {vol}" + (" | " + ", ".join(filt) if filt else ""))

    def _search_open(self):
        sel = self.search_tree.selection()
        if not sel:
            return
        idx = self.search_tree.index(sel[0])
        if idx >= len(self._search_results):
            return
        path = self._search_results[idx]["path"]
        try:
            if os.path.isdir(path):
                os.startfile(path)
            else:
                subprocess.Popen(["explorer", "/select,", path])
        except Exception as e:
            messagebox.showerror("Abrir", str(e))

    def _search_export(self):
        if not self._search_results:
            messagebox.showinfo("Busca", "Nenhum resultado para exportar.")
            return
        path = filedialog.asksaveasfilename(defaultextension=".csv", filetypes=[("CSV", "*.csv")],
                                            initialfile="busca_gdd.csv")
        if not path:
            return
        with open(path, "w", newline="", encoding="utf-8-sig") as f:
            w = csv.writer(f, delimiter=";")
            w.writerow(["Nome", "Caminho", "Tamanho (bytes)", "Modificado", "Pasta"])
            for r in self._search_results:
                w.writerow([r["name"], r["path"], r["size"], r["modified"], r["is_dir"]])
        messagebox.showinfo("Busca", f"{len(self._search_results)} resultados exportados.")

    # ===== 15. MONITOR AO VIVO =====
    def _build_monitor(self):
        frm = ttk.Frame(self.monitor_tab, padding=8)
        frm.pack(fill="both", expand=True)
        ttk.Label(frm, text="Monitor de I/O e diagnóstico de lentidão", font=("Segoe UI", 14, "bold")).pack(anchor="w")
        top = ttk.Frame(frm)
        top.pack(fill="x", pady=4)
        self.monitor_state = tk.StringVar(value="Parado")
        ttk.Button(top, text="Iniciar monitor", command=self._monitor_start).pack(side="left", padx=2)
        ttk.Button(top, text="Parar", command=self._monitor_stop).pack(side="left", padx=2)
        ttk.Button(top, text="Diagnosticar agora", command=self._monitor_diagnose).pack(side="left", padx=8)
        ttk.Label(top, text="Intervalo:").pack(side="left", padx=(10, 2))
        self.mon_interval = tk.StringVar(value="2 s")
        ttk.Combobox(top, textvariable=self.mon_interval, values=["1 s", "2 s", "5 s"], state="readonly",
                     width=6).pack(side="left")
        ttk.Label(top, textvariable=self.monitor_state, foreground="#64748b").pack(side="left", padx=12)

        metrics = ttk.Frame(frm)
        metrics.pack(fill="x", pady=4)
        self.mon_labels = {}
        for i, (key, title) in enumerate((("read", "Leitura"), ("write", "Escrita"), ("iops", "IOPS"),
                                          ("latency", "Latência"), ("busy", "Ocupação"), ("cpu", "CPU / RAM"))):
            box = ttk.LabelFrame(metrics, text=title, padding=4)
            box.grid(row=0, column=i, sticky="nsew", padx=3)
            metrics.grid_columnconfigure(i, weight=1)
            var = tk.StringVar(value="-")
            ttk.Label(box, textvariable=var, font=("Segoe UI", 12, "bold")).pack(anchor="w")
            self.mon_labels[key] = var

        self.mon_fig = Figure(figsize=(7.4, 2.2), dpi=100)
        self.mon_ax = self.mon_fig.add_subplot(111)
        self.mon_ax.set_ylabel("MB/s")
        self.mon_ax.set_xlabel("Amostras")
        self.mon_canvas = FigureCanvasTkAgg(self.mon_fig, master=frm)
        self.mon_canvas.get_tk_widget().pack(fill="x", pady=4)

        bottom = ttk.Frame(frm)
        bottom.pack(fill="both", expand=True)
        left = ttk.LabelFrame(bottom, text="Processos com maior I/O", padding=4)
        left.pack(side="left", fill="both", expand=True)
        cols = ("pid", "nome", "leitura", "escrita")
        self.mon_tree = ttk.Treeview(left, columns=cols, show="headings", height=6)
        for c, w, t in (("pid", 60, "PID"), ("nome", 180, "Processo"), ("leitura", 100, "Leitura"),
                        ("escrita", 100, "Escrita")):
            self.mon_tree.heading(c, text=t)
            self.mon_tree.column(c, width=w)
        self.mon_tree.pack(fill="both", expand=True)
        right = ttk.LabelFrame(bottom, text="Veredito: por que está lento?", padding=4)
        right.pack(side="left", fill="both", expand=True, padx=(6, 0))
        self.monitor_diag = tk.Text(right, wrap="word", height=7, bd=0)
        self.monitor_diag.pack(fill="both", expand=True)
        self.monitor_diag.tag_configure("critico", foreground="#b42318", font=("Segoe UI", 9, "bold"))
        self.monitor_diag.tag_configure("alerta", foreground="#b45309")
        self.monitor_diag.tag_configure("info", foreground="#2563eb")
        self.monitor_diag.tag_configure("ok", foreground="#067647")
        self.monitor_diag.insert("1.0", "Clique em 'Diagnosticar agora' ou inicie o monitor.")
        self.mon_busy = False

    def _monitor_start(self):
        if self._monitor_running:
            return
        self._monitor_running = True
        self.monitor_state.set("Monitorando...")
        self._monitor.sample()
        self._monitor_tick()

    def _monitor_stop(self):
        self._monitor_running = False
        self.monitor_state.set("Parado")
        if self._monitor_job:
            try:
                self.after_cancel(self._monitor_job)
            except Exception:
                pass
            self._monitor_job = None

    def _monitor_interval_ms(self):
        txt = self.mon_interval.get()
        try:
            return max(800, int(float(txt.split()[0]) * 1000))
        except Exception:
            return 2000

    def _monitor_tick(self):
        if not self._monitor_running:
            return
        if not self._mon_busy:
            self._mon_busy = True

            def worker():
                try:
                    s = self._monitor.sample()
                    findings = diagnose(s)
                except Exception as e:
                    s, findings = None, [("alerta", f"Erro ao amostrar: {e}")]
                self.after(0, lambda: self._monitor_render(s, findings))

            threading.Thread(target=worker, daemon=True).start()
        self._monitor_job = self.after(self._monitor_interval_ms(), self._monitor_tick)

    def _monitor_render(self, s, findings):
        self._mon_busy = False
        if not s:
            self.monitor_state.set(findings[0][1] if findings else "Erro")
            return
        t = s.get("total") or {}
        self.mon_labels["read"].set(f"{t.get('read_bps', 0) / 1048576:.1f} MB/s")
        self.mon_labels["write"].set(f"{t.get('write_bps', 0) / 1048576:.1f} MB/s")
        self.mon_labels["iops"].set(f"{t.get('iops', 0):.0f}")
        self.mon_labels["latency"].set(f"{t.get('latency_ms', 0):.1f} ms")
        self.mon_labels["busy"].set(f"{t.get('busy_pct', 0):.0f}%")
        self.mon_labels["cpu"].set(f"{s.get('cpu', 0):.0f}% / {s.get('mem', 0):.0f}%")
        self.monitor_state.set(f"Atualizado {datetime.now().strftime('%H:%M:%S')}")
        self.mon_tree.delete(*self.mon_tree.get_children())
        for p in s.get("top") or []:
            self.mon_tree.insert("", "end", values=(
                p["pid"], p["name"], f"{p['read_bps'] / 1048576:.2f} MB/s",
                f"{p['write_bps'] / 1048576:.2f} MB/s",
            ))
        self.monitor_diag.delete("1.0", "end")
        for level, text in findings:
            self.monitor_diag.insert("end", f"[{level.upper()}] {text}\n\n", level)
        h = self._monitor.history
        self.mon_ax.clear()
        self.mon_ax.plot(h["read"], color="#2563eb", label="Leitura")
        self.mon_ax.plot(h["write"], color="#f97316", label="Escrita")
        self.mon_ax.set_ylabel("MB/s")
        self.mon_ax.set_xlabel("Amostras")
        self.mon_ax.legend(loc="upper left", fontsize=7)
        self.mon_ax.grid(True, alpha=0.2)
        self.mon_canvas.draw_idle()

    def _monitor_diagnose(self):
        self.monitor_state.set("Analisando 1,2 s de atividade...")

        def worker():
            try:
                s, findings = quick_diagnosis()
            except Exception as e:
                s, findings = None, [("alerta", f"Erro: {e}")]
            self.after(0, lambda: self._monitor_render(s, findings))

        threading.Thread(target=worker, daemon=True).start()

    # ===== 16. BACKUP VERIFICADO =====
    def _build_backup(self):
        frm = ttk.Frame(self.backup_tab, padding=8)
        frm.pack(fill="both", expand=True)
        ttk.Label(frm, text="Backup incremental com verificação", font=("Segoe UI", 14, "bold")).pack(anchor="w")
        ttk.Label(frm, text="Cópia arquivos novos/alterados para partes ZIP, com SHA-256, restauração individual e "
                            "criptografia AES-GCM opcional. O destino pode ficar em outro disco ou pendrive.",
                  foreground="#64748b", wraplength=1150).pack(anchor="w", pady=(0, 6))
        row = ttk.Frame(frm)
        row.pack(fill="x", pady=3)
        ttk.Label(row, text="Origem:").pack(side="left")
        self.backup_source = tk.StringVar(value=os.path.join(os.path.expanduser("~"), "Documents"))
        ttk.Entry(row, textvariable=self.backup_source, width=50).pack(side="left", padx=4)
        ttk.Button(row, text="...", width=3, command=lambda: self._browse_var(self.backup_source)).pack(side="left")
        ttk.Label(row, text="Destino:").pack(side="left", padx=(8, 2))
        self.backup_dest = tk.StringVar(value=(self._settings.get("last_backup_dest")
                                               or os.path.join(APP_DATA_DIR, "backups")))
        ttk.Entry(row, textvariable=self.backup_dest, width=50).pack(side="left", padx=4)
        ttk.Button(row, text="...", width=3, command=lambda: self._browse_var(self.backup_dest)).pack(side="left")
        row2 = ttk.Frame(frm)
        row2.pack(fill="x", pady=3)
        self.backup_incremental = tk.BooleanVar(value=True)
        ttk.Checkbutton(row2, text="Incremental (só arquivos novos/alterados)", variable=self.backup_incremental).pack(side="left")
        ttk.Label(row2, text="Senha (opcional):").pack(side="left", padx=(14, 2))
        self.backup_password = tk.StringVar()
        ttk.Entry(row2, textvariable=self.backup_password, show="*", width=22).pack(side="left")
        ttk.Button(row2, text="Fazer backup", command=self._backup_run).pack(side="left", padx=8)
        ttk.Button(row2, text="Verificar", command=self._backup_verify).pack(side="left", padx=2)
        ttk.Button(row2, text="Restaurar...", command=self._backup_restore_dialog).pack(side="left", padx=2)
        ttk.Button(row2, text="Abrir destino", command=self._backup_open).pack(side="left", padx=2)
        ttk.Button(row2, text="Cancelar", command=lambda: self._backup_cancel and self._backup_cancel.set()).pack(side="left", padx=2)

        self.backup_prog = ttk.Progressbar(frm, mode="determinate", maximum=100)
        self.backup_prog.pack(fill="x", pady=4)
        self.backup_status = tk.StringVar(value="Pronto.")
        ttk.Label(frm, textvariable=self.backup_status, foreground="#475569").pack(anchor="w")
        self.backup_log = tk.Text(frm, height=12, wrap="word", bd=0)
        self.backup_log.pack(fill="both", expand=True, pady=4)

    def _browse_var(self, var):
        d = filedialog.askdirectory(initialdir=var.get() or "C:\\")
        if d:
            var.set(d)

    def _backup_log(self, msg):
        try:
            self.backup_log.insert("end", msg + "\n")
            self.backup_log.see("end")
        except Exception:
            pass

    def _backup_run(self):
        if self._backup_busy:
            return
        src = self.backup_source.get().strip()
        dst = self.backup_dest.get().strip()
        if not os.path.isdir(src):
            messagebox.showerror("Backup", "Pasta de origem inválida.")
            return
        if not dst:
            messagebox.showerror("Backup", "Informe o destino.")
            return
        if os.path.abspath(src) == os.path.abspath(dst):
            messagebox.showerror("Backup", "Origem e destino não podem ser iguais.")
            return
        self._backup_busy = True
        self._backup_cancel = threading.Event()
        self.backup_prog["value"] = 0
        self.backup_status.set("Iniciando backup...")
        self.backup_log.delete("1.0", "end")
        password = self.backup_password.get()

        def prog(pct, msg):
            self.after(0, lambda: (self.backup_prog.configure(value=pct), self.backup_status.set(msg)))

        def worker():
            r = run_backup(src, dst, incremental=self.backup_incremental.get(),
                           password=password, progress_cb=prog, cancel=self._backup_cancel)
            self._backup_busy = False
            def done():
                if r.get("ok"):
                    self.backup_prog["value"] = 100
                    self.backup_status.set(f"Backup concluído: {r.get('added')} novo(s), "
                                           f"{r.get('skipped')} inalterado(s), {self.fmt(r.get('bytes_added'))}.")
                    self._backup_log(f"Parte: {r.get('part') or '(nenhuma alteracao)'}")
                    self._settings["last_backup_dest"] = dst
                    self._save_settings()
                    self._notify("Backup", "Backup concluído com sucesso.")
                else:
                    self.backup_status.set(f"Falha: {r.get('error')}")
                    self._backup_log(f"Falha: {r.get('error')}")
                self._backup_refresh()
            self.after(0, done)

        threading.Thread(target=worker, daemon=True).start()

    def _backup_verify(self):
        if self._backup_busy:
            return
        dst = self.backup_dest.get().strip()
        if not os.path.isdir(dst):
            messagebox.showerror("Backup", "Destino inválido.")
            return
        self._backup_busy = True
        self._backup_cancel = threading.Event()
        self.backup_prog["value"] = 0
        self.backup_status.set("Verificando integridade...")
        password = self.backup_password.get()

        def prog(pct, msg):
            self.after(0, lambda: (self.backup_prog.configure(value=pct), self.backup_status.set(msg)))

        def worker():
            r = verify_backup(dst, password=password, progress_cb=prog, cancel=self._backup_cancel)
            self._backup_busy = False
            def done():
                if r.get("ok"):
                    self.backup_prog["value"] = 100
                    self.backup_status.set(f"Verificação OK: {r.get('checked')} arquivo(s) conferem.")
                    self._notify("Backup", "Verificação concluída: tudo confere.")
                else:
                    self.backup_status.set(f"Verificação falhou: {r.get('error') or len(r.get('failed') or [])} problema(s).")
                    for f in (r.get("failed") or [])[:20]:
                        self._backup_log(f"FALHA: {f}")
            self.after(0, done)

        threading.Thread(target=worker, daemon=True).start()

    def _backup_refresh(self):
        try:
            info = last_backup_info(self.backup_dest.get().strip())
        except Exception:
            info = None
        if info:
            self.backup_status.set(f"Último backup: {info.get('updated')} | {info.get('files')} arquivos | "
                                   f"{self.fmt(info.get('bytes'))} | {info.get('parts')} parte(s)"
                                   + (" | criptografado" if info.get("encrypted") else ""))
        elif self.backup_dest.get().strip():
            self.backup_status.set("Nenhum backup neste destino ainda.")

    def _backup_open(self):
        dst = self.backup_dest.get().strip()
        if os.path.isdir(dst):
            os.startfile(dst)
        else:
            messagebox.showinfo("Backup", "O destino ainda não existe.")

    def _backup_restore_dialog(self):
        dst = self.backup_dest.get().strip()
        files = list_backup_files(dst)
        if not files:
            messagebox.showinfo("Backup", "Nenhum manifesto de backup encontrado neste destino.")
            return
        top = tk.Toplevel(self)
        top.title("Restaurar arquivos do backup")
        top.geometry("820x520+220+140")
        ttk.Label(top, text=f"{len(files)} arquivo(s) no backup. Selecione um ou vários (Ctrl/Shift).",
                  padding=6).pack(anchor="w")
        cols = ("path", "size")
        tree = ttk.Treeview(top, columns=cols, show="headings", selectmode="extended")
        tree.heading("path", text="Arquivo")
        tree.heading("size", text="Tamanho")
        tree.column("path", width=650)
        tree.column("size", width=100)
        for f in files:
            tree.insert("", "end", values=(f["rel"], self.fmt(f["size"])))
        tree.pack(fill="both", expand=True, padx=6, pady=4)
        bar = ttk.Frame(top)
        bar.pack(fill="x", padx=6, pady=6)
        ttk.Label(bar, text="Restaurar em:").pack(side="left")
        target = tk.StringVar(value=os.path.join(os.path.expanduser("~"), "Downloads", "restaurado"))
        ttk.Entry(bar, textvariable=target, width=58).pack(side="left", padx=4)
        ttk.Button(bar, text="...", width=3, command=lambda: self._browse_var(target)).pack(side="left")
        def do_restore():
            sel = tree.selection()
            if not sel:
                messagebox.showinfo("Restaurar", "Selecione ao menos um arquivo.")
                return
            rels = [tree.item(i, "values")[0] for i in sel]
            password = self.backup_password.get()
            top.destroy()
            self._backup_busy = True
            self._backup_cancel = threading.Event()
            self.backup_prog["value"] = 0
            self.backup_status.set("Restaurando...")

            def prog(pct, msg):
                self.after(0, lambda: (self.backup_prog.configure(value=pct), self.backup_status.set(msg)))

            def worker():
                r = restore_backup(dst, rels, target.get(), password=password,
                                   progress_cb=prog, cancel=self._backup_cancel)
                self._backup_busy = False
                def done():
                    if r.get("ok"):
                        self.backup_prog["value"] = 100
                        self.backup_status.set(f"{r.get('restored')} arquivo(s) restaurado(s) em {target.get()}.")
                        self._notify("Backup", "Restauração concluída.")
                    else:
                        self.backup_status.set(f"Restauração com problemas: {r.get('error') or len(r.get('failed') or [])}")
                        for f in (r.get("failed") or [])[:20]:
                            self._backup_log(f"FALHA: {f}")
                self.after(0, done)
            threading.Thread(target=worker, daemon=True).start()
        ttk.Button(bar, text="Restaurar selecionados", command=do_restore).pack(side="left", padx=6)
        ttk.Button(bar, text="Fechar", command=top.destroy).pack(side="left")

    # ===== 17. FOTOS SEMELHANTES =====
    def _build_photos(self):
        frm = ttk.Frame(self.photos_tab, padding=8)
        frm.pack(fill="both", expand=True)
        ttk.Label(frm, text="Fotos semelhantes (hash perceptual)", font=("Segoe UI", 14, "bold")).pack(anchor="w")
        ttk.Label(frm, text="Encontra cópias redimensionadas, prints e fotos em sequência. O 'keeper' é a maior "
                            "resolução; as cópias extras podem ir para a Lixeira com um clique.",
                  foreground="#64748b", wraplength=1150).pack(anchor="w", pady=(0, 6))
        top = ttk.Frame(frm)
        top.pack(fill="x", pady=3)
        ttk.Label(top, text="Pasta:").pack(side="left")
        self.photo_path = tk.StringVar(value=os.path.join(os.path.expanduser("~"), "Pictures"))
        ttk.Entry(top, textvariable=self.photo_path, width=60).pack(side="left", padx=4)
        ttk.Button(top, text="...", width=3, command=lambda: self._browse_var(self.photo_path)).pack(side="left")
        ttk.Label(top, text="Sensibilidade:").pack(side="left", padx=(8, 2))
        self.photo_threshold = tk.StringVar(value="6")
        ttk.Spinbox(top, from_=0, to=20, textvariable=self.photo_threshold, width=5).pack(side="left")
        ttk.Button(top, text="Procurar", command=self._photos_scan).pack(side="left", padx=6)
        ttk.Button(top, text="Cancelar", command=lambda: self._photo_cancel and self._photo_cancel.set()).pack(side="left")
        self.photo_status = tk.StringVar(value="Pronto.")
        ttk.Label(frm, textvariable=self.photo_status, foreground="#475569").pack(anchor="w")
        self.photo_prog = ttk.Progressbar(frm, mode="indeterminate")
        self.photo_prog.pack(fill="x", pady=4)

        body = ttk.Frame(frm)
        body.pack(fill="both", expand=True)
        left = ttk.Frame(body)
        left.pack(side="left", fill="both", expand=True)
        cols = ("count", "wasted", "keeper")
        self.photo_tree = ttk.Treeview(left, columns=cols, show="headings")
        for c, w, t in (("count", 80, "Arquivos"), ("wasted", 120, "Desperdício"), ("keeper", 520, "Manter (maior)")):
            self.photo_tree.heading(c, text=t)
            self.photo_tree.column(c, width=w)
        self.photo_tree.pack(fill="both", expand=True)
        self.photo_tree.bind("<<TreeviewSelect>>", lambda e: self._photos_select())
        right = ttk.LabelFrame(body, text="Prévia do grupo", padding=4)
        right.pack(side="left", fill="both", padx=(6, 0))
        self.photo_canvas = tk.Canvas(right, width=360, height=250, bg="#ffffff", highlightthickness=0)
        self.photo_canvas.pack(fill="both", expand=True)
        bar = ttk.Frame(right)
        bar.pack(fill="x", pady=4)
        ttk.Button(bar, text="Abrir pasta", command=self._photos_open).pack(side="left", padx=2)
        ttk.Button(bar, text="Enviar extras para Lixeira", command=self._photos_trash).pack(side="left", padx=2)

    def _photos_scan(self):
        if self._photo_busy:
            return
        root = self.photo_path.get().strip()
        if not os.path.isdir(root):
            messagebox.showerror("Fotos", "Pasta inválida.")
            return
        try:
            threshold = int(self.photo_threshold.get())
        except ValueError:
            threshold = 6
        self._photo_busy = True
        self._photo_cancel = threading.Event()
        self.photo_prog.start(12)
        self.photo_status.set("Analisando imagens...")

        def prog(n, msg):
            self.after(0, lambda: self.photo_status.set(msg))

        def worker():
            groups = scan_photos(root, threshold=threshold, progress_cb=prog, cancel=self._photo_cancel)
            self._photo_busy = False
            self.after(0, lambda: self._photos_render(groups))

        threading.Thread(target=worker, daemon=True).start()

    def _photos_render(self, groups):
        self.photo_prog.stop()
        self._photos_groups = groups
        self.photo_tree.delete(*self.photo_tree.get_children())
        for g in groups:
            self.photo_tree.insert("", "end", values=(g["count"], self.fmt(g["wasted"]), g["keeper"]))
        total = sum(g["wasted"] for g in groups)
        self.photo_status.set(f"{len(groups)} grupo(s) | desperdício potencial {self.fmt(total)}.")
        if groups:
            first = self.photo_tree.get_children()[0]
            self.photo_tree.selection_set(first)
            self._photos_select()
        else:
            self.photo_canvas.delete("all")
            self.photo_canvas.create_text(10, 20, anchor="nw", text="Nenhum grupo semelhante encontrado.",
                                          fill="#64748b")

    def _photo_selected_group(self):
        sel = self.photo_tree.selection()
        if not sel:
            return None
        idx = self.photo_tree.index(sel[0])
        return self._photos_groups[idx] if idx < len(self._photos_groups) else None

    def _photos_select(self):
        g = self._photo_selected_group()
        self.photo_canvas.delete("all")
        self._photo_thumbs = []
        if not g:
            return
        try:
            from PIL import Image, ImageTk
        except Exception:
            return
        files = g["files"][:6]
        for i, f in enumerate(files):
            try:
                im = Image.open(f["path"])
                im.thumbnail((115, 105))
                tkimg = ImageTk.PhotoImage(im)
                self._photo_thumbs.append(tkimg)
                x = 8 + (i % 3) * 118
                y = 8 + (i // 3) * 120
                self.photo_canvas.create_image(x, y, anchor="nw", image=tkimg)
                self.photo_canvas.create_rectangle(x - 1, y - 1, x + 116, y + 106,
                                                   outline="#cbd5e1")
                self.photo_canvas.create_text(x, y + 108, anchor="nw", text=os.path.basename(f["path"])[:20],
                                              fill="#334155", font=("Segoe UI", 7))
            except Exception:
                continue

    def _photos_open(self):
        g = self._photo_selected_group()
        if g:
            os.startfile(os.path.dirname(g["keeper"]))

    def _photos_trash(self):
        g = self._photo_selected_group()
        if not g:
            return
        extras = [f["path"] for f in g["files"] if os.path.normcase(f["path"]) != os.path.normcase(g["keeper"])]
        if not extras:
            return
        if not messagebox.askyesno("Fotos semelhantes",
                                   f"Enviar {len(extras)} cópia(s) extra(s) para a Lixeira?\n"
                                   f"Manter: {g['keeper']}"):
            return
        done = 0
        for p in extras:
            try:
                send2trash(p)
                done += 1
            except Exception:
                pass
        messagebox.showinfo("Fotos", f"{done} arquivo(s) enviados para a Lixeira.")
        self._photos_scan()

    # ===== 18. RELATORIOS / ATUALIZACOES =====
    def _generate_passport(self):
        path = filedialog.asksaveasfilename(
            title="Salvar Disk Passport", defaultextension=".pdf",
            initialfile=f"DiskPassport_{datetime.now().strftime('%Y%m%d')}.pdf",
            filetypes=[("PDF", "*.pdf"), ("HTML", "*.html")],
        )
        if not path:
            return
        self.dash_sub.set("Gerando Disk Passport...") if hasattr(self, "dash_sub") else None

        def worker():
            try:
                data = gather_passport()
                if path.lower().endswith(".html"):
                    write_html(path, data)
                else:
                    write_pdf(path, data)
                self.after(0, lambda: (messagebox.showinfo("Disk Passport", f"Relatório gerado:\n{path}"),
                                       os.startfile(path)))
            except Exception as e:
                self.after(0, lambda: messagebox.showerror("Disk Passport", str(e)))

        threading.Thread(target=worker, daemon=True).start()

    def _check_updates(self):
        def worker():
            r = check_latest()
            self.after(0, lambda: self._show_update_result(r))
        threading.Thread(target=worker, daemon=True).start()

    def _show_update_result(self, r):
        if not r.get("ok"):
            messagebox.showerror("Atualizações", r.get("error") or "Falha ao consultar.")
            return
        latest = r.get("tag") or ""
        if not is_newer(latest, VERSION):
            messagebox.showinfo("Atualizações", f"Você já está na versão mais recente ({VERSION}).")
            return
        notes = (r.get("notes") or "")[:1800]
        if not messagebox.askyesno("Atualização disponível",
                                   f"Versão {latest} disponível (atual: {VERSION}).\n\n{notes}\n\nBaixar o instalador agora?"):
            return
        asset = find_asset(r, "Setup") or find_asset(r, ".exe")
        if not asset:
            messagebox.showerror("Atualizações", "Nenhum instalador encontrado na release.")
            return
        self._download_update(r, asset)

    def _download_update(self, release, asset):
        out = os.path.join(os.path.expanduser("~"), "Downloads", asset.get("name") or "GestorDeDisco_Setup.exe")
        top = tk.Toplevel(self)
        top.title("Baixando atualização")
        top.geometry("520x150+300+220")
        top.transient(self)
        ttk.Label(top, text=f"Baixando {asset.get('name')}...", padding=10).pack(anchor="w")
        prog = ttk.Progressbar(top, mode="determinate", maximum=100)
        prog.pack(fill="x", padx=10, pady=6)
        status = tk.StringVar(value="Iniciando...")
        ttk.Label(top, textvariable=status, padding=10).pack(anchor="w")
        cancel = threading.Event()
        ttk.Button(top, text="Cancelar", command=cancel.set).pack(anchor="e", padx=10, pady=4)

        def worker():
            def cb(pct, msg):
                self.after(0, lambda: (prog.configure(value=pct), status.set(msg)))
            ok, msg = download_asset(asset.get("url"), out, progress_cb=cb, cancel=cancel)
            if not ok:
                self.after(0, lambda: (top.destroy(), messagebox.showerror("Atualizações", msg)))
                return
            sha = sha256_file(out)
            expected = expected_sha256(release.get("notes"), asset.get("name"))
            if expected and expected != sha:
                self.after(0, lambda: (top.destroy(), messagebox.showerror(
                    "Atualizações", "O SHA-256 do download NÃO confere com a release. Arquivo descartado.")))
                try:
                    os.remove(out)
                except Exception:
                    pass
                return
            self.after(0, lambda: (top.destroy(), self._ask_run_installer(out, sha, bool(expected))))

        threading.Thread(target=worker, daemon=True).start()

    def _ask_run_installer(self, path, sha, verified):
        msg = f"Download concluído:\n{path}\n\nSHA-256: {sha[:32]}...\n"
        msg += "Hash conferido com a release." if verified else "A release não informou hash; confira manualmente."
        if messagebox.askyesno("Atualização baixada", msg + "\n\nExecutar o instalador agora?"):
            try:
                os.startfile(path)
            except Exception as e:
                messagebox.showerror("Atualizações", str(e))

    def _bind_context_menu(self, tree, path_col, allow_drill=False):
        def get_sel_path():
            sel = tree.selection()
            if not sel:
                return None
            vals = tree.item(sel[0], "values")
            return vals[path_col] if len(vals) > path_col else None
        menu = tk.Menu(tree, tearoff=0)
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
        messagebox.showinfo("Sobre", f"{APP_NAME}\nVersão: {VERSION}\nData de compilação: {BUILD_DATE}\nAutor: {AUTHOR}")


if __name__ == "__main__":
    app = DiskManagerApp()
    app.mainloop()
