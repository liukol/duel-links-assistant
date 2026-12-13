"""Small task settings panel and asynchronous launch checks."""
import copy
import os
import threading
import tkinter as tk
from tkinter import ttk, messagebox
from ui_theme import configure_dialog
from session_tools import Checkpoint, DEFAULT_LIMITS, DEFAULT_RECOVERY, checkpoint_summary, preset


class ReliabilityUI:
    def __init__(self, app, parent, plan, directory):
        self.app, self.root, self.directory = app, app.root, directory
        self.limits = copy.deepcopy(plan.get('session_limits', DEFAULT_LIMITS))
        self.recovery = copy.deepcopy(plan.get('recovery', DEFAULT_RECOVERY))
        self.checkpoint = Checkpoint(directory)
        self.busy = False
        self.generation = 0
        self.window = None
        self.finish_window = None
        bar = ttk.Frame(parent); bar.pack(fill='x', pady=(8, 2))
        for text, command in (('任务设置…', self.settings), ('运行自检', self.inspect),
                              ('继续上次任务', self.resume), ('导出诊断', self.diagnostics)):
            ttk.Button(bar, text=text, command=command).pack(side='left', padx=(0, 6))

    def running(self):
        return bool(self.busy or (self.app.worker and self.app.worker.is_alive()))

    def options(self):
        return {'session_limits':copy.deepcopy(self.limits), 'recovery':copy.deepcopy(self.recovery)}

    def settings(self):
        if self.running():
            messagebox.showinfo('任务设置', '请先停止任务，再调整预设和结束条件。', parent=self.root); return
        if self.window and self.window.winfo_exists(): self.window.lift(); return
        win = self.window = tk.Toplevel(self.root); win.title('任务设置')
        configure_dialog(win, self.root, 550, 410, (520, 391))
        box = ttk.Frame(win, padding=20); box.pack(fill='both', expand=True)
        box.columnconfigure(1,weight=1)
        ttk.Label(box, text='任务预设', style='Muted.TLabel').grid(row=0, column=0, sticky='w', pady=8)
        selection = tk.StringVar(value='每日清理')
        ttk.Combobox(box, textvariable=selection, values=('每日清理','活动 Boss','角色练级'), state='readonly', width=18).grid(row=0,column=1,sticky='ew',padx=10,pady=4)
        def use_preset():
            try:
                plan = preset(selection.get(), self.app.snapshot())
                self.app.remember_queue()
                self.app.tasks = plan['tasks']; self.app.loop.set(plan['loop'])
                self.app.scan_roster_on_start.set(plan['scan_roster_on_start'])
                training = plan['character_training']
                self.app.target.set(str(training['target_level'])); self.app.switch.set(training['switch_characters'])
                self.app.test_switch_limit.set(str(training['test_switch_limit']))
                self.limits = plan['session_limits']; self.app.refresh()
                minutes.set('0'); duels.set('0'); action.set('通知')
                self.app.task_status.set('已载入预设：'+selection.get()+'；保存设置后开始')
            except Exception as exc: messagebox.showerror('预设', str(exc), parent=win)
        ttk.Button(box, text='载入', command=use_preset).grid(row=0, column=2, padx=8)
        minutes = tk.StringVar(value=str(self.limits['minutes']))
        duels = tk.StringVar(value=str(self.limits['duels']))
        for row, title, var in ((1,'总耗时（分钟）',minutes),(2,'累计结算（场）',duels)):
            ttk.Label(box,text=title).grid(row=row,column=0,sticky='w',pady=9)
            ttk.Entry(box,textvariable=var,width=20).grid(row=row,column=1,sticky='ew',padx=10,pady=4)
            ttk.Label(box,text='0 不限',style='Muted.TLabel').grid(row=row,column=2)
        ttk.Label(box,text='满足任一条件后，完成当前战斗再停止；耗时包含等待与暂停。',style='Muted.TLabel',wraplength=480).grid(row=3,column=0,columnspan=3,sticky='w',pady=8)
        actions = {'通知':'notify','关闭游戏':'close_game','电脑睡眠':'sleep'}
        action = tk.StringVar(value=next(k for k,v in actions.items() if v==self.limits['on_complete']))
        ttk.Label(box,text='完成后').grid(row=4,column=0,sticky='w',pady=9)
        ttk.Combobox(box,textvariable=action,values=list(actions),state='readonly',width=18).grid(row=4,column=1,sticky='ew',padx=10,pady=4)
        enabled = tk.BooleanVar(value=self.recovery['enabled']); attempts=tk.StringVar(value=str(self.recovery['attempts']))
        ttk.Checkbutton(box,text='异常自动恢复',variable=enabled).grid(row=5,column=0,sticky='w',pady=10)
        ttk.Spinbox(box,textvariable=attempts,from_=1,to=10,width=18).grid(row=5,column=1,sticky='ew',padx=10,pady=4)
        ttk.Label(box,text='最多重试次数').grid(row=5,column=2)
        ttk.Label(box,text='等级目标使用主界面的角色训练设置。关闭游戏或睡眠前有 30 秒可取消。',style='Muted.TLabel',wraplength=480).grid(row=6,column=0,columnspan=3,sticky='w',pady=10)
        def save():
            try:
                options = {'session_limits':dict(minutes=int(minutes.get()),duels=int(duels.get()),on_complete=actions[action.get()]),
                           'recovery':dict(enabled=enabled.get(),attempts=int(attempts.get()))}
                from session_tools import validate_options
                validate_options(options)
                from task_queue import save_plan
                plan = self.app.snapshot(); plan.update(options)
                save_plan(self.app.plan_path, plan)
                self.app.mark_saved(plan)
                self.limits, self.recovery = options['session_limits'], options['recovery']
                win.destroy()
            except Exception as exc: messagebox.showerror('设置未保存',str(exc),parent=win)
        ttk.Button(box,text='保存',style='Accent.TButton',command=save).grid(row=7,column=2,sticky='e',pady=6)
        win.grab_set()

    def inspect(self):
        if self.running(): return
        try:
            from duel_assist import load_config
            self.launch(self.app.snapshot(), load_config(self.app.config_path), inspect_only=True)
        except Exception as exc: messagebox.showerror('自检',str(exc),parent=self.root)

    def launch(self, plan, base, resume=None, inspect_only=False):
        if self.busy: return
        self.cancel_completion()
        self.generation += 1
        generation = self.generation
        self.busy = True; self.app.start_button.configure(state='disabled')
        self.app.set_queue_locked(True)
        self.app.status.set('正在自检窗口、权限和版本…')
        def work():
            try:
                from preflight import check
                rows = check(self.directory, base, plan)
            except Exception as exc:
                rows = [dict(ok=False,label='自检失败',hint=str(exc))]
            self.app.events.put(('preflight_done', (rows, plan, base, resume, inspect_only, generation)))
        threading.Thread(target=work,daemon=True).start()

    def cancel_launch(self):
        self.generation += 1
        if self.busy:
            self.busy = False
            self.app.set_queue_locked(False)
            self.app.start_button.configure(state='normal')
            self.app.status.set('已取消启动')

    def checked(self, value):
        rows, plan, base, resume, inspect_only, generation = value
        if generation != self.generation:return
        self.busy = False; self.app.start_button.configure(state='normal')
        self.app.set_queue_locked(False)
        if self.app.closing: return
        from preflight import passed
        if passed(rows) and not inspect_only:
            self.app.start(prepared=(plan,base,resume)); return
        self.app.status.set('自检通过' if passed(rows) else '自检未通过 · 请处理下列问题')
        win = tk.Toplevel(self.root); win.title('运行自检')
        configure_dialog(win,self.root,660,540,(560,460))
        box=ttk.Frame(win,padding=18);box.pack(fill='both',expand=True)
        for row in rows:
            text=('提示' if row.get('warning') else '通过' if row['ok'] else '需处理')+' · '+row['label']
            if not row['ok']:text+='\n'+row.get('hint','')
            ttk.Label(box,text=text,wraplength=560).pack(anchor='w',pady=6)
        actions=ttk.Frame(box);actions.pack(side='bottom',fill='x',pady=8)
        def restore():
            try:
                import win32gui,win32con
                from duel_assist import find_game_window
                hwnd=find_game_window(base['window']['title_contains'])
                if hwnd:win32gui.ShowWindow(hwnd,win32con.SW_RESTORE)
            except Exception as exc:messagebox.showerror('还原窗口',str(exc),parent=win)
        def disable_background():
            self.app.background_input.set(False)
            self.app.status.set('已关闭后台输入，重新自检后可开始')
        def disable_battle():
            self.app.pve_memory_win.set(False)
            self.app.custom_assessment.update(enabled=False,requested_enabled=False)
            self.app.assessment_summary.set(self.app.assessment_label())
            self.app.status.set('已关闭战斗辅助，重新自检后可开始')
        def recheck():
            win.destroy();self.inspect()
        if not passed(rows):
            for label,command in (('还原游戏窗口',restore),('关闭后台输入',disable_background),('关闭战斗辅助',disable_battle)):
                ttk.Button(actions,text=label,command=command).pack(side='left',padx=3)
        ttk.Button(actions,text='重新检测',command=recheck).pack(side='right')
        ttk.Button(box,text='关闭',command=win.destroy).pack(side='bottom',anchor='e')

    def resume(self):
        if self.running() or self.app.updates.blocked() or self.app.notice_open: return
        saved=self.checkpoint.load()
        if not saved:
            messagebox.showinfo('继续任务','没有可恢复的进度。',parent=self.root);return
        if self.app.editor_window.winfo_viewable() or self.app.assessment_editor_open():
            messagebox.showinfo('继续任务','请先关闭编辑窗口。',parent=self.root)
            return
        text=f"{checkpoint_summary(saved)}，累计结算 {saved['total_duels']} 场。\n将载入上次的队列和设置，未确认的战斗不计入进度。"
        action=saved['plan']['session_limits']['on_complete']
        if action!='notify':
            text+='\n完成后将'+{'sleep':'让电脑睡眠','close_game':'关闭游戏'}[action]+'。'
        if not messagebox.askyesno('继续上次任务',text+'\n继续任务吗？',parent=self.root):return
        try:
            from duel_assist import load_config
            self.launch(saved['plan'],load_config(self.app.config_path),resume=saved)
        except Exception as exc:messagebox.showerror('继续任务',str(exc),parent=self.root)

    def diagnostics(self):
        if getattr(self,'exporting',False):return
        screenshots=messagebox.askyesno('导出诊断','是否附带最近两张诊断截图？\n截图可能包含游戏昵称；选择“否”仅导出日志和环境信息。',parent=self.root)
        self.exporting=True
        def work():
            try:
                from export_diagnostics import export
                self.app.events.put(('diagnostics_done',(str(export(self.directory,screenshots)),None)))
            except Exception as exc:self.app.events.put(('diagnostics_done',('',str(exc))))
        threading.Thread(target=work,daemon=True).start()

    def cancel_completion(self):
        if self.finish_window and self.finish_window.winfo_exists():self.finish_window.destroy()
        self.finish_window=None

    def completed(self):
        runner=self.app.runner
        if not runner or not runner.completed_naturally or self.app.closing:return
        self.root.bell()
        action=runner.plan['session_limits']['on_complete']
        win=self.finish_window=tk.Toplevel(self.root);win.title('任务已完成')
        configure_dialog(win,self.root,470,210,(420,200))
        message=tk.StringVar(value=runner.stop_reason or '本轮任务已完成')
        ttk.Label(win,textvariable=message,wraplength=420,padding=20).pack(fill='both',expand=True)
        ttk.Button(win,text='关闭' if action=='notify' else '取消操作',command=self.cancel_completion).pack(pady=12)
        win.protocol('WM_DELETE_WINDOW',self.cancel_completion)
        if action=='notify':return
        def tick(left):
            if self.finish_window is not win or not win.winfo_exists():return
            if self.app.closing or (self.app.worker and self.app.worker.is_alive()) or self.app.idle_pve.thread and self.app.idle_pve.thread.is_alive():
                self.cancel_completion();return
            message.set(f"任务已完成 · {left} 秒后"+('请求关闭游戏' if action=='close_game' else '让电脑睡眠'))
            if left:win.after(1000,lambda:tick(left-1));return
            self.cancel_completion()
            try:
                if action=='close_game':
                    import win32gui, win32con
                    from duel_assist import find_game_window
                    hwnd=find_game_window(runner.base['window']['title_contains'])
                    if hwnd:win32gui.PostMessage(hwnd,win32con.WM_CLOSE,0,0)
                else:
                    import ctypes
                    if not ctypes.WinDLL('powrprof').SetSuspendState(False,False,False):raise OSError('系统未接受睡眠请求')
            except Exception as exc:messagebox.showerror('完成后操作',str(exc),parent=self.root)
        tick(30)
