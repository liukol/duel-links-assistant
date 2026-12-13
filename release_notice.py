"""Version-specific startup announcement and local dismissal preference."""
import json
import logging
import tkinter as tk
from tkinter import ttk, messagebox
from ui_theme import configure_dialog, px

VERSION = 'v0.5.33 · 2026.12.13'
NOTICE_ID = 'v0.5.33'
BODY = '新增游城十代角色对战和收益分析，优化融合、连锁、攻击选点和任务中断恢复。角色对战需要游戏保持前台，含此任务的队列会关闭战斗辅助、动画加速和角色扫描。'


def should_show(path):
    try:
        return json.loads(path.read_text(encoding='utf-8')).get('dismissed_version') != NOTICE_ID
    except (OSError, ValueError, AttributeError):
        return True


def remember_dismissal(path):
    temporary = path.with_suffix('.tmp')
    temporary.write_text(json.dumps({'dismissed_version': NOTICE_ID}, ensure_ascii=False), encoding='utf-8')
    temporary.replace(path)


def show_notice(root, path, on_closed):
    """Keep startup gated until dismissed; closing alone never saves a preference."""
    if not should_show(path):
        on_closed()
        return
    popup = tk.Toplevel(root)
    popup.title('版本更新公告')
    popup.transient(root)
    popup.configure(background='#090f1d')
    configure_dialog(popup,root,530,300,(460,260))
    tk.Label(popup, text='决斗链接助手 · 更新公告', bg='#090f1d', fg='#edf5ff',
             font=('Microsoft YaHei UI', -px(root,21), 'bold')).pack(anchor='w', padx=24, pady=(22, 6))
    tk.Label(popup, text=VERSION, bg='#090f1d', fg='#57e3fa',
             font=('Microsoft YaHei UI', -px(root,15))).pack(anchor='w', padx=24, pady=(0, 14))
    footer = tk.Frame(popup, bg='#090f1d')
    footer.pack(side='bottom', fill='x', padx=24, pady=18)
    body = tk.Frame(popup, bg='#090f1d')
    body.pack(fill='both', expand=True, padx=24)
    text = tk.Text(body, wrap='word', bg='#121e32', fg='#edf5ff', relief='flat',
                   font=('Microsoft YaHei UI', -px(root,14)), padx=14, pady=12, spacing3=6)
    scroll = ttk.Scrollbar(body, command=text.yview)
    text.configure(yscrollcommand=scroll.set)
    scroll.pack(side='right', fill='y'); text.pack(fill='both', expand=True)
    text.insert('1.0', BODY); text.configure(state='disabled')
    finished = False

    def close(remember=False):
        nonlocal finished
        if finished:
            return
        if remember:
            try:
                remember_dismissal(path)
            except OSError as exc:
                logging.warning('无法保存更新公告偏好：%s', exc)
                messagebox.showerror('保存失败', '无法保存偏好，请检查脚本目录的写入权限。', parent=popup)
                return
        finished = True
        popup.grab_release(); popup.destroy(); on_closed()

    ttk.Button(footer, text='此版本不再提示', command=lambda: close(True)).pack(side='left')
    button = ttk.Button(footer, text='关闭', style='Accent.TButton', command=close)
    button.pack(side='right')
    popup.protocol('WM_DELETE_WINDOW', close)
    popup.bind('<Escape>', lambda event: close())
    popup.grab_set(); button.focus_set()
