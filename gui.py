"""Editable task list and worker control panel."""
import argparse
import ctypes
import copy
import json
import logging
import queue
import threading
import time
import tkinter as tk
from tkinter import ttk, messagebox
from pathlib import Path
from ui_theme import Wallpaper, apply_theme, style_title_bars
import hotkey_settings as shortcuts
from character_names import GATE_WORLDS, game_display_name, gate_characters, verify_character_name
from release_notice import VERSION, show_notice
from update_ui import UpdateUI
from duel_assist import GATE_LEVELS, ROOT, GameWindow, live_session_lock, load_config
from window_layout import WINDOW_RESOLUTIONS, change_game_display
from task_queue import KINDS, TaskRunner, load_plan, save_plan, task_config, validate_plan

class QueueHandler(logging.Handler):
    def __init__(self, events):
        super().__init__()
        self.events = events
        self.setFormatter(logging.Formatter('%(asctime)s %(message)s', '%H:%M:%S'))
    def emit(self, record):
        self.events.put(('log', self.format(record)))

class AssistantUI:
    def __init__(self, root, config_path, autostart=False, force_cleanup=True, resume_boss_duels=0, idle_pve=False):
        self.root, self.config_path = root, config_path
        self.plan_path = ROOT / 'task_plan.json'
        plan = load_plan(self.plan_path)
        self.tasks = copy.deepcopy(plan['tasks'])
        self.events = queue.Queue()
        self.runner = self.worker = None
        from animation_speed import AnimationSpeed
        self.animation_controller = AnimationSpeed()
        from idle_pve import IdlePve
        self.idle_pve = IdlePve()
        self.resume_boss_duels = resume_boss_duels
        self.closing = False
        self.started_at = self.last_status_at = 0
        self.tab_down = self.stop_key_down = False
        self.shortcuts=shortcuts.load(ROOT)
        self.shortcut_dialog=None
        self.notice_open = True
        root.title('DL 决斗链接助手 ' + VERSION.split(' · ')[0])
        try:
            self.app_icon=tk.PhotoImage(file=str(ROOT/'assets'/'app_icon.png'))
            root.iconphoto(True,self.app_icon)
        except tk.TclError:
            pass
        width = min(920, max(720, root.winfo_screenwidth()-60))
        height = min(940, max(600, root.winfo_screenheight()-120))
        scaling = min(float(root.tk.call('tk', 'scaling')), 1.8, 1.8*height/940)
        root.tk.call('tk', 'scaling', scaling)
        root.geometry(f'{width}x{height}+20+30')
        root.minsize(min(860,width), min(650,height))
        style = ttk.Style(); apply_theme(style)
        style_title_bars(root)
        root.configure(background='#201f1d')
        footer = ttk.Frame(root, padding=(16, 10), style='Footer.TFrame')
        footer.pack(side='bottom', fill='x')
        viewport = tk.Canvas(root, background='#201f1d', highlightthickness=0, yscrollincrement=24)
        page_scroll = ttk.Scrollbar(root, orient='vertical', command=viewport.yview)
        page_scroll.pack(side='right', fill='y')
        viewport.pack(side='left', fill='both', expand=True)
        viewport.configure(yscrollcommand=page_scroll.set)
        frame = ttk.Frame(viewport, padding=16)
        content = viewport.create_window(0, 0, window=frame, anchor='nw')
        frame.bind('<Configure>', lambda event: viewport.configure(scrollregion=viewport.bbox(content)))
        viewport.bind('<Configure>', lambda event: viewport.itemconfigure(content, width=event.width))
        def scroll_page(event):
            if not isinstance(event.widget, (tk.Text, ttk.Treeview, ttk.Combobox)):
                viewport.yview_scroll(-int(event.delta / 120), 'units')
                # Scrolling reuses existing backdrop images; never rebuild them here.
        root.bind('<MouseWheel>', scroll_page)
        self.wallpaper = Wallpaper(root, ROOT)
        self.wallpaper.shortcut_text=self.shortcut_text()
        self.wallpaper.canvas = tk.Canvas(frame, height=112, background='#201f1d', highlightthickness=0)
        self.wallpaper.canvas.pack(fill='x')
        self.wallpaper.canvas.bind('<Configure>', self.wallpaper.draw)
        self.wallpaper.install_background(viewport)
        training = plan['character_training']
        self.target=tk.StringVar(value=str(training['target_level']))
        self.switch=tk.BooleanVar(value=training['switch_characters'])
        self.test_switch_limit=tk.StringVar(value=str(training.get('test_switch_limit',0)))
        global_editor=ttk.LabelFrame(frame,text='角色训练',padding=8)
        global_editor.pack(fill='x',pady=6)
        ttk.Label(global_editor,text='切换等级（0满级）').pack(side='left')
        ttk.Entry(global_editor,textvariable=self.target,width=5).pack(side='left',padx=6)
        self.switch_widget=ttk.Checkbutton(global_editor,text='达标自动切换',variable=self.switch)
        self.switch_widget.pack(side='left',padx=6)
        ttk.Label(global_editor,text='切换次数（0不限）').pack(side='left',padx=6)
        ttk.Entry(global_editor,textvariable=self.test_switch_limit,width=5).pack(side='left')
        columns = ('kind','opponent','challenge','limit','duration','interval','reward')
        self.status = tk.StringVar(value='就绪')
        self.task_status = tk.StringVar(value='等待开始任务')
        overview = tk.Frame(frame,bg='#302e29',padx=14,pady=9)
        overview.pack(fill='x',before=global_editor,pady=(6,0))
        tk.Label(overview,textvariable=self.task_status,bg='#302e29',fg='#f3ead9',
                 font=('Microsoft YaHei UI',12,'bold'),anchor='w',wraplength=780).pack(fill='x')
        tk.Label(overview,textvariable=self.status,bg='#302e29',fg='#d6cbb7',
                 anchor='w',wraplength=780).pack(fill='x')
        queue_bar=tk.Frame(frame,bg='#302e29')
        queue_bar.pack(fill='x',pady=(8,0),before=global_editor)
        tk.Label(queue_bar,text='任务队列',bg='#e3c48b',fg='#28251e',font=('Microsoft YaHei UI',11,'bold'),padx=14,pady=4).pack(side='left')
        self.queue_count=tk.StringVar()
        tk.Label(queue_bar,textvariable=self.queue_count,bg='#302e29',fg='#d6cbb7',padx=12).pack(side='right')

        self.table = ttk.Treeview(frame,columns=columns,show='headings',height=3,selectmode='browse')
        for name,label,width in zip(columns,('任务','蓝门对手','挑战等级','每轮场数','每轮分钟','清理间隔(分)','奖励倍率'),(85,145,82,78,78,88,72)):
            self.table.heading(name,text=label); self.table.column(name,width=width,anchor='center')
        self.table.pack(fill='x',pady=(0,8),before=global_editor); self.table.bind('<<TreeviewSelect>>',self.select_task)
        self.table.bind('<ButtonRelease-1>',lambda event: self.toggle_editor() if self.table.identify_row(event.y) and not self.editor_panel.winfo_manager() else None)
        editor=ttk.LabelFrame(frame,text='任务编辑',padding=10); editor.pack(fill='x')
        self.kind=tk.StringVar(value='刷蓝门')
        self.limit=tk.StringVar(value='10'); self.duration=tk.StringVar(value='0'); self.interval=tk.StringVar(value='30')
        self.reward=tk.StringVar(value='3')
        self.editor_widgets = {}
        for i,(label,var) in enumerate([('类型',self.kind),('每轮场数',self.limit),('每轮分钟(0不限)',self.duration),('清理间隔(分钟)',self.interval)]):
            ttk.Label(editor,text=label).grid(row=0,column=i,sticky='w',padx=4)
            widget=ttk.Combobox(editor,textvariable=var,values=list(KINDS.values()),state='readonly',width=12) if i==0 else ttk.Entry(editor,textvariable=var,width=14)
            widget.grid(row=1,column=i,sticky='ew',padx=4,pady=4); editor.columnconfigure(i,weight=1)
            self.editor_widgets[('kind','limit','duration','interval')[i]] = widget
        ttk.Label(editor,text='奖励倍率').grid(row=4,column=0,sticky='w')
        self.reward_widget=ttk.Combobox(editor,textvariable=self.reward,values=('1','2','3'),state='readonly',width=8)
        self.reward_widget.grid(row=4,column=1,sticky='w')
        self.challenge_label = ttk.Label(editor,text='挑战等级')
        self.challenge_label.grid(row=4,column=2,sticky='w',padx=4)
        self.challenge_widget = ttk.Combobox(editor,values=('沿用游戏', *GATE_LEVELS),
                                             state='readonly',width=12)
        self.challenge_widget.grid(row=4,column=3,sticky='w',padx=4)
        self.challenge_widget.current(0)
        self.gate_world = tk.StringVar()
        self.gate_character = tk.StringVar()
        self.gate_picker = ttk.Frame(editor)
        self.gate_picker.grid(row=2,column=0,columnspan=4,sticky='ew',pady=(4,0))
        ttk.Label(self.gate_picker,text='世界').grid(row=0,column=0,sticky='w',padx=4)
        self.gate_world_widget = ttk.Combobox(self.gate_picker,textvariable=self.gate_world,
                                             state='readonly',width=23,
                                             values=['默认传送门', *(label for label,_ in GATE_WORLDS.values())])
        self.gate_world_widget.grid(row=0,column=1,sticky='ew',padx=(4,16))
        self.gate_world_widget.bind('<<ComboboxSelected>>',self.update_gate_characters)
        ttk.Label(self.gate_picker,text='对手').grid(row=0,column=2,sticky='w',padx=4)
        self.gate_character_widget = ttk.Combobox(self.gate_picker,textvariable=self.gate_character,
                                                 state='disabled',width=25)
        self.gate_character_widget.grid(row=0,column=3,sticky='ew',padx=4)
        self.gate_picker.columnconfigure(1,weight=1)
        self.gate_picker.columnconfigure(3,weight=1)
        self.load_gate_target(None)
        self.kind.trace_add('write',self.update_editor_fields)
        self.update_editor_fields()
        ttk.Label(editor,text='Boss顺序：自己的 → 特殊救援 → 普通救援；自己的Boss会消耗活动道具。').grid(row=3,column=0,columnspan=5,sticky='w',pady=3)
        edits=ttk.Frame(frame); edits.pack(fill='x',pady=8); self.edit_buttons=[]
        for label,command in [('添加任务',self.add_task),('更新选中',self.update_task),('上移',lambda:self.move_task(-1)),('下移',lambda:self.move_task(1)),('删除选中',self.remove_task),('保存列表',self.save)]:
            button=ttk.Button(edits,text=label,command=command); button.pack(side='left',fill='x',expand=True,padx=(0,5)); self.edit_buttons.append(button)
        self.editor_panel = editor
        self.editor_actions = edits
        editor.pack_forget()
        self.editor_toggle = ttk.Button(queue_bar,text='编辑任务',command=self.toggle_editor)
        self.editor_toggle.pack(side='right',padx=4,pady=2)
        self.tray = None
        self.exit_dialog = None
        self.settings_window = tk.Toplevel(root)
        self.settings_window.withdraw()
        self.settings_window.title('助手设置')
        self.settings_window.configure(background='#201f1d')
        self.settings_window.transient(root)
        self.settings_window.protocol('WM_DELETE_WINDOW',self.settings_window.withdraw)
        settings_tabs=ttk.Notebook(self.settings_window)
        settings_tabs.pack(fill='both',expand=True,padx=10,pady=10)
        ttk.Button(queue_bar,text='设置',command=self.open_settings).pack(side='right',padx=4,pady=2)

        task_page=ttk.Frame(settings_tabs,padding=12)
        battle_page=ttk.LabelFrame(frame,text='战斗辅助',padding=(10,6))
        battle_page.pack(fill='x',before=global_editor,pady=(0,6))
        display_page=ttk.Frame(settings_tabs,padding=12)
        appearance = ttk.Frame(display_page); appearance.pack(fill='x', pady=4)
        ttk.Label(appearance, text='背景设置').pack(side='left')
        ttk.Button(appearance, text='默认配色', command=self.wallpaper.restore).pack(side='right')
        ttk.Button(appearance,text='快捷键',command=self.edit_shortcuts).pack(side='right',padx=5)
        ttk.Button(appearance, text='导入背景', command=self.wallpaper.choose).pack(side='right', padx=5)
        self.updates = UpdateUI(self, ROOT, display_page)
        self.opacity = tk.DoubleVar(value=self.wallpaper.opacity)
        ttk.Label(appearance, text='遮罩').pack(side='left', padx=(12,3))
        opacity_slider = ttk.Scale(appearance, from_=.55, to=1.0, variable=self.opacity, length=90,
                                   command=lambda value:self.wallpaper.set_opacity(float(value)))
        opacity_slider.pack(side='left')
        opacity_slider.bind('<ButtonRelease-1>', lambda event:self.wallpaper.save())
        for page,title in ((task_page,'任务选项'),(display_page,'显示与后台')):
            settings_tabs.add(page,text=title)
        def fit_settings_page(event=None):
            page = settings_tabs.nametowidget(settings_tabs.select())
            settings_tabs.configure(height=page.winfo_reqheight())
        self.fit_settings_page = fit_settings_page
        settings_tabs.bind('<<NotebookTabChanged>>',fit_settings_page)
        # Tab contents use native colors; no wallpaper redraw is necessary.
        options=ttk.Frame(task_page); options.pack(fill='x',pady=5)
        self.loop=tk.BooleanVar(value=plan['loop']); self.fast=tk.BooleanVar(value=plan['fast']); self.force_cleanup=tk.BooleanVar(value=force_cleanup)
        for label,var in [('循环任务列表',self.loop),('快速点击',self.fast),('启动立即清路人',self.force_cleanup)]:
            ttk.Checkbutton(options,text=label,variable=var).pack(side='left',padx=(0,20))
        self.background_input=tk.BooleanVar(value=plan.get('background_input',False))
        from reliability_ui import ReliabilityUI
        self.reliability=ReliabilityUI(self,task_page,plan,ROOT)
        self.scan_roster_on_start=tk.BooleanVar(value=plan.get('scan_roster_on_start',True))
        ttk.Checkbutton(task_page,text='扫描角色并统计钻石',variable=self.scan_roster_on_start).pack(anchor='w',pady=3)
        display_controls = ttk.Frame(display_page)
        display_controls.pack(fill='x',pady=3)
        ttk.Label(display_controls,text='窗口分辨率').pack(side='left')
        try:
            size = load_config(config_path)['window']['target_client_size']
        except (OSError, ValueError, KeyError, TypeError):
            size = (1600,900)
        resolution = f'{size[0]}×{size[1]}'
        resolutions = tuple(dict.fromkeys([*(f'{w}×{h}' for w,h in WINDOW_RESOLUTIONS), resolution]))
        self.game_resolution = ttk.Combobox(display_controls,values=resolutions,state='readonly',width=12)
        self.game_resolution.set(resolution)
        self.game_resolution.pack(side='left',padx=6)
        ttk.Button(display_controls,text='应用窗口模式',
                   command=lambda:self.set_game_display(False)).pack(side='left',padx=3)
        ttk.Button(display_controls,text='无边框全屏',
                   command=lambda:self.set_game_display(True)).pack(side='left',padx=3)
        virtual_controls=ttk.Frame(display_page);virtual_controls.pack(fill='x',pady=3)
        ttk.Label(virtual_controls,text='虚拟屏幕：').pack(side='left')
        self.vdd_install_button=ttk.Button(virtual_controls,text='检测/安装',command=self.install_virtual_display)
        self.vdd_install_button.pack(side='left',padx=3)
        ttk.Button(virtual_controls,text='移入虚拟屏幕',command=lambda:self.move_game_display(True)).pack(side='left',padx=3)
        ttk.Button(virtual_controls,text='恢复主屏',command=lambda:self.move_game_display(False)).pack(side='left',padx=3)
        ttk.Checkbutton(display_page,text='后台操作（可遮挡，请勿最小化）',variable=self.background_input).pack(anchor='w',pady=3)
        self.animation_enabled=tk.BooleanVar(value=plan.get('animation_speed_enabled',False))
        self.animation_multiplier=tk.StringVar(value=str(plan.get('animation_speed_multiplier',1.5)))
        animation_row=ttk.Frame(battle_page); animation_row.pack(fill='x',pady=3)
        ttk.Checkbutton(animation_row,text='任务动画加速',variable=self.animation_enabled).pack(side='left')
        ttk.Combobox(animation_row,textvariable=self.animation_multiplier,values=('1.0','1.5','2.0','3.0'),state='readonly',width=5).pack(side='left',padx=6)
        ttk.Label(animation_row,text='倍 · 停止后恢复原速').pack(side='left')
        ttk.Button(animation_row,text='恢复原速',command=self.reset_animation_speed).pack(side='right')
        self.pve_memory_win=tk.BooleanVar(value=bool(plan.get('pve_memory_win',False) or plan.get('pve_score_10000',False)))
        self.pve_score_10000=self.pve_memory_win
        from assessment_custom import default_profile
        self.custom_assessment=copy.deepcopy(plan.get('custom_assessment',default_profile()))
        ttk.Checkbutton(battle_page,text='快速胜利 + 高分试验（统计值15000，非保证结算分）',variable=self.pve_memory_win).pack(anchor='w',pady=3)
        self.pve_memory_win.trace_add('write',lambda *_:self.configure_memory_switches())
        self.idle_button=ttk.Button(battle_page,text='开启 / 关闭独立PvE',command=self.toggle_idle_pve)
        self.idle_button.pack(anchor='w',pady=3)
        self.victory_mode=tk.StringVar(value='逆转试验：自动识别先后手' if plan.get('victory_mode')=='comeback' else '普通快速胜利')
        victory_row=ttk.Frame(battle_page);victory_row.pack(fill='x',pady=3)
        ttk.Label(victory_row,text='独立PvE胜利方式').pack(side='left')
        victory_box=ttk.Combobox(victory_row,textvariable=self.victory_mode,values=('普通快速胜利','逆转试验：自动识别先后手'),state='readonly',width=25)
        victory_box.pack(side='left',padx=6);victory_box.bind('<<ComboboxSelected>>',self.configure_victory_mode)
        ttk.Label(victory_row,text='仅独立模式生效').pack(side='left')
        custom_row=ttk.Frame(battle_page);custom_row.pack(fill='x',pady=4)
        ttk.Button(custom_row,text='自定义结算…',command=self.edit_assessment).pack(side='left')
        ttk.Button(custom_row,text='停用自定义',command=lambda:self.apply_assessment({**self.custom_assessment,'enabled':False,'requested_enabled':False})).pack(side='right')
        self.assessment_summary=tk.StringVar(value=self.assessment_label())
        ttk.Label(custom_row,textvariable=self.assessment_summary).pack(side='left',padx=8)
        controls=footer
        self.start_button=ttk.Button(controls,text='▶   开始任务',style='Accent.TButton',command=self.start)
        self.pause_button=ttk.Button(controls,text='暂停 / 恢复',command=self.pause,state='disabled')
        self.stop_button=ttk.Button(controls,text='停止任务',command=self.stop,state='disabled')
        for button in [self.start_button,self.pause_button,self.stop_button]: button.pack(side='left',fill='x',expand=True,padx=3)
        self.character=tk.StringVar(value='角色：等待游戏确认'); self.stats=tk.StringVar()
        self.gems=tk.StringVar(value='升级钻石：等待角色扫描（仅统计角色升级奖励）')
        panel=ttk.LabelFrame(frame,text='运行状态',padding=10); panel.pack(fill='x')
        for var in [self.character,self.stats,self.gems]: ttk.Label(panel,textvariable=var,wraplength=840).pack(anchor='w',pady=2)
        ttk.Label(frame,text='运行日志').pack(anchor='w',pady=(8,2))
        logs=ttk.Frame(frame); logs.pack(fill='both',expand=True)
        self.log=tk.Text(logs,height=9,wrap='word',state='disabled',font=('Consolas',10), background='#181816', foreground='#d6cbb7', insertbackground='white', relief='flat')
        scrollbar=ttk.Scrollbar(logs,command=self.log.yview); self.log.configure(yscrollcommand=scrollbar.set)
        self.log.pack(side='left',fill='both',expand=True); scrollbar.pack(side='right',fill='y')
        handler=QueueHandler(self.events); logging.getLogger().setLevel(logging.INFO); logging.getLogger().addHandler(handler)
        file_handler=logging.FileHandler(ROOT/'diagnostics/gui.log',encoding='utf-8'); file_handler.setFormatter(handler.formatter); logging.getLogger().addHandler(file_handler)
        self.refresh(); root.protocol('WM_DELETE_WINDOW',self.ask_exit); root.after(100,self.drain)
        root.bind('<Tab>', lambda event:'break' if 'Tab' in self.shortcuts.values() else None)
        root.after(80,self.poll_shortcuts)
        root.after(250,self.poll_animation_speed)
        def notice_closed():
            self.notice_open = False
            root.after(800, self.updates.startup)
            if autostart and not self.closing: root.after(600,self.start)
            elif idle_pve and not self.closing: root.after(600,self.toggle_idle_pve)
        root.after(200, lambda: show_notice(root, ROOT/'release_notice_state.json', notice_closed))
    def configure_victory_mode(self,event=None):
        mode='comeback' if self.victory_mode.get().startswith('逆转') else 'normal'
        if hasattr(self,'idle_pve'):self.idle_pve.configure_victory(mode)

    def assessment_label(self):
        profile=self.custom_assessment
        count=sum(row['enabled'] for row in profile['rows'])
        return f'自定义已开启 · {count}项（取代一万分预设）' if profile['enabled'] else '自定义关闭 · 使用原评分预设'

    def assessment_editor_open(self):
        editor=getattr(self,'assessment_editor',None)
        return bool(editor and editor.window.winfo_exists())

    def edit_assessment(self):
        if self.assessment_editor_open():
            self.assessment_editor.window.lift();return
        from assessment_simple_ui import AssessmentEditor
        self.assessment_editor=AssessmentEditor(self,self.root,self.custom_assessment,self.apply_assessment)

    def request_assessment_snapshot(self,callback,previous=False):
        if getattr(self,'assessment_read_busy',False):
            callback(None,'已有读取正在进行，请稍后重试');return
        self.assessment_read_busy=True
        def work():
            snapshot=error=None
            try:
                from assessment_custom import validate_snapshot,load_snapshot
                if previous:
                    snapshot=self.idle_pve.get_assessment_snapshot() if hasattr(self,'idle_pve') else None
                    if snapshot is None:snapshot=load_snapshot(ROOT/'diagnostics/last_assessment_snapshot.json')
                else:
                    from duel_assist import find_game_window
                    from pve_memory import DuelMemory
                    hwnd=find_game_window(load_config(self.config_path)['window']['title_contains'])
                    if not hwnd:raise ValueError('未找到唯一游戏窗口')
                    snapshot=DuelMemory(hwnd).read_assessment()
                    if snapshot is None:raise ValueError('当前没有可读取的战斗，请在对局或结算保留期间读取')
                snapshot=validate_snapshot(snapshot)
            except Exception as exc:error=str(exc)
            self.events.put(('assessment_snapshot',(callback,snapshot,error)))
        threading.Thread(target=work,daemon=True).start()

    def apply_assessment(self,profile):
        from assessment_custom import validate_profile
        profile=validate_profile(profile)
        from task_queue import load_plan,save_plan
        plan=load_plan(self.plan_path);plan['custom_assessment']=profile
        save_plan(self.plan_path,plan)
        self.custom_assessment=profile
        self.assessment_summary.set(self.assessment_label())
        if hasattr(self,'idle_pve'):self.idle_pve.configure_assessment(profile)
        if self.runner and self.worker and self.worker.is_alive():
            self.runner.plan['custom_assessment']=copy.deepcopy(profile)
            self.runner.base['custom_assessment']=copy.deepcopy(profile)
            if self.runner.assistant:self.runner.assistant.config['custom_assessment']=copy.deepcopy(profile)
            if hasattr(self.runner,'memory_worker'):self.runner.memory_worker.configure_assessment(profile)
        logging.info('自定义结算设置已应用：开关=%s，词条数=%s',profile['enabled'],sum(r['enabled'] for r in profile['rows']))

    def reset_animation_speed(self):
        self.animation_enabled.set(False)
        self.animation_controller.close()
        self.animation_controller.failed=False

    def poll_animation_speed(self):
        if self.closing:return
        self.sync_animation_speed()
        self.root.after(250,self.poll_animation_speed)

    def sync_animation_speed(self):
        try:
            from animation_speed import desired_rate
            rate=desired_rate(self.animation_enabled.get(),float(self.animation_multiplier.get()),self.runner,self.worker)
            if self.animation_enabled.get() and self.idle_pve.thread and self.idle_pve.thread.is_alive():
                from animation_speed import valid_rate
                rate=valid_rate(float(self.animation_multiplier.get()))
            if not self.animation_enabled.get():self.animation_controller.failed=False
            pid=self.animation_controller.pid
            if rate!=1.0:
                native=ctypes.WinDLL('user32',use_last_error=True)
                native.GetWindowThreadProcessId.argtypes=[ctypes.wintypes.HWND,ctypes.POINTER(ctypes.wintypes.DWORD)]
                process_id=ctypes.wintypes.DWORD()
                from duel_assist import find_game_window
                base=self.runner.base if self.runner else load_config(self.config_path)
                hwnd=find_game_window(base['window']['title_contains'])
                if not hwnd:raise RuntimeError('未找到游戏窗口，动画加速未写入')
                native.GetWindowThreadProcessId(hwnd,ctypes.byref(process_id))
                pid=process_id.value
                if not pid:raise RuntimeError('游戏窗口已失效，动画加速已关闭')
            self.animation_controller.update(pid,rate)
        except Exception as error:
            self.animation_enabled.set(False)
            self.animation_controller.close()
            logging.warning('动画加速关闭，任务继续：%s',error)

    def configure_memory_switches(self):
        quick,score=self.pve_memory_win.get(),self.pve_score_10000.get()
        self.idle_pve.configure(quick,score)
        if self.runner and self.worker and self.worker.is_alive():
            self.runner.configure_memory(quick,score)

    def toggle_idle_pve(self):
        if self.idle_pve.thread and self.idle_pve.thread.is_alive():
            if self.idle_pve.stop():self.status.set('独立PvE已关闭')
            return
        if self.worker and self.worker.is_alive():
            messagebox.showinfo('独立PvE','请先结束任务列表，再开启独立模式。',parent=self.root)
            return
        try:
            config=load_config(self.config_path);config['custom_assessment']=copy.deepcopy(self.custom_assessment)
            config['victory_mode']='comeback' if self.victory_mode.get().startswith('逆转') else 'normal'
            self.idle_pve.start(config,self.pve_memory_win.get(),self.pve_score_10000.get(),lambda text:self.events.put(('idle_status',text)))
        except Exception as error:messagebox.showerror('独立PvE',str(error),parent=self.root)

    def install_virtual_display(self):
        if getattr(self,'updates',None) and self.updates.blocked():return
        if self.worker and self.worker.is_alive():
            messagebox.showinfo('安装虚拟屏幕','请先停止任务，再安装或启用虚拟屏幕。',parent=self.root)
            return
        if getattr(self,'vdd_installing',False):return
        if not messagebox.askokcancel('安装虚拟显示驱动','将检测并按需安装内置的 Virtual Display Driver（约 130KB），并启用扩展屏幕。需要你手动确认管理员授权及 Windows 驱动安全提示。已有驱动不会重复安装。是否继续？',parent=self.root):return
        self.vdd_installing=True;self.vdd_install_button.configure(state='disabled')
        self.status.set('正在检测/安装虚拟屏幕；如有管理员或驱动安全提示，请手动确认…')
        def work():
            try:
                from virtual_display_installer import ensure_installed
                self.events.put(('vdd_install_done',(True,ensure_installed())))
            except Exception as error:self.events.put(('vdd_install_done',(False,str(error))))
        threading.Thread(target=work,daemon=True).start()
    def set_game_display(self,fullscreen):
        if (self.reliability.running() or getattr(self,'vdd_installing',False)
                or self.updates.busy or (self.idle_pve.thread and self.idle_pve.thread.is_alive())):
            messagebox.showinfo('游戏显示设置','请先结束当前任务、独立 PvE 或安装操作。',parent=self.root)
            return
        try:
            import virtual_display
            path = self.config_path or ROOT/'config.json'
            settings = load_config(path)['window']
            if not fullscreen:
                settings['target_client_size'] = [int(value) for value in self.game_resolution.get().split('×')]
            with live_session_lock(ROOT/'.live-session.lock'):
                hwnd, _, _ = virtual_display.game_window()
                game = GameWindow(hwnd,settings['client_layout'])
                width,height = change_game_display(game,settings,fullscreen,ROOT/'display_mode_state.json')
                if not fullscreen:
                    raw = json.loads(path.read_text(encoding='utf-8-sig'))
                    raw['window']['target_client_size'] = settings['target_client_size']
                    temporary = path.with_suffix('.display.tmp')
                    temporary.write_text(json.dumps(raw,ensure_ascii=False,indent=2)+'\n',encoding='utf-8')
                    temporary.replace(path)
            mode = '无边框全屏' if fullscreen else '窗口模式'
            self.status.set(f'游戏已切换为{mode} · {width}×{height}')
        except Exception as error:
            messagebox.showerror('游戏显示设置失败',str(error),parent=self.root)

    def move_game_display(self,hidden):
        if getattr(self,'vdd_installing',False):
            messagebox.showinfo('安装虚拟屏幕','请先完成当前驱动安装。',parent=self.root)
            return
        if self.worker and self.worker.is_alive():
            messagebox.showinfo('切换游戏屏幕','请先停止任务，切换屏幕后再开始，避免截图和窗口移动同时发生。',parent=self.root)
            return
        try:
            import virtual_display
            from duel_assist import live_session_lock
            from window_layout import enable_dpi_awareness
            enable_dpi_awareness()
            with live_session_lock(ROOT/'.live-session.lock'):
                if hidden:virtual_display.hide()
                else:virtual_display.restore()
            if hidden:self.background_input.set(True)
            self.status.set('游戏已移入虚拟屏幕；保持展开，开始任务即可后台运行' if hidden else '游戏已恢复主屏')
        except Exception as error:
            messagebox.showerror('切换游戏屏幕失败',str(error),parent=self.root)
    def refresh(self,selected=None):
        self.queue_count.set(f'共 {len(self.tasks)} 项')
        self.table.delete(*self.table.get_children())
        for i,t in enumerate(self.tasks):
            cleanup=t['kind']=='cleanup'
            boss=t['kind']=='boss'; limited=cleanup or boss
            target = t.get('gate_target') if t['kind']=='blue' else None
            opponent = '默认对手' if t['kind']=='blue' else '—'
            if target:
                opponent = f"{GATE_WORLDS[target['world']][0].split(' · ')[0]} / {game_display_name(target['character'],target['world'])}"
            self.table.insert('','end',iid=str(i),values=(KINDS[t['kind']],opponent,
                t.get('challenge_level','沿用游戏') if t['kind'] in ('blue','red') else '—','完整一轮' if cleanup else t['duel_limit'],'—' if limited else t['duration_minutes'] or '不限',t['interval_minutes'] if cleanup else '—','—' if boss else str(t.get('reward_multiplier',3))+'倍'))
        if selected is not None:self.table.selection_set(str(selected))
    def selected(self):
        selection=self.table.selection(); return int(selection[0]) if selection else None
    def update_gate_characters(self,event=None):
        index = self.gate_world_widget.current()
        world = tuple(GATE_WORLDS)[index-1] if index > 0 else None
        names = gate_characters(world) if world else ()
        self.gate_character_widget.configure(values=[game_display_name(name,world) for name in names],
                                             state='readonly' if names else 'disabled')
        self.gate_character.set('')

    def load_gate_target(self,target):
        if target is None:
            self.gate_world_widget.current(0)
        else:
            self.gate_world.set(GATE_WORLDS[target['world']][0])
        self.update_gate_characters()
        if target:
            self.gate_character.set(game_display_name(target['character'],target['world']))

    def update_editor_fields(self,*args):
        if self.kind.get()==KINDS['blue']:
            self.gate_picker.grid()
        else:
            self.gate_picker.grid_remove()
        if self.kind.get() in (KINDS['blue'],KINDS['red']):
            self.challenge_label.grid()
            self.challenge_widget.grid()
        else:
            self.challenge_label.grid_remove()
            self.challenge_widget.grid_remove()
        cleanup=self.kind.get()==KINDS['cleanup']
        boss=self.kind.get()==KINDS['boss']
        if not cleanup and self.limit.get()=='0':self.limit.set('10')
        for key in ('limit','duration'):
            self.editor_widgets[key].configure(state='disabled' if cleanup or (boss and key!='limit') else 'normal')
        self.editor_widgets['interval'].configure(state='normal' if cleanup else 'disabled')
        self.reward_widget.configure(state='disabled' if boss else 'readonly')
    def toggle_editor(self):
        if self.editor_panel.winfo_manager():
            self.editor_panel.pack_forget()
            self.editor_toggle.configure(text='编辑任务')
        else:
            self.editor_panel.pack(fill='x',before=self.editor_actions)
            self.editor_toggle.configure(text='收起编辑')

    def select_task(self,event=None):
        i=self.selected()
        if i is None:return
        t=self.tasks[i]; self.kind.set(KINDS[t['kind']]); self.limit.set(str(t['duel_limit'])); self.duration.set(str(t['duration_minutes'])); self.interval.set(str(t['interval_minutes']))
        self.reward.set(str(t.get('reward_multiplier',3)))
        level = t.get('challenge_level') if t['kind'] in ('blue','red') else None
        self.challenge_widget.current(GATE_LEVELS.index(level)+1 if level else 0)
        self.load_gate_target(t.get('gate_target') if t['kind']=='blue' else None)
    def edited(self):
        kind=next(k for k,v in KINDS.items() if v==self.kind.get())
        cleanup=kind=='cleanup'
        boss=kind=='boss'; limited=cleanup or boss
        task={'kind':kind,'target_level':39 if limited else int(self.target.get()),'duel_limit':0 if cleanup else int(self.limit.get()),'duration_minutes':0 if limited else float(self.duration.get()),'interval_minutes':float(self.interval.get()) if cleanup else 0 if boss else 30,'switch_characters':False if limited else self.switch.get()}
        task['reward_multiplier']=1 if boss else int(self.reward.get())
        choice = self.challenge_widget.current()
        if kind in ('blue','red') and choice > 0:
            task['challenge_level'] = GATE_LEVELS[choice-1]
        index = self.gate_world_widget.current()
        if kind == 'blue' and index > 0:
            world = tuple(GATE_WORLDS)[index-1]
            character = verify_character_name(self.gate_character.get(),world)
            task['gate_target'] = {'world':world, 'character':character}
        validate_plan({'loop':self.loop.get(),'fast':self.fast.get(),'tasks':[task]}); return task
    def add_task(self):
        if not self.editor_panel.winfo_manager():
            self.toggle_editor()
            self.editor_widgets['kind'].focus_set()
            return
        try:self.tasks.append(self.edited()); self.refresh(len(self.tasks)-1)
        except (ValueError,StopIteration) as e:messagebox.showerror('任务参数',str(e))
    def update_task(self):
        if not self.editor_panel.winfo_manager():
            self.toggle_editor()
            return
        i=self.selected()
        if i is None:return
        try:self.tasks[i]=self.edited(); self.refresh(i)
        except (ValueError,StopIteration) as e:messagebox.showerror('任务参数',str(e))
    def move_task(self,direction):
        i=self.selected()
        if i is None or not 0<=i+direction<len(self.tasks):return
        self.tasks[i],self.tasks[i+direction]=self.tasks[i+direction],self.tasks[i];self.refresh(i+direction)
    def remove_task(self):
        i=self.selected()
        if i is not None:self.tasks.pop(i);self.refresh()
    def snapshot(self):
        tasks=copy.deepcopy(self.tasks)
        i=self.selected()
        if i is not None:tasks[i]=self.edited()
        training={'target_level':int(self.target.get()),'switch_characters':self.switch.get(),
                  'test_switch_limit':int(self.test_switch_limit.get()) if hasattr(self,'test_switch_limit') else 0}
        plan=({'loop':self.loop.get(),'fast':self.fast.get(),'tasks':tasks,'character_training':training,'pve_memory_win':self.pve_memory_win.get(),'pve_score_10000':self.pve_score_10000.get(),'background_input':self.background_input.get(),'scan_roster_on_start':self.scan_roster_on_start.get() if hasattr(self,'scan_roster_on_start') else True,'animation_speed_enabled':self.animation_enabled.get(),'animation_speed_multiplier':float(self.animation_multiplier.get()),'custom_assessment':copy.deepcopy(self.custom_assessment),'victory_mode':'comeback' if self.victory_mode.get().startswith('逆转') else 'normal'})
        if hasattr(self,'reliability'):plan.update(self.reliability.options())
        validate_plan(plan)
        self.tasks=copy.deepcopy(plan['tasks'])
        self.refresh(i)
        return plan
    def save(self):
        try:save_plan(self.plan_path,self.snapshot());self.task_status.set('任务列表已保存，下次启动自动加载')
        except ValueError as e:messagebox.showerror('任务列表',str(e))
    def start(self, prepared=None):
        if prepared is None and getattr(getattr(self,'reliability',None),'busy',False):return
        if self.assessment_editor_open():
            self.assessment_editor.window.lift();return
        if getattr(self,'vdd_installing',False):
            messagebox.showinfo('安装虚拟屏幕','请先完成当前驱动安装，再开始任务。',parent=self.root)
            return
        if getattr(self,'notice_open',False) or (getattr(self,'updates',None) and self.updates.blocked()):return
        if self.worker and self.worker.is_alive():return
        try:
            if prepared is None:
                plan=self.snapshot();base=load_config(self.config_path)
                for task in plan['tasks']:task_config(base,task,plan['fast'],plan['character_training'])
                if self.reliability.checkpoint.load() and not messagebox.askyesno('开始新任务','有未完成的进度。开始新任务会替换它；如需续跑，请使用“继续上次任务”。',parent=self.root):return
                self.reliability.launch(plan,base)
                return
            plan,base,resume=prepared
            # Reflect the exact saved plan when resuming, not the current editor.
            if resume:
                self.tasks=copy.deepcopy(plan['tasks']); self.refresh()
                self.loop.set(plan['loop']); self.fast.set(plan['fast'])
                self.target.set(str(plan['character_training']['target_level']))
                self.switch.set(plan['character_training']['switch_characters'])
                self.test_switch_limit.set(str(plan['character_training']['test_switch_limit']))
                self.background_input.set(plan['background_input']); self.scan_roster_on_start.set(plan['scan_roster_on_start'])
                self.custom_assessment=copy.deepcopy(plan['custom_assessment'])
                self.pve_memory_win.set(plan['pve_memory_win'] or plan['pve_score_10000'])
                self.animation_enabled.set(plan['animation_speed_enabled']);self.animation_multiplier.set(str(plan['animation_speed_multiplier']))
                self.assessment_summary.set(self.assessment_label())
                self.reliability.limits=copy.deepcopy(plan['session_limits']);self.reliability.recovery=copy.deepcopy(plan['recovery'])
            if not self.idle_pve.stop():raise RuntimeError('独立PvE尚未结束，未启动任务，请稍后重试')
            for task in plan['tasks']:task_config(base,task,plan['fast'],plan['character_training'])
            save_plan(self.plan_path,plan); self.started_at=time.monotonic()
            self.runner=TaskRunner(base,plan,self.publish_status,lambda i,label:self.events.put(('task',(i,label))),self.force_cleanup.get())
            # The GUI's one key-edge poll handles idle start and active pause;
            # disabling the worker listener prevents a double toggle.
            self.runner.controls.listen_enabled = False
            self.runner.resume_state = resume
            self.runner.resume_boss_duels = self.resume_boss_duels
            self.resume_boss_duels = 0
            self.start_button.configure(state='disabled');self.pause_button.configure(state='normal');self.stop_button.configure(state='normal')
            for button in self.edit_buttons:button.configure(state='disabled')
            self.status.set('正在初始化…');self.worker=threading.Thread(target=self.run_worker,daemon=True);self.worker.start()
            self.animation_enabled.set(True)
            self.sync_animation_speed()
        except Exception as e:messagebox.showerror('配置错误',str(e))
    def run_worker(self):
        try:
            result=self.runner.run();self.events.put(('done',self.runner.stop_reason or ('本轮任务列表执行结束' if self.runner.completed_naturally else '已停止，进度已保存')))
        except Exception:logging.exception('任务执行失败');self.events.put(('done','运行失败，请查看日志'))

    def toggle_run(self):
        if self.worker and self.worker.is_alive():self.pause()
        else:self.start()

    def shortcut_text(self):
        return f"{self.shortcuts['toggle']} 开始 / 暂停    ·    {self.shortcuts['stop']} 停止"

    def edit_shortcuts(self):
        if self.shortcut_dialog is not None and self.shortcut_dialog.winfo_exists():
            self.shortcut_dialog.lift();return
        def apply(settings):
            self.shortcuts=shortcuts.save(ROOT,settings)
            self.tab_down=self.stop_key_down=True
            self.wallpaper.shortcut_text=self.shortcut_text();self.wallpaper.draw()
            self.status.set('快捷键已保存 · '+self.shortcut_text())
        self.shortcut_dialog=shortcuts.show_dialog(self.root,self.shortcuts,apply)

    def poll_shortcuts(self):
        if self.closing:return
        state=ctypes.windll.user32.GetAsyncKeyState
        toggle=shortcuts.pressed(self.shortcuts['toggle'],state)
        stop=shortcuts.pressed(self.shortcuts['stop'],state)
        focus=self.root.focus_get()
        blocked=bool(getattr(self,'notice_open',False) or self.assessment_editor_open()
            or (self.shortcut_dialog is not None and self.shortcut_dialog.winfo_exists())
            or (getattr(self,'updates',None) and self.updates.blocks_shortcut())
            or (focus is not None and (focus.winfo_toplevel()!=self.root or isinstance(focus,(tk.Entry,ttk.Entry,ttk.Combobox,ttk.Spinbox,tk.Text)))))
        if not blocked:
            if stop and not self.stop_key_down:
                self.reliability.cancel_launch()
                if self.runner:self.runner.controls.quit_requested=True
                if self.idle_pve.thread:self.idle_pve.cancel.set()
            elif toggle and not self.tab_down:self.toggle_run()
        self.tab_down,self.stop_key_down=toggle,stop
        self.root.after(80,self.poll_shortcuts)
    def publish_status(self,a):
        if time.monotonic()-self.last_status_at<.3:return
        self.last_status_at=time.monotonic();name=a.confirmed_character or '待确认';target=self.runner.plan['character_training']['target_level']
        verified=verify_character_name(name,a.reward_ledger.active_world if a.reward_ledger else None)
        display_name=(verified+'（名称已核对）') if verified else name+'（名称待核对）'
        self.events.put(('status',(a.hotkeys.paused,a.last_state.value,display_name,a.progress.data['levels'].get(name,'?'),target,a.action_count,a.duels_completed,a.cleanup_completed_duels,a.pause_reason or (f'第 {a.network_retry_count} 次重连' if a.last_state.value=='network_retry' else f'第 {a.title_reentry_attempts} 次登录' if a.last_state.value=='title_screen' else getattr(a,'memory_feature_warning','')))))
    def pause(self):
        if not self.runner:return
        keys=self.runner.controls
        if keys.paused and self.runner.assistant and not self.runner.assistant.roster_audit:
            try:
                self.runner.reload_base(load_config(self.config_path));a=self.runner.assistant;a.config=task_config(self.runner.base,self.runner.last_task,self.runner.plan['fast'],self.runner.plan['character_training']);a.input.background=a.config['background_input'];a.blue_training=a.config.get('task_training');a.event_boss=a.config.get('event_boss');a.global_training=a.config.get('character_training');a.visual_cache.clear()
            except Exception as e:self.events.put(('log',f'重新加载失败：{e}'));return
        keys.paused=not keys.paused
        if not keys.paused:keys.resume_generation+=1
        self.runner.pause_detail = 'user_pause' if keys.paused else ''
        self.status.set('已手动暂停 · 可恢复或停止' if keys.paused else '继续执行…')
    def stop(self):
        self.reliability.cancel_launch()
        if self.runner:
            if self.runner.controls.paused:self.runner.controls.quit_requested=True
            else:self.runner.stop_requested=True
        self.status.set('当前战斗结算后结束并统计；'+self.shortcuts['stop']+'立即停止')
    def open_settings(self):
        self.settings_window.update_idletasks()
        self.fit_settings_page()
        self.settings_window.deiconify()
        self.settings_window.lift()
        self.settings_window.focus_set()

    def restore_from_tray(self):
        self.root.deiconify()
        self.root.lift()
        self.root.focus_force()
        if self.tray:self.tray.hide()

    def minimize_to_tray(self):
        try:
            from tray_icon import TrayIcon
            if self.tray is None:
                self.tray = TrayIcon(self.root, ROOT/'assets/app.ico', self.restore_from_tray, self.exit_from_tray)
            self.tray.show()
        except Exception as error:
            messagebox.showerror('托盘图标创建失败',str(error),parent=self.root)
            return
        self.settings_window.withdraw()
        self.root.withdraw()

    def exit_from_tray(self):
        self.restore_from_tray()
        self.close()

    def ask_exit(self):
        if self.closing:return
        if self.exit_dialog and self.exit_dialog.winfo_exists():
            self.exit_dialog.lift()
            return
        win = self.exit_dialog = tk.Toplevel(self.root)
        win.title('关闭助手')
        win.transient(self.root)
        box=ttk.Frame(win,padding=18)
        box.pack(fill='both',expand=True)
        ttk.Label(box,text='关闭窗口后如何处理？',style='Section.TLabel').pack(anchor='w')
        ttk.Label(box,text='最小化到托盘时，当前任务会继续运行。').pack(anchor='w',pady=(6,16))
        buttons=ttk.Frame(box)
        buttons.pack(fill='x')
        def choose(action):
            win.destroy()
            action()
        tray_button=ttk.Button(buttons,text='最小化到托盘',style='Accent.TButton',command=lambda:choose(self.minimize_to_tray))
        tray_button.pack(side='left',padx=(0,6))
        ttk.Button(buttons,text='直接退出',command=lambda:choose(self.close)).pack(side='left')
        ttk.Button(buttons,text='取消',command=win.destroy).pack(side='right',padx=(6,0))
        win.bind('<Escape>',lambda event:win.destroy())
        win.update_idletasks()
        win.geometry(f'+{self.root.winfo_rootx()+(self.root.winfo_width()-win.winfo_width())//2}+{self.root.winfo_rooty()+(self.root.winfo_height()-win.winfo_height())//2}')
        win.grab_set()
        tray_button.focus_set()

    def close(self):
        self.reliability.cancel_launch()
        self.reliability.cancel_completion()
        self.idle_pve.stop()
        if getattr(self,'vdd_installing',False):
            messagebox.showinfo('安装虚拟屏幕','安装尚未完成，请先处理 Windows 安装提示或取消安装。',parent=self.root)
            return
        self.reset_animation_speed()
        if self.tray:
            self.tray.close()
            self.tray = None
        self.closing=True
        if self.runner:self.runner.controls.quit_requested=True
    def drain(self):
        now=time.monotonic()
        log_batch=[]
        if self.runner and now-getattr(self,'_last_summary_at',0)>=1:
            self._last_summary_at=now
            gems=self.runner.reward_ledger.summary()
            partial=' · 统计不完整' if gems['warnings'] or not gems['start_complete'] else ''
            self.gems.set(f"升级钻石：本次预计 +{gems['earned_level_gems']} · 待获得 {gems['remaining_level_gems']} · {gems['characters']} 个角色 · {gems['phase']}{partial}")
            if not self.runner.plan.get('scan_roster_on_start', True):
                self.gems.set('升级钻石：已关闭全角色扫描，本轮不计算全角色可获得钻石')
        deadline=time.monotonic()+0.008
        for _ in range(150):
            if time.monotonic()>=deadline:break
            try:kind,value=self.events.get_nowait()
            except queue.Empty:break
            if kind=='preflight_done':self.reliability.checked(value)
            elif kind=='diagnostics_done':
                self.reliability.exporting=False
                path,error=value
                if error:messagebox.showerror('诊断导出失败',error,parent=self.root)
                else:messagebox.showinfo('诊断已导出',path+'\n仅保存本地，未上传。',parent=self.root)
            elif kind=='vdd_install_done':
                self.vdd_installing=False;self.vdd_install_button.configure(state='normal')
                ok,message=value;self.status.set(message)
                (messagebox.showinfo if ok else messagebox.showerror)('虚拟屏幕',message,parent=self.root)
            elif kind=='idle_status':self.status.set(value)
            elif kind=='log':
                log_batch.append(value)
            elif kind=='task':
                i,label=value;self.task_status.set(label)
                if i is not None:self.table.selection_set(str(i))
            elif kind=='assessment_snapshot':
                self.assessment_read_busy=False
                callback,snapshot,error=value
                callback(snapshot,error)
            elif kind=='status':
                paused,page,name,level,target,actions,duels,cleanup,reason=value
                from session_tools import readable_status
                detail=getattr(self.runner,'pause_detail','') if paused else ''
                self.status.set(readable_status(paused,page,reason or detail))
                self.character.set(f'角色：{name}　等级：{level} · 活动boss自动战斗' if target==-1 else f'角色：{name}　等级：{level} / '+(str(target) if target else '满级'))
                switches=len(self.runner.training_session['qualified_switches']) if self.runner else 0
                self.stats.set(f'本项结算 {duels} 场（路人 {cleanup} 场） · 达标切换 {switches} 次 · 累计 {self.runner.total_duels if self.runner else duels} 场 · 总耗时 {int(self.runner.elapsed() if self.runner else time.monotonic()-self.started_at)//60} 分钟')
            elif kind=='done':
                self.status.set(value);self.start_button.configure(state='normal');self.pause_button.configure(state='disabled');self.stop_button.configure(state='disabled')
                for button in self.edit_buttons:button.configure(state='normal')
                self.reset_animation_speed()
                self.root.after(50,self.reliability.completed)
        if log_batch:
            follow=self.log.yview()[1]>=0.995
            self.log.configure(state='normal')
            self.log.insert('end','\n'.join(log_batch)+'\n')
            excess=int(self.log.index('end-1c').split('.')[0])-500
            if excess>0:self.log.delete('1.0',f'{excess+1}.0')
            if follow:self.log.see('end')
            self.log.configure(state='disabled')
        if self.closing and (not self.worker or not self.worker.is_alive()):self.root.destroy();return
        self.root.after(100,self.drain)

def main():
    parser=argparse.ArgumentParser();parser.add_argument('--config',type=Path,default=ROOT/'config.live.json');parser.add_argument('--autostart',action='store_true');parser.add_argument('--skip-initial-cleanup',action='store_true');parser.add_argument('--resume-boss-duels',type=int,default=0);parser.add_argument('--update-healthcheck',type=Path);parser.add_argument('--idle-pve',action='store_true');args=parser.parse_args()
    if not 0 <= args.resume_boss_duels <= 10000:parser.error('续跑场数必须为0～10000')
    from launcher_payload import ensure_launcher
    ensure_launcher(ROOT)
    (ROOT/'diagnostics').mkdir(exist_ok=True);root=tk.Tk();AssistantUI(root,args.config,args.autostart,not args.skip_initial_cleanup,args.resume_boss_duels,args.idle_pve)
    if args.update_healthcheck: root.after(500, lambda: args.update_healthcheck.write_text('ready',encoding='utf-8'))
    root.mainloop()
if __name__=='__main__':main()
