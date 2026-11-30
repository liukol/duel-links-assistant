"""Version-specific startup announcement and local dismissal preference."""
import json
import logging
import tkinter as tk
from tkinter import ttk, messagebox
from ui_theme import configure_dialog

VERSION = 'v0.5.29 · 2026.11.30'
NOTICE_ID = 'v0.5.29-character-switch'
BODY = 'v0.5.29 更新内容\n\n- 修复自动换角时将蓝色头像误判为选中框，导致角色列表暂停的问题。\n- 补读被头像干扰的等级标签，避免跳过下一位符合条件的角色。\n- 同步近期蓝门各世界的角色名称和入口识别，以及窗口识别修复。\n- 已实测红门任务从检查点恢复、切换至 Go鬼冢并正常结算。'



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
    popup.configure(background='#191b2e')
    configure_dialog(popup,root,580,440,(460,380))
    tk.Label(popup, text='决斗链接助手 · 更新公告', bg='#191b2e', fg='#ffffff',
             font=('Microsoft YaHei UI', 17, 'bold')).pack(anchor='w', padx=24, pady=(22, 6))
    tk.Label(popup, text=VERSION, bg='#191b2e', fg='#c4b5fd',
             font=('Microsoft YaHei UI', 11)).pack(anchor='w', padx=24, pady=(0, 14))
    footer = tk.Frame(popup, bg='#191b2e')
    footer.pack(side='bottom', fill='x', padx=24, pady=18)
    body = tk.Frame(popup, bg='#191b2e')
    body.pack(fill='both', expand=True, padx=24)
    text = tk.Text(body, wrap='word', bg='#151725', fg='#e9eaf6', relief='flat',
                   font=('Microsoft YaHei UI', 10), padx=14, pady=12, spacing3=6)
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
    button = ttk.Button(footer, text='关闭', command=close)
    button.pack(side='right')
    popup.protocol('WM_DELETE_WINDOW', close)
    popup.bind('<Escape>', lambda event: close())
    popup.grab_set(); button.focus_set()
