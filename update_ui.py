"""Nonblocking Tk update controls; worker threads never touch Tk widgets."""
import json
import os
from pathlib import Path
import queue
import shutil
import subprocess
import sys
import threading
import tkinter as tk
from tkinter import ttk, messagebox
import online_update as update
from ui_theme import configure_dialog, px


class UpdateUI:
    def __init__(self, app, root_directory, parent):
        self.app, self.root, self.directory = app, app.root, root_directory
        self.settings = update.load_settings(root_directory)
        self.events = queue.Queue()
        self.busy = self.modal = False
        self.pending = None
        self.cancel_download = threading.Event()
        self.status = tk.StringVar(value='在线更新：未配置服务' if not self.settings['manifest_url'] else '当前版本 v'+update.CURRENT_VERSION)
        bar = ttk.Frame(parent); bar.pack(fill='x', pady=4)
        ttk.Label(bar, textvariable=self.status,wraplength=px(parent,175),style='Muted.TLabel').pack(side='left')
        ttk.Button(bar, text='更新设置', command=self.settings_dialog).pack(side='right')
        ttk.Button(bar, text='检查更新', command=lambda: self.check(True)).pack(side='right', padx=5)
        self.cancel_button = ttk.Button(bar, text='取消下载', command=self.cancel_current_download, state='disabled')
        self.cancel_button.pack(side='right', padx=5)
        self.root.after(150, self.poll)
        self.root.after(2000, self.show_install_result)

    def show_install_result(self):
        if self.app.closing or self.busy: return
        try:
            result = json.loads((self.directory/'update_result.json').read_text(encoding='utf-8'))
            if result.get('ok'):
                self.status.set('已更新至 v'+update.CURRENT_VERSION)
            else:
                self.status.set(result['message'][:100])
        except (OSError, ValueError, KeyError, TypeError): pass

    def running(self):
        return bool(getattr(self.app,'vdd_installing',False) or getattr(getattr(self.app,'reliability',None),'busy',False) or (getattr(getattr(self.app,'idle_pve',None),'thread',None) and self.app.idle_pve.thread.is_alive()) or (self.app.worker and self.app.worker.is_alive()))

    def blocked(self):
        return self.busy or self.modal

    def blocks_shortcut(self):
        return self.modal or (self.busy and not self.running())

    def startup(self):
        if self.settings['auto_check'] and self.settings['manifest_url'] and self.settings['public_key']:
            self.check(False)

    def settings_dialog(self):
        if self.blocked() or self.app.notice_open: return
        dialog = tk.Toplevel(self.root); dialog.title('在线更新设置'); dialog.transient(self.root)
        configure_dialog(dialog,self.root,600,330,(480,330)); dialog.resizable(True,False)
        box = ttk.Frame(dialog, padding=18); box.pack(fill='both', expand=True)
        ttk.Label(box, text='更新地址（HTTPS）').pack(anchor='w')
        url = tk.StringVar(value=self.settings['manifest_url'])
        ttk.Entry(box, textvariable=url, width=65).pack(fill='x', pady=(5,12))
        ttk.Label(box, text='验证公钥（Ed25519）').pack(anchor='w')
        key = tk.StringVar(value=self.settings['public_key'])
        ttk.Entry(box, textvariable=key, width=65).pack(fill='x', pady=(5,12))
        auto = tk.BooleanVar(value=self.settings['auto_check'])
        ttk.Checkbutton(box, text='启动时自动检查更新', variable=auto).pack(anchor='w')
        ttk.Label(box, text='留空可关闭在线更新。').pack(anchor='w', pady=10)

        def close():
            self.modal = False; dialog.grab_release(); dialog.destroy()

        def save():
            settings = {'manifest_url': url.get().strip(), 'public_key': key.get().strip(), 'auto_check': auto.get()}
            try: update.save_settings(self.directory, settings)
            except Exception as exc:
                messagebox.showerror('设置未保存', str(exc), parent=dialog); return
            self.settings = settings
            self.status.set('在线更新：已配置' if settings['manifest_url'] and settings['public_key'] else '在线更新：未配置服务')
            close()

        ttk.Button(box, text='保存', command=save).pack(side='right')
        ttk.Button(box, text='取消', command=close).pack(side='right', padx=8)
        self.modal = True; dialog.protocol('WM_DELETE_WINDOW', close)
        dialog.grab_set()

    def check(self, manual=False):
        if self.blocked() or self.app.notice_open: return
        if not self.settings['manifest_url'] or not self.settings['public_key']:
            self.status.set('更新服务尚未配置，请打开“更新设置”')
            return
        self.busy = True; self.status.set('正在检查更新…')
        settings = dict(self.settings)

        def work():
            try: self.events.put(('checked', (update.check_update(settings), manual)))
            except Exception as exc: self.events.put(('error', (str(exc), manual)))
        threading.Thread(target=work, daemon=True).start()

    def offer(self, payload):
        dialog = tk.Toplevel(self.root); dialog.title('发现新版本 v'+payload['version'].lstrip('v')); dialog.transient(self.root)
        configure_dialog(dialog,self.root,600,460)
        footer = ttk.Frame(dialog, padding=14); footer.pack(side='bottom', fill='x')
        ttk.Label(dialog, text='发现新版本 v'+payload['version'].lstrip('v'), padding=16).pack(anchor='w')
        text = tk.Text(dialog, wrap='word', bg='#121e32', fg='#edf5ff', relief='flat', padx=16, pady=12)
        scroll = ttk.Scrollbar(dialog, command=text.yview); scroll.pack(side='right', fill='y')
        text.configure(yscrollcommand=scroll.set); text.pack(fill='both', expand=True, padx=14)
        text.insert('1.0', payload.get('notes', '')+'\n\n下载大小：%.1f MB\n安装后自动重启，保留用户配置与背景。'%(payload['size']/1024/1024))
        text.configure(state='disabled')

        def close():
            self.modal = False; dialog.grab_release(); dialog.destroy()

        def accept():
            close()
            if self.running():
                self.pending = payload; self.status.set('已发现新版，任务停止后可安装'); return
            self.download(payload)

        ttk.Button(footer, text='下载并安装', command=accept).pack(side='right')
        ttk.Button(footer, text='稍后', command=close).pack(side='right', padx=8)
        self.modal = True; dialog.protocol('WM_DELETE_WINDOW', close); dialog.grab_set()

    def download(self, payload):
        self.cancel_download.clear()
        self.cancel_button.configure(state='normal')
        self.busy = True; self.status.set('正在下载更新…')

        def work():
            last_percent = -1
            def progress(current, total):
                nonlocal last_percent
                percent = int(current*100/total)
                if percent != last_percent:
                    last_percent = percent; self.events.put(('progress', (percent, current, total)))
            try: self.events.put(('downloaded', update.download_update(payload, progress, self.cancel_download.is_set)))
            except update.DownloadCancelled: self.events.put(('cancelled', None))
            except Exception as exc:
                if self.cancel_download.is_set(): self.events.put(('cancelled', None))
                else: self.events.put(('error', (str(exc), True)))
        threading.Thread(target=work, daemon=True).start()

    def cancel_current_download(self):
        self.cancel_download.set()
        self.cancel_button.configure(state='disabled')
        self.status.set('正在取消下载…')

    def install(self, workspace):
        if self.running():
            self.busy = False; self.status.set('任务正在运行，暂不安装；请停止任务后重新检查'); return
        try:
            if not (self.directory/'runtime/pythonw.exe').exists():
                raise RuntimeError('开发目录支持检查和下载，自动安装请使用便携版')
            for name in ('online_update.py', 'update_installer.py'):
                shutil.copy2(self.directory/name, workspace/name)
            subprocess.Popen([sys.executable, str(workspace/'update_installer.py'), '--root', str(self.directory),
                              '--workspace', str(workspace), '--pid', str(os.getpid())],
                             cwd=workspace, creationflags=getattr(subprocess, 'CREATE_NO_WINDOW', 0))
        except Exception as exc:
            self.busy = False; self.status.set('无法开始安装：'+str(exc)); return
        self.status.set('校验完成，正在退出并安装…')
        self.app.close()

    def poll(self):
        if self.app.closing: return
        while True:
            try: kind, value = self.events.get_nowait()
            except queue.Empty: break
            if kind == 'checked':
                self.busy = False; payload, manual = value
                if payload:
                    self.pending = payload; self.status.set('发现新版本 v'+payload['version'].lstrip('v'))
                else: self.status.set('已是最新版本 v'+update.CURRENT_VERSION)
            elif kind == 'error':
                self.cancel_button.configure(state='disabled')
                self.busy = False; error, manual = value
                self.status.set('更新失败：'+error[:100])
                if manual:
                    self.modal = True
                    try: messagebox.showerror('在线更新', error, parent=self.root)
                    finally: self.modal = False
            elif kind == 'progress':
                if not self.cancel_download.is_set():
                    percent, current, total = value
                    self.status.set('下载 %d%% · %.1f / %.1f MB'%(percent, current/1048576, total/1048576))
            elif kind == 'cancelled':
                self.busy = False; self.cancel_button.configure(state='disabled')
                self.status.set('下载已取消，当前版本未改变')
            elif kind == 'downloaded':
                self.cancel_button.configure(state='disabled')
                if self.cancel_download.is_set():
                    self.busy = False; self.status.set('下载已取消，当前版本未改变')
                else: self.install(value)
        if self.pending and not self.blocked() and not self.running() and not self.app.notice_open and not self.app.closing:
            payload, self.pending = self.pending, None
            self.offer(payload)
        self.root.after(150, self.poll)
