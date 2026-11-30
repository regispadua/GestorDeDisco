# -*- coding: utf-8 -*-
"""Instalador do Gestor de Disco."""
import os, sys, shutil, subprocess, tkinter as tk
from tkinter import ttk, filedialog, messagebox

APP_NAME = "Gestor de Disco"
VERSION = "6.0"
EXE_NAME = "GestorDeDisco_v6.0.exe"
CLI_NAME = "gdd.exe"


def resource_path(rel):
    base = getattr(sys, "_MEIPASS", os.path.dirname(os.path.abspath(__file__)))
    return os.path.join(base, rel)


class Installer(tk.Tk):
    def __init__(self):
        super().__init__()
        self.title(f"Instalador - {APP_NAME} v{VERSION}")
        self.geometry("520x320")
        self.resizable(False, False)

        self.install_dir = tk.StringVar(value=os.path.join(os.environ.get("ProgramFiles", "C:\\Program Files"), APP_NAME))

        frm = ttk.Frame(self, padding=16)
        frm.pack(fill="both", expand=True)

        ttk.Label(frm, text=f"Bem-vindo ao instalador do {APP_NAME}", font=("Segoe UI", 12, "bold")).pack(anchor="w")
        ttk.Label(frm, text="Este assistente instalará o aplicativo no seu computador.").pack(anchor="w", pady=(4, 12))

        ttk.Label(frm, text="Pasta de instalação:").pack(anchor="w")
        row = ttk.Frame(frm)
        row.pack(fill="x", pady=4)
        ttk.Entry(row, textvariable=self.install_dir, width=46).pack(side="left", fill="x", expand=True)
        ttk.Button(row, text="Procurar...", command=self._browse).pack(side="left", padx=4)

        self.progress = ttk.Progressbar(frm, mode="determinate", maximum=100)
        self.progress.pack(fill="x", pady=(12, 4))
        self.status = tk.StringVar(value="Pronto para instalar.")
        ttk.Label(frm, textvariable=self.status).pack(anchor="w")

        btns = ttk.Frame(frm)
        btns.pack(fill="x", pady=(16, 0))
        ttk.Button(btns, text="Instalar", command=self._install).pack(side="right")
        ttk.Button(btns, text="Sair", command=self.destroy).pack(side="right", padx=4)

    def _browse(self):
        d = filedialog.askdirectory(initialdir=self.install_dir.get())
        if d:
            self.install_dir.set(os.path.join(d, APP_NAME))

    def _install(self):
        dest = self.install_dir.get().strip()
        if not dest:
            messagebox.showerror("Erro", "Informe a pasta de instalação.")
            return
        # check if app running
        try:
            import psutil
            for proc in psutil.process_iter(["name"]):
                pname = (proc.info["name"] or "").lower()
                if pname.startswith("gestordedisco") and pname.endswith(".exe") and "setup" not in pname:
                    if not messagebox.askyesno("App em execução", "O Gestor de Disco está aberto. Deseja fechá-lo para continuar?"):
                        return
                    try:
                        proc.kill()
                        proc.wait(timeout=5)
                    except Exception:
                        pass
                    break
        except Exception:
            # fallback via tasklist/taskkill
            try:
                out = subprocess.run(["tasklist", "/FI", f"IMAGENAME eq {EXE_NAME}"], capture_output=True, text=True, creationflags=0x08000000)
                if EXE_NAME.lower() in out.stdout.lower():
                    if not messagebox.askyesno("App em execução", "O Gestor de Disco está aberto. Deseja fechá-lo para continuar?"):
                        return
                    subprocess.run(["taskkill", "/F", "/IM", EXE_NAME], capture_output=True, creationflags=0x08000000)
            except Exception:
                pass
        try:
            os.makedirs(dest, exist_ok=True)
            self.progress["value"] = 10
            self.status.set("Copiando arquivos...")
            self.update()

            src = resource_path(EXE_NAME)
            if not os.path.exists(src):
                messagebox.showerror("Erro", f"Arquivo {EXE_NAME} não encontrado no pacote.")
                return
            shutil.copy2(src, os.path.join(dest, EXE_NAME))
            cli_src = resource_path(CLI_NAME)
            if os.path.exists(cli_src):
                shutil.copy2(cli_src, os.path.join(dest, CLI_NAME))
            self.progress["value"] = 50
            self.status.set("Criando atalhos...")
            self.update()

            # Desktop shortcut
            try:
                import winshell
            except ImportError:
                winshell = None
            # Use PowerShell to create shortcuts (no extra deps)
            exe_path = os.path.join(dest, EXE_NAME)
            desktop = os.path.join(os.environ.get("USERPROFILE", ""), "Desktop")
            startmenu = os.path.join(os.environ.get("APPDATA", ""), "Microsoft", "Windows", "Start Menu", "Programs")
            os.makedirs(startmenu, exist_ok=True)

            for shortcut_dir, name in ((desktop, "Gestor de Disco.lnk"), (startmenu, "Gestor de Disco.lnk")):
                lnk = os.path.join(shortcut_dir, name)
                ps = (f'$ws = New-Object -ComObject WScript.Shell; '
                      f'$s = $ws.CreateShortcut("{lnk}"); '
                      f'$s.TargetPath = "{exe_path}"; '
                      f'$s.WorkingDirectory = "{dest}"; '
                      f'$s.Save()')
                subprocess.run(["powershell", "-NoProfile", "-Command", ps], capture_output=True, text=True, creationflags=0x08000000)

            self.progress["value"] = 80
            self.status.set("Criando desinstalador...")
            self.update()

            # Uninstaller script
            uninst = os.path.join(dest, "uninstall.bat")
            with open(uninst, "w", encoding="utf-8") as f:
                f.write(f'@echo off\n')
                f.write(f'taskkill /f /im {EXE_NAME} >nul 2>&1\n')
                f.write(f'taskkill /f /im {CLI_NAME} >nul 2>&1\n')
                f.write(f'rmdir /s /q "{dest}"\n')
                f.write(f'del "%USERPROFILE%\\Desktop\\Gestor de Disco.lnk" >nul 2>&1\n')
                f.write(f'del "%APPDATA%\\Microsoft\\Windows\\Start Menu\\Programs\\Gestor de Disco.lnk" >nul 2>&1\n')
                f.write(f'echo Desinstalação concluída.\n')
                f.write(f'pause\n')

            self.progress["value"] = 100
            self.status.set("Instalação concluída!")
            self.update()

            if messagebox.askyesno("Concluído", "Instalação concluída. Deseja iniciar o Gestor de Disco agora?"):
                subprocess.Popen([exe_path])
            self.destroy()
        except Exception as e:
            messagebox.showerror("Erro", str(e))


def _is_admin():
    try:
        import ctypes
        return bool(ctypes.windll.shell32.IsUserAnAdmin())
    except Exception:
        return False


if __name__ == "__main__":
    import ctypes, sys
    if not _is_admin():
        try:
            ctypes.windll.shell32.ShellExecuteW(None, "runas", sys.executable, "", None, 1)
        except Exception:
            pass
        sys.exit()
    app = Installer()
    app.mainloop()
