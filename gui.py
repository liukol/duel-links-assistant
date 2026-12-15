"""Editable task list and worker control panel."""
import argparse
import ctypes
import copy
import json
import logging
from collections import deque
from logging.handlers import RotatingFileHandler
import queue
import threading
import time
import tkinter as tk
from tkinter import ttk, messagebox, font as tkfont
from pathlib import Path
from ui_theme import Wallpaper, apply_theme, style_title_bars
from ui_theme import BG, CARD, EDGE, TEXT, MUTED, CYAN, GOLD, FONT, panel, rule, configure_dialog, scale_for, px
import hotkey_settings as shortcuts
from character_names import GATE_WORLDS, game_display_name, gate_characters, verify_character_name
from release_notice import VERSION, show_notice
from update_ui import UpdateUI
from duel_assist import GATE_LEVELS, ROOT, GameWindow, live_session_lock, load_config
from window_layout import WINDOW_RESOLUTIONS, change_game_display
from task_queue import (DEFAULT_PLAN, KINDS, TaskRunner, PlanReadError, load_plan, read_saved_plan,
                        recoverable_plan, restore_plan, save_plan, task_config, validate_plan)
from session_tools import checkpoint_summary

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
        plan = read_saved_plan(self.plan_path) if self.plan_path.exists() else load_plan(self.plan_path)
        self.tasks = copy.deepcopy(plan['tasks'])
        self.queue_history = deque(maxlen=20)
        self.saved_tasks = copy.deepcopy(self.tasks)
        self._progress_key = None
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
        root.ui_scale=scale_for(root)
        u=self.u=lambda n:px(root,n)
        width = min(u(1100), root.winfo_screenwidth()-44)
        height = min(u(824), root.winfo_screenheight()-u(96))
        root.geometry(f'{width}x{height}+{(root.winfo_screenwidth()-width)//2}+32')
        root.minsize(min(width,u(960)), min(height,u(600)))
        root.tk.call('tk','scaling',min(float(root.tk.call('tk','scaling')),1.55))
        root.configure(background=BG)
        root.option_add('*Font',(FONT,-u(14)))
        apply_theme(ttk.Style(root))
        style_title_bars(root)
        self.status = tk.StringVar(value='就绪')
        self.task_status = tk.StringVar(value='等待开始任务')
        self.character = tk.StringVar(value='角色待确认')
        self.counters = [tk.StringVar(value='0') for _ in range(5)]
        self.gems = tk.StringVar()
        self.queue_count = tk.StringVar()

        footer=ttk.Frame(root,padding=(u(20),u(13)))
        footer.pack(side='bottom',fill='x')
        tk.Frame(root,height=1,bg=EDGE).pack(side='bottom',fill='x')
        viewport = tk.Canvas(root, background=BG, highlightthickness=0)
        scroll = ttk.Scrollbar(root, orient='vertical', command=viewport.yview)
        viewport.pack(fill='both',expand=True)
        frame=ttk.Frame(viewport)
        content=viewport.create_window(0,0,window=frame,anchor='nw')
        def arrange(event=None):
            width=viewport.winfo_width()
            height=viewport.winfo_height()
            if width < 10:
                return
            banner_height=u(160 if height>=u(680) else 114)
            if int(self.wallpaper.canvas['height'])!=banner_height:
                self.wallpaper.canvas.configure(height=banner_height)
            required=frame.winfo_reqheight()
            overflow=required>height
            if overflow:
                scroll.place(relx=1,y=0,height=height,anchor='ne')
                scroll.lift()
            else:
                scroll.place_forget()
                viewport.yview_moveto(0)
            viewport.itemconfigure(content,width=width,height=max(required,height))
            viewport.configure(scrollregion=(0,0,width,max(height,required)))
        def wheel(event):
            if not isinstance(event.widget,(tk.Text,ttk.Treeview,ttk.Combobox)) and viewport.yview()!=(0.0,1.0):
                viewport.yview_scroll(-int(event.delta/120),'units')
        viewport.configure(yscrollcommand=scroll.set)
        frame.bind('<Configure>',arrange)
        viewport.bind('<Configure>',arrange)
        root.bind('<MouseWheel>',wheel)
        self.viewport=viewport
        self.wallpaper=Wallpaper(root,ROOT)
        self.wallpaper.canvas=tk.Canvas(frame,height=u(160 if height>=u(770) else 114),
                                        highlightthickness=0,background=BG)
        self.wallpaper.canvas.pack(fill='x')
        self.wallpaper.install_background(viewport)
        body=ttk.Frame(frame,padding=(u(20),u(16),u(20),u(14)))
        body.pack(fill='both',expand=True)
        body.rowconfigure(0,weight=1)
        body.columnconfigure(0,weight=1)
        left=ttk.Frame(body)
        right=ttk.Frame(body)
        left.grid(row=0,column=0,sticky='nsew',padx=(0,u(14)))
        right.grid(row=0,column=1,sticky='nsew')
        body.columnconfigure(1,minsize=u(372))
        queue_card,head=panel(left,'\ue8f1','任务队列')
        queue_card.pack(fill='x')
        ttk.Label(head,textvariable=self.queue_count,style='Note.TLabel').pack(side='left')
        self.edit_buttons=[]
        def action(parent,text,command,style='Link.TButton',side='left'):
            btn=ttk.Button(parent,text=text,command=command,style=style,cursor='hand2')
            btn.pack(side=side,padx=2)
            self.edit_buttons.append(btn)
            return btn
        action(head,'＋ 添加任务',self.add_task,'Add.TButton','right')
        self.save_button=action(head,'保存列表',self.save,'Link.TButton','right')
        self.undo_button=action(head,'撤销',self.undo_queue,'Link.TButton','right')
        root.bind('<Control-z>',self.undo_queue,add='+')
        columns=('kind','opponent','challenge','limit','duration','reward')
        table_area=ttk.Frame(queue_card,style='Card.TFrame')
        table_area.pack(fill='x')
        self.table=ttk.Treeview(table_area,columns=columns,show='headings',height=3,selectmode='browse')
        for key,label,size in zip(columns,('任务','对手','挑战等级','每轮场数','时长 / 间隔','倍率'),
                                  (89,103,79,76,96,52)):
            self.table.heading(key,text=label)
            self.table.column(key,width=u(size),minwidth=u(size-8),stretch=key=='opponent',anchor='center')
        self.opponent_font=tkfont.Font(root=root,font=(FONT,-u(14)))
        self._opponent_width=None
        self.table.bind('<Configure>',self._fit_opponents)
        self.table.bind('<ButtonRelease-1>',lambda event:root.after_idle(self._fit_opponents))
        self.table.tag_configure('odd',background='#152339')
        self.table_scroll=ttk.Scrollbar(table_area,command=self.table.yview)
        self.table.configure(yscrollcommand=self.table_scroll.set)
        self.table.pack(side='left',fill='x',expand=True)
        self.table.bind('<Double-1>',lambda e:self.update_task() if self.table.identify_row(e.y) else None)
        self.table.bind('<Return>',lambda e:self.update_task())
        self.table.bind('<<TreeviewSelect>>',self._queue_selection)
        self.empty=ttk.Label(table_area,text='队列为空，点击「添加任务」开始',style='Note.TLabel')
        rule(queue_card)
        edits=ttk.Frame(queue_card,style='Card.TFrame')
        edits.pack(fill='x',padx=9,pady=6)
        action(edits,'编辑',self.update_task,'Small.TButton')
        action(edits,'↑  上移',lambda:self.move_task(-1))
        action(edits,'↓  下移',lambda:self.move_task(1))
        action(edits,'删除',self.remove_task,'Remove.TButton','right')
        self.selected_opponent=ttk.Label(edits,style='Note.TLabel',wraplength=u(252))
        self.selected_opponent.pack(side='left',padx=u(8))
        self.editor_window=tk.Toplevel(root)
        self.editor_window.withdraw()
        self.editor_window.configure(bg=BG)
        self.editor_window.transient(root)
        self.editor_window.protocol('WM_DELETE_WINDOW',self.cancel_edit)
        self.editor_window.bind('<Escape>',lambda e:self.cancel_edit())
        self.editor_index=None
        editor=ttk.Frame(self.editor_window,padding=(20,16))
        editor.pack(fill='both',expand=True)
        self.editor_title=ttk.Label(editor,style='Section.TLabel',font=(FONT,-u(17),'bold'))
        self.editor_title.grid(row=0,column=0,columnspan=3,sticky='w',padx=4,pady=(0,14))
        self.kind=tk.StringVar(value='刷蓝门')
        self.limit=tk.StringVar(value='10'); self.duration=tk.StringVar(value='0'); self.interval=tk.StringVar(value='30')
        self.reward=tk.StringVar(value='3')
        self.editor_widgets = {}
        self.editor_labels={}
        for i,(key,title,var) in enumerate([('kind','任务类型',self.kind),('limit','每轮场数',self.limit),
                                             ('duration','每轮分钟 · 0 不限',self.duration),
                                             ('interval','清理间隔（分）',self.interval),
                                             ('reward','奖励倍率',self.reward),('challenge','挑战等级',None)]):
            label=ttk.Label(editor,text=title,style='Muted.TLabel')
            if key in ('kind','reward','challenge'):
                values={'kind':list(KINDS.values()),'reward':('1','2','3'),
                        'challenge':('沿用游戏', *GATE_LEVELS)}[key]
                widget=ttk.Combobox(editor,textvariable=var,values=values,state='readonly',width=10)
            else:
                widget=ttk.Entry(editor,textvariable=var,width=10)
            self.editor_widgets[key]=widget
            self.editor_labels[key]=label
        for i in range(3):
            editor.columnconfigure(i,weight=1,uniform='fields')
        self.reward_widget=self.editor_widgets['reward']
        self.challenge_widget=self.editor_widgets['challenge']
        self.challenge_widget.current(0)
        self.gate_world = tk.StringVar()
        self.gate_character = tk.StringVar()
        self.gate_picker = ttk.Frame(editor)
        self.gate_picker.grid(row=5,column=0,columnspan=3,sticky='ew',pady=(4,0))
        ttk.Label(self.gate_picker,text='世界').grid(row=0,column=0,sticky='w',padx=4)
        self.gate_world_widget = ttk.Combobox(self.gate_picker,textvariable=self.gate_world,
                                             state='readonly',width=19,
                                             values=['默认传送门', *(label for label,_ in GATE_WORLDS.values())])
        self.gate_world_widget.grid(row=0,column=1,sticky='ew',padx=(4,16))
        self.gate_world_widget.bind('<<ComboboxSelected>>',self.update_gate_characters)
        ttk.Label(self.gate_picker,text='对手').grid(row=0,column=2,sticky='w',padx=4)
        self.gate_character_widget = ttk.Combobox(self.gate_picker,textvariable=self.gate_character,
                                                 state='disabled',width=20)
        self.gate_character_widget.grid(row=0,column=3,sticky='ew',padx=4)
        self.gate_picker.columnconfigure(1,weight=1)
        self.gate_picker.columnconfigure(3,weight=1)
        self.load_gate_target(None)
        self.boss_note=ttk.Label(editor,text='优先挑战自己的 Boss，再参与特殊救援和普通救援。挑战自己的 Boss 会消耗活动道具。',
                                 style='Muted.TLabel',wraplength=u(550))
        self.orb_note=ttk.Label(editor,text='游城十代 · 前台打到今日满额。循环时每天 13:00（北京时间）重新检查。\n包含角色对战的队列会关闭战斗辅助、加速和角色扫描。',style='Muted.TLabel',wraplength=u(615))
        self.orb_note.grid(row=5,column=0,columnspan=3,sticky='w',padx=4,pady=8)
        self.boss_note.grid(row=5,column=0,columnspan=3,sticky='w',padx=4,pady=8)
        self.kind.trace_add('write',self.update_editor_fields)
        buttons=ttk.Frame(self.editor_window,padding=(24,12,24,20))
        buttons.pack(side='bottom',fill='x')
        self.confirm_edit=ttk.Button(buttons,style='Accent.TButton',command=self.commit_edit)
        self.confirm_edit.pack(side='right')
        ttk.Button(buttons,text='取消',command=self.cancel_edit).pack(side='right',padx=8)
        self.tray = None
        self.exit_dialog = None
        self.settings_window = tk.Toplevel(root)
        self.settings_window.withdraw()
        self.settings_window.title('助手设置')
        self.settings_window.configure(background=BG)
        self.settings_window.transient(root)
        self.settings_window.protocol('WM_DELETE_WINDOW',self.settings_window.withdraw)
        settings_tabs=ttk.Notebook(self.settings_window)
        settings_tabs.pack(fill='both',expand=True,padx=u(16),pady=u(16))
        self.settings_window.bind('<Escape>',lambda e:self.settings_window.withdraw())
        self.settings_tabs=settings_tabs
        task_page=ttk.Frame(settings_tabs,padding=16)
        display_page=ttk.Frame(settings_tabs,padding=12)
        appearance = ttk.Frame(display_page); appearance.pack(fill='x', pady=4)
        ttk.Label(appearance, text='横幅').pack(side='left')
        ttk.Button(appearance, text='恢复白龙', command=self.wallpaper.restore).pack(side='right')
        ttk.Button(appearance,text='快捷键',command=self.edit_shortcuts).pack(side='right',padx=5)
        ttk.Button(appearance, text='导入图片', command=self.wallpaper.choose).pack(side='right', padx=5)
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
            self.settings_window.geometry('')
        self.fit_settings_page = fit_settings_page
        self.updates.status.trace_add('write',lambda *_:root.after_idle(fit_settings_page))
        settings_tabs.bind('<<NotebookTabChanged>>',fit_settings_page)
        # Tab contents use native colors; no wallpaper redraw is necessary.
        self.background_input=tk.BooleanVar(value=plan.get('background_input',False))
        options=ttk.Frame(task_page); options.pack(fill='x',pady=5)
        self.scan_roster_on_start=tk.BooleanVar(value=plan.get('scan_roster_on_start',True))
        self.loop=tk.BooleanVar(value=plan['loop']); self.fast=tk.BooleanVar(value=plan['fast']); self.force_cleanup=tk.BooleanVar(value=force_cleanup and plan.get("initial_cleanup",True))
        for i,(label,var) in enumerate([('循环任务列表',self.loop),('快速点击',self.fast),
                                        ('启动立即清路人',self.force_cleanup),('后台操作',self.background_input)]):
            options.columnconfigure(i%2,weight=1,uniform='options')
            ttk.Checkbutton(options,text=label,variable=var).grid(row=i//2,column=i%2,sticky='w',pady=u(8))
        preset_row=ttk.Frame(task_page); preset_row.pack(fill='x',pady=(0,u(3)))
        self.duel_settings_preset=tk.BooleanVar(value=plan.get('duel_settings_preset',False))
        ttk.Checkbutton(preset_row,text='临时使用脚本决斗预设（结束时恢复）',
                        variable=self.duel_settings_preset).pack(side='left')
        self.preset_restore_button=ttk.Button(preset_row,text='恢复玩家决斗设置',
                           command=self.restore_duel_settings)
        self.preset_restore_button.pack(side='right',padx=(u(9),0))
        self.preset_restore_worker=None
        rule(task_page,u(8))
        from reliability_ui import ReliabilityUI
        self.reliability=ReliabilityUI(self,task_page,plan,ROOT)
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
        ttk.Label(virtual_controls,text='虚拟屏幕').pack(side='left')
        self.vdd_install_button=ttk.Button(virtual_controls,text='检测/安装',command=self.install_virtual_display)
        self.vdd_install_button.pack(side='left',padx=3)
        ttk.Button(virtual_controls,text='移入虚拟屏幕',command=lambda:self.move_game_display(True)).pack(side='left',padx=3)
        ttk.Button(virtual_controls,text='恢复主屏',command=lambda:self.move_game_display(False)).pack(side='left',padx=3)
        ttk.Label(display_page,text='使用后台操作时可以遮挡游戏窗口，请勿最小化。',style='Muted.TLabel').pack(anchor='w',pady=6)
        ttk.Button(self.settings_window,text='保存设置',style='Accent.TButton',command=self.save_settings).pack(anchor='e',padx=u(16),pady=(0,u(14)))
        self._build_battle(right,plan)
        self._build_training(right,plan['character_training'])
        self._build_report(left)
        self._build_controls(footer)
        handler=QueueHandler(self.events); logging.getLogger().setLevel(logging.INFO); logging.getLogger().addHandler(handler)
        file_handler=RotatingFileHandler(ROOT/'diagnostics/gui.log',maxBytes=4*1024*1024,
                                         backupCount=3,encoding='utf-8',delay=True)
        file_handler.setFormatter(handler.formatter)
        logging.getLogger().addHandler(file_handler)
        self._show_checkpoint()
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
    def _build_battle(self,parent,plan):
        u=self.u
        card,head=panel(parent,'\ue945','战斗辅助',GOLD)
        card.pack(fill='both',expand=True)
        ttk.Label(head,text='PvE',style='Number.TLabel').pack(side='right')
        rule(card)
        box=ttk.Frame(card,style='Card.TFrame',padding=(u(16),u(12),u(16),u(13)))
        box.pack(fill='both',expand=True)
        self.animation_enabled=tk.BooleanVar(value=plan.get('animation_speed_enabled',False))
        self.animation_multiplier=tk.StringVar(value=str(plan.get('animation_speed_multiplier',1.5)))
        row=ttk.Frame(box,style='Card.TFrame')
        row.pack(fill='x')
        ttk.Checkbutton(row,text='动画加速',variable=self.animation_enabled,style='Card.TCheckbutton').pack(side='left')
        ttk.Button(row,text='恢复原速',command=self.reset_animation_speed,style='Link.TButton').pack(side='right')
        ttk.Combobox(row,textvariable=self.animation_multiplier,values=('1.0','1.5','2.0','3.0'),
                     state='readonly',width=4).pack(side='right',padx=4)
        self.pve_memory_win=tk.BooleanVar(value=bool(plan.get('pve_memory_win') or plan.get('pve_score_10000')))
        self.pve_score_10000=self.pve_memory_win
        self.pve_memory_win.trace_add('write',lambda *_:self.configure_memory_switches())
        ttk.Checkbutton(box,text='快速胜利与高分（试验）',variable=self.pve_memory_win,
                        style='Card.TCheckbutton').pack(anchor='w',pady=(12,4))
        ttk.Label(box,text='统计值 15000，实际得分以结算为准',style='Note.TLabel').pack(anchor='w',padx=u(42))
        rule(box,u(12))
        from assessment_custom import default_profile
        self.custom_assessment=copy.deepcopy(plan.get('custom_assessment',default_profile()))
        self.assessment_summary=tk.StringVar(value=self.assessment_label())
        row=ttk.Frame(box,style='Card.TFrame')
        row.pack(fill='x')
        ttk.Button(row,text='自定义结算',command=self.edit_assessment,style='Small.TButton').pack(side='left')
        ttk.Label(row,textvariable=self.assessment_summary,style='Note.TLabel').pack(side='left',padx=10)
        self.disable_custom=ttk.Button(row,text='停用',style='Link.TButton',command=lambda:
            self.apply_assessment({**self.custom_assessment,'enabled':False,'requested_enabled':False}))
        self.disable_custom.pack(side='right')
        self.assessment_summary.trace_add('write',lambda *_:self._assessment_state())
        self._assessment_state()
        rule(box,u(12))
        ttk.Label(box,text='独立 PvE 胜利方式',style='Note.TLabel').pack(anchor='w',pady=(0,7))
        row=ttk.Frame(box,style='Card.TFrame')
        row.pack(fill='x')
        self.victory_mode=tk.StringVar(value='逆转试验 · 自动识别先后手' if plan.get('victory_mode')=='comeback' else '普通快速胜利')
        victory=ttk.Combobox(row,textvariable=self.victory_mode,values=('普通快速胜利','逆转试验 · 自动识别先后手'),
                             state='readonly',width=18)
        victory.pack(side='left',expand=True,fill='x',padx=(0,8))
        victory.bind('<<ComboboxSelected>>',self.configure_victory_mode)
        self.idle_button=ttk.Button(row,text='开启独立 PvE',style='Add.TButton',command=self.toggle_idle_pve)
        self.idle_button.pack(side='right')
        ttk.Label(box,text='独立模式可单独运行，开始队列时自动关闭',style='Note.TLabel').pack(anchor='w',pady=(u(9),0))

    def _assessment_state(self):
        self.disable_custom.configure(state='normal' if self.custom_assessment['enabled'] else 'disabled')

    def _build_training(self,parent,training):
        u=self.u
        card,head=panel(parent,'\ue77b','角色训练')
        card.pack(fill='both',expand=True,pady=(u(14),0))
        self.target=tk.StringVar(value=str(training['target_level']))
        self.switch=tk.BooleanVar(value=training['switch_characters'])
        self.test_switch_limit=tk.StringVar(value=str(training.get('test_switch_limit',0)))
        self.switch_widget=ttk.Checkbutton(head,text='达标自动切换',variable=self.switch,style='Card.TCheckbutton')
        self.switch_widget.pack(side='right')
        rule(card)
        box=ttk.Frame(card,style='Card.TFrame',padding=(u(16),u(13),u(16),u(16)))
        box.pack(fill='both',expand=True)
        ttk.Checkbutton(box,text='扫描角色并统计升级钻石',style='Card.TCheckbutton',
                        variable=self.scan_roster_on_start).grid(row=2,column=0,columnspan=2,sticky='w',pady=(u(14),0))
        for i,(name,var) in enumerate((('目标等级 · 0 满级',self.target),('切换次数 · 0 不限',self.test_switch_limit))):
            box.columnconfigure(i,weight=1,uniform='form')
            padx=(0,7) if not i else (7,0)
            ttk.Label(box,text=name,style='Note.TLabel').grid(row=0,column=i,sticky='w',padx=padx)
            ttk.Entry(box,textvariable=var,width=7).grid(row=1,column=i,sticky='ew',pady=(7,0),padx=padx)

    def _build_report(self,parent):
        u=self.u
        card,head=panel(parent,'\ue9d9','运行记录')
        card.pack(fill='both',expand=True,pady=(u(14),0))
        from earnings import open_dashboard
        ttk.Button(head,text='收益分析',style='Add.TButton',command=lambda:open_dashboard(self,ROOT)).pack(side='right',padx=4)
        ttk.Button(head,text='导出诊断',style='Link.TButton',command=self.reliability.diagnostics).pack(side='right')
        rule(card)
        self.session_bar=ttk.Frame(card,style='Card.TFrame',padding=(u(16),u(6)))
        self.session_note=ttk.Label(self.session_bar,style='Note.TLabel',wraplength=u(360))
        self.session_note.pack(side='left')
        self.continue_button=ttk.Button(self.session_bar,text='继续上次任务',style='Add.TButton',
                                        command=self.reliability.resume)
        self.session_progress=ttk.Progressbar(self.session_bar,length=u(132),mode='determinate')
        data=ttk.Frame(card,style='Card.TFrame',padding=(u(16),u(6),u(16),u(6)))
        self.report_data=data
        data.pack(fill='x')
        labels=[]
        metrics=ttk.Frame(data,style='Card.TFrame')
        metrics.pack(fill='x',pady=(u(5),u(9)))
        for i,title in enumerate(('本项结算','其中路人','达标切换','累计场次','耗时（分）')):
            metrics.columnconfigure(i,weight=1,uniform='metric')
            ttk.Label(metrics,text=title,style='Note.TLabel').grid(row=0,column=i,sticky='w')
            tk.Label(metrics,textvariable=self.counters[i],font=('Bahnschrift',-u(24),'bold'),
                     fg=CYAN if i==3 else TEXT,bg=CARD,anchor='w').grid(row=1,column=i,sticky='ew')
        rule(data,u(3))
        for var in (self.character,self.gems):
            label=ttk.Label(data,textvariable=var,style='Card.TLabel' if var==self.character else 'Note.TLabel',
                            wraplength=500,justify='left')
            label.pack(anchor='w',pady=1)
            labels.append(label)
        data.bind('<Configure>',lambda e:[label.configure(wraplength=max(160,e.width-34)) for label in labels])
        def scan_note(*_):
            if not self.runner:
                self.gems.set('升级钻石 · 等待角色扫描' if self.scan_roster_on_start.get() else '升级钻石 · 已关闭角色扫描')
        self.scan_roster_on_start.trace_add('write',scan_note)
        scan_note()
        logs=ttk.Frame(card,style='Card.TFrame')
        logs.pack(fill='both',expand=True,padx=u(14),pady=(2,u(14)))
        self.log=tk.Text(logs,height=3,width=1,wrap='char',state='disabled',font=(FONT,-u(13)),
                         background=BG,foreground='#bdd1ee',insertbackground=TEXT,relief='flat',
                         borderwidth=0,padx=11,pady=8,spacing3=3)
        scrollbar=ttk.Scrollbar(logs,command=self.log.yview)
        self.log.configure(yscrollcommand=scrollbar.set)
        scrollbar.pack(side='right',fill='y')
        self.log.pack(side='left',fill='both',expand=True)
        self.log_hint=tk.Label(self.log,text='等待任务启动，运行日志将在这里显示',font=(FONT,-u(13)),bg=BG,fg='#8399bb')
        self.log_hint.place(x=10,y=8)

    def _show_checkpoint(self):
        self.session_progress.pack_forget()
        saved=self.reliability.checkpoint.load()
        if not saved:
            self.session_bar.pack_forget()
            return
        self.session_note.configure(text='上次进度  ·  '+checkpoint_summary(saved))
        self.continue_button.pack(side='right')
        self.session_bar.pack(fill='x',before=self.report_data)

    def _show_progress(self, index, count):
        tasks=self.runner.plan['tasks']
        if not 0 <= index < len(tasks):
            return
        task=tasks[index]
        self.continue_button.pack_forget()
        self.session_bar.pack(fill='x',before=self.report_data)
        if task['kind']=='orb':
            self.session_progress.pack_forget()
            remaining=self.runner.metrics.remaining
            text='角色对战  ·  今日剩余额度待结算' if remaining is None else f'敬意宝珠  ·  今日剩余 {remaining} 颗'
        elif task['kind']=='cleanup':
            self.session_progress.pack_forget()
            pending=self.runner.suspended_task
            text='清理路人'
            if pending:
                previous=tasks[pending['index']]
                text+=f"  ·  清完继续{KINDS[previous['kind']]} {pending['task_duels']}/{previous['duel_limit']} 场"
        else:
            limit=task['duel_limit']
            text=f"第 {index+1}/{len(tasks)} 项  ·  本轮 {count}/{limit} 场  ·  剩余 {max(0,limit-count)} 场"
            self.session_progress.configure(maximum=limit,value=min(limit,count))
            self.session_progress.pack(side='right')
        self.session_note.configure(text=text)

    def _build_controls(self,footer):
        u=self.u
        self.stop_button=ttk.Button(footer,text='停止任务',command=self.stop,style='Control.TButton',state='disabled')
        self.pause_button=ttk.Button(footer,text='暂停',command=self.pause,style='Control.TButton',state='disabled')
        self.start_button=ttk.Button(footer,text='▶   开始任务',style='Run.TButton',command=self.start)
        for btn in (self.stop_button,self.pause_button,self.start_button):
            btn.pack(side='right',padx=(8,0))
        ttk.Button(footer,text='设置',command=self.open_settings,style='Control.TButton').pack(side='right',padx=(8,12))
        info=ttk.Frame(footer)
        info.pack(side='left',fill='x',expand=True)
        self.shortcut_label=ttk.Label(info,text=self.shortcut_text(),style='Muted.TLabel')
        self.shortcut_label.pack(side='bottom',anchor='w',pady=(2,0))
        state=ttk.Label(info,textvariable=self.status,style='Status.TLabel',wraplength=430)
        state.pack(side='right',padx=(u(16),u(16)))
        task=ttk.Label(info,textvariable=self.task_status,font=(FONT,-u(15),'bold'),wraplength=280)
        task.pack(side='left')
        info.bind('<Configure>',lambda e:(state.configure(wraplength=max(150,int(e.width*.62)-12)),
                                         task.configure(wraplength=max(135,int(e.width*.38)-12))))

    def configure_victory_mode(self,event=None):
        mode='comeback' if self.victory_mode.get().startswith('逆转') else 'normal'
        if hasattr(self,'idle_pve'):self.idle_pve.configure_victory(mode)

    def assessment_label(self):
        profile=self.custom_assessment
        count=sum(row['enabled'] for row in profile['rows'])
        return f'已启用 {count} 项' if profile['enabled'] else '使用默认评分'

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
            if self.runner.has_orb:
                self.runner.base['custom_assessment']['enabled']=False
                return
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
        if self.preset_restoring():return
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
        self._queue_buttons()
        self.queue_count.set(f'{len(self.tasks)} 项')
        self.table.delete(*self.table.get_children())
        self.table.configure(height=min(3,len(self.tasks) or 2))
        if len(self.tasks)>3:
            self.table_scroll.pack(side='right',fill='y',before=self.table)
        else:
            self.table_scroll.pack_forget()
        if self.tasks:
            self.empty.place_forget()
        else:
            self.empty.place(relx=.5,rely=.66,anchor='center')
        for i,t in enumerate(self.tasks):
            kind=t['kind']
            target=t.get('gate_target') if kind=='blue' else None
            opponent='默认对手' if kind=='blue' else '—'
            if target:
                opponent=game_display_name(target['character'],target['world'])
            challenge=t.get('challenge_level','沿用游戏') if kind in ('blue','red') else '—'
            limit='完整一轮' if kind=='cleanup' else str(t['duel_limit'])+' 场'
            duration=f"每 {t['interval_minutes']:g} 分" if kind=='cleanup' else (
                '—' if kind=='boss' else f"{t['duration_minutes']:g} 分" if t['duration_minutes'] else '不限')
            reward='—' if kind=='boss' else '× '+str(t.get('reward_multiplier',3))
            if kind=='orb':
                opponent,limit,duration,reward='游城十代','今日满额','—','—'
            label='活动 Boss' if kind=='boss' else KINDS[kind]
            self.table.insert('','end',iid=str(i),values=(label,opponent,challenge,limit,duration,reward),
                              tags=('odd',) if i%2 else ())
        if self.tasks:
            index=min(selected or 0,len(self.tasks)-1)
            self.table.selection_set(str(index))
            self.table.see(str(index))
        self._queue_selection()
        self._opponent_width=None
        self._fit_opponents()

    def _fit_opponents(self,event=None):
        width=self.table.column('opponent','width')-self.u(12)
        if width==self._opponent_width:
            return
        self._opponent_width=width
        for index,task in enumerate(self.tasks):
            target=task.get('gate_target')
            if task['kind']!='blue' or not target:
                continue
            name=game_display_name(target['character'],target['world'])
            if self.opponent_font.measure(name)>width:
                while name and self.opponent_font.measure(name+'…')>width:
                    name=name[:-1]
                name+='…'
            self.table.set(str(index),'opponent',name)

    def _queue_selection(self,event=None):
        i=self.selected()
        target=self.tasks[i].get('gate_target') if i is not None and i<len(self.tasks) else None
        text=''
        if target:
            world=target['world']
            text=GATE_WORLDS[world][0].split(' · ')[0]+'  /  '+game_display_name(target['character'],world)
        if 'Another Style' in text and self.opponent_font.measure(text)>self.u(252):
            text=text.replace('Another Style','\nAnother Style')
        self.selected_opponent.configure(text=text)

    def selected(self):
        selection=self.table.selection(); return int(selection[0]) if selection else None
    def update_gate_characters(self,event=None):
        index = self.gate_world_widget.current()
        world = tuple(GATE_WORLDS)[index-1] if index > 0 else None
        names = gate_characters(world) if world else ()
        self.gate_character_widget.configure(values=[game_display_name(name,world) for name in names],
                                             state='readonly' if names else 'disabled')
        self.gate_character.set('' if names else '沿用游戏')

    def load_gate_target(self,target):
        if target is None:
            self.gate_world_widget.current(0)
        else:
            self.gate_world.set(GATE_WORLDS[target['world']][0])
        self.update_gate_characters()
        if target:
            self.gate_character.set(game_display_name(target['character'],target['world']))

    def update_editor_fields(self,*args):
        kind=self.kind.get()
        fields=['kind']
        if kind not in (KINDS['cleanup'],KINDS['orb']):
            if self.limit.get()=='0':
                self.limit.set('10')
            fields.append('limit')
        if kind in (KINDS['blue'],KINDS['red']):
            fields.extend(['duration','challenge'])
        if kind==KINDS['cleanup']:
            fields.append('interval')
        if kind not in (KINDS['boss'],KINDS['orb']):
            fields.append('reward')
        for key,widget in self.editor_widgets.items():
            self.editor_labels[key].grid_remove()
            widget.grid_remove()
        for i,key in enumerate(fields):
            y=1+2*(i//3)
            self.editor_labels[key].grid(row=y,column=i%3,sticky='w',padx=4)
            self.editor_widgets[key].grid(row=y+1,column=i%3,sticky='ew',padx=4,pady=(5,10))
        self.gate_picker.grid_remove()
        self.boss_note.grid_remove()
        self.orb_note.grid_remove()
        if kind==KINDS['orb']:
            self.orb_note.grid()
        if kind==KINDS['blue']:
            self.gate_picker.grid()
        if kind==KINDS['boss']:
            self.boss_note.grid()
        if self.editor_window.winfo_viewable():
            self.editor_window.after_idle(self._fit_editor)

    def _fit_editor(self):
        win=self.editor_window
        if not win.winfo_exists():
            return
        win.update_idletasks()
        height=win.winfo_reqheight()+self.u(6)
        if not win.winfo_viewable():
            configure_dialog(win,self.root,700,round(height/self.u(100)*100),(650,155))
        else:
            win.geometry(f'{win.winfo_width()}x{height}')

    def edit_task(self,index):
        if self.reliability.running() or self.editor_window.winfo_viewable():
            return
        self.editor_index=index
        if index is None:
            self.kind.set(KINDS['blue'])
            self.limit.set('10')
            self.duration.set('0')
            self.interval.set('30')
            self.reward.set('3')
            self.challenge_widget.current(0)
            self.load_gate_target(None)
        else:
            self.select_task()
        title='添加任务' if index is None else f'编辑任务  /  {index+1:02}'
        self.editor_title.configure(text=title)
        self.confirm_edit.configure(text='加入队列' if index is None else '应用修改')
        win=self.editor_window
        win.title(title)
        win.update_idletasks()
        self._fit_editor()
        win.deiconify()
        win.lift()
        win.grab_set()
        self.editor_widgets['kind'].focus_set()

    def cancel_edit(self):
        self.editor_window.grab_release()
        self.editor_window.withdraw()
        self.editor_index=None
        self.table.focus_set()

    def commit_edit(self):
        try:
            task=self.edited()
        except (ValueError,StopIteration) as error:
            messagebox.showerror('任务参数',str(error),parent=self.editor_window)
            return
        index=self.editor_index
        if index is None or self.tasks[index]!=task:
            self.remember_queue()
        if index is None:
            index=len(self.tasks)
            self.tasks.append(task)
        else:
            self.tasks[index]=task
        self.cancel_edit()
        self.refresh(index)

    def select_task(self,event=None):
        i=self.selected()
        if i is None:
            return
        t=self.tasks[i]
        self.kind.set(KINDS[t['kind']])
        self.limit.set(str(t['duel_limit']))
        self.duration.set(f"{t['duration_minutes']:g}")
        self.interval.set(f"{t['interval_minutes'] or 30:g}")
        self.reward.set(str(t.get('reward_multiplier',3)))
        level=t.get('challenge_level') if t['kind'] in ('blue','red') else None
        if hasattr(self,'challenge_widget'):
            self.challenge_widget.current(GATE_LEVELS.index(level)+1 if level else 0)
            self.load_gate_target(t.get('gate_target') if t['kind']=='blue' else None)
    def edited(self):
        kind=next(k for k,v in KINDS.items() if v==self.kind.get())
        if kind=='orb':
            return validate_plan(dict(loop=False,fast=True,tasks=[dict(kind='orb')]))['tasks'][0]
        cleanup=kind=='cleanup'
        boss=kind=='boss'; limited=cleanup or boss
        task={'kind':kind,'target_level':39 if limited else int(self.target.get()),'duel_limit':0 if cleanup else int(self.limit.get()),'duration_minutes':0 if limited else float(self.duration.get()),'interval_minutes':float(self.interval.get()) if cleanup else 0 if boss else 30,'switch_characters':False if limited else self.switch.get()}
        task['reward_multiplier']=1 if boss else int(self.reward.get())
        choice = self.challenge_widget.current() if hasattr(self,'challenge_widget') else 0
        if kind in ('blue','red') and choice > 0:
            task['challenge_level'] = GATE_LEVELS[choice-1]
        index = self.gate_world_widget.current() if hasattr(self,'gate_world_widget') else 0
        if kind == 'blue' and index > 0:
            world = tuple(GATE_WORLDS)[index-1]
            character = verify_character_name(self.gate_character.get(),world)
            task['gate_target'] = {'world':world, 'character':character}
        validate_plan({'loop':self.loop.get(),'fast':self.fast.get(),'tasks':[task]}); return task
    def add_task(self):
        self.edit_task(None)

    def update_task(self):
        if self.selected() is not None:
            self.edit_task(self.selected())

    def move_task(self,direction):
        i=self.selected()
        if i is None or not 0<=i+direction<len(self.tasks):return
        self.remember_queue()
        self.tasks[i],self.tasks[i+direction]=self.tasks[i+direction],self.tasks[i];self.refresh(i+direction)
    def remove_task(self):
        i=self.selected()
        if i is not None:
            self.remember_queue()
            self.tasks.pop(i)
            self.refresh(i)

    def set_queue_locked(self, locked):
        for button in [*self.edit_buttons, self.continue_button]:
            button.configure(state='disabled' if locked else 'normal')
        if not locked:
            self._queue_buttons()

    def _queue_buttons(self):
        self.undo_button.configure(state='normal' if self.queue_history and not self.reliability.running() else 'disabled')
        self.save_button.configure(text='保存列表' if self.saved_tasks==self.tasks else '保存列表 *')

    def remember_queue(self):
        self.queue_history.append((copy.deepcopy(self.tasks),self.selected()))

    def undo_queue(self,event=None):
        if event is not None and isinstance(event.widget,(tk.Entry,ttk.Entry,ttk.Combobox,tk.Text)):
            return
        if self.queue_history and not self.reliability.running() and not self.editor_window.winfo_viewable():
            self.tasks,index=self.queue_history.pop()
            self.refresh(index)
            self.status.set('已撤销上一步队列修改')
        return 'break'

    def mark_saved(self,plan):
        self.saved_tasks=copy.deepcopy(plan['tasks'])
        self._queue_buttons()

    def snapshot(self):
        tasks=copy.deepcopy(self.tasks)
        i=self.selected()
        # Dialog drafts reach the queue only when Apply is clicked.
        if not hasattr(self,'editor_window') and i is not None:
            tasks[i]=self.edited()
        training={'target_level':int(self.target.get()),'switch_characters':self.switch.get(),
                  'test_switch_limit':int(self.test_switch_limit.get()) if hasattr(self,'test_switch_limit') else 0}
        plan=({'loop':self.loop.get(),'fast':self.fast.get(),'tasks':tasks,'character_training':training,'pve_memory_win':self.pve_memory_win.get(),'pve_score_10000':self.pve_score_10000.get(),'background_input':self.background_input.get(),'scan_roster_on_start':self.scan_roster_on_start.get() if hasattr(self,'scan_roster_on_start') else True,'animation_speed_enabled':self.animation_enabled.get(),'animation_speed_multiplier':float(self.animation_multiplier.get()),'custom_assessment':copy.deepcopy(self.custom_assessment),'victory_mode':'comeback' if self.victory_mode.get().startswith('逆转') else 'normal'})
        if hasattr(self,'duel_settings_preset'):
            plan['duel_settings_preset']=self.duel_settings_preset.get()
        if hasattr(self,'force_cleanup'):
            plan['initial_cleanup']=self.force_cleanup.get()
        if hasattr(self,'reliability'):plan.update(self.reliability.options())
        validate_plan(plan)
        self.tasks=copy.deepcopy(plan['tasks'])
        self.refresh(i)
        return plan
    def save(self):
        try:
            plan=self.snapshot()
            save_plan(self.plan_path,plan)
            self.mark_saved(plan)
            self.task_status.set('任务列表已保存')
            self.status.set('下次启动自动加载')
        except (ValueError,OSError) as e:messagebox.showerror('任务列表',str(e))
    def start(self, prepared=None):
        if self.preset_restoring():return
        if prepared is None and getattr(getattr(self,'reliability',None),'busy',False):return
        if self.assessment_editor_open():
            self.assessment_editor.window.lift();return
        if getattr(self,'editor_window',None) and self.editor_window.winfo_viewable():
            self.editor_window.lift()
            return
        if getattr(self,'vdd_installing',False):
            messagebox.showinfo('安装虚拟屏幕','请先完成当前驱动安装，再开始任务。',parent=self.root)
            return
        if getattr(self,'notice_open',False) or (getattr(self,'updates',None) and self.updates.blocked()):return
        if self.worker and self.worker.is_alive():return
        try:
            if prepared is None:
                plan=self.snapshot();base=load_config(self.config_path)
                for task in plan['tasks']:task_config(base,task,plan['fast'],plan['character_training'])
                saved=self.reliability.checkpoint.load()
                if saved and not messagebox.askyesno('开始新任务',
                    f'上次进度为 {checkpoint_summary(saved)}。\n开始新任务会替换这条进度。确定重新开始吗？',
                    parent=self.root,default=messagebox.NO):return
                self.reliability.launch(plan,base)
                return
            plan,base,resume=prepared
            # Reflect the exact saved plan when resuming, not the current editor.
            if resume:
                if self.tasks!=plan['tasks']:
                    self.remember_queue()
                self.tasks=copy.deepcopy(plan['tasks']); self.refresh()
                self.loop.set(plan['loop']); self.fast.set(plan['fast'])
                self.force_cleanup.set(plan.get('initial_cleanup', True))
                self.victory_mode.set('逆转试验 · 自动识别先后手' if plan.get('victory_mode')=='comeback' else '普通快速胜利')
                self.target.set(str(plan['character_training']['target_level']))
                self.switch.set(plan['character_training']['switch_characters'])
                self.test_switch_limit.set(str(plan['character_training']['test_switch_limit']))
                self.background_input.set(plan['background_input']); self.scan_roster_on_start.set(plan['scan_roster_on_start'])
                self.custom_assessment=copy.deepcopy(plan['custom_assessment'])
                self.pve_memory_win.set(plan['pve_memory_win'] or plan['pve_score_10000'])
                self.animation_enabled.set(plan['animation_speed_enabled']);self.animation_multiplier.set(str(plan['animation_speed_multiplier']))
                self.duel_settings_preset.set(plan.get('duel_settings_preset',False))
                self.assessment_summary.set(self.assessment_label())
                self.reliability.limits=copy.deepcopy(plan['session_limits']);self.reliability.recovery=copy.deepcopy(plan['recovery'])
            if any(t['kind']=='orb' for t in plan['tasks']):
                self.reset_animation_speed()
            if not self.idle_pve.stop():raise RuntimeError('独立PvE尚未结束，未启动任务，请稍后重试')
            for task in plan['tasks']:task_config(base,task,plan['fast'],plan['character_training'])
            save_plan(self.plan_path,plan)
            self.mark_saved(plan)
            self.session_bar.pack_forget()
            self._progress_key=None
            self.started_at=time.monotonic()
            for counter in self.counters:
                counter.set('0')
            self.character.set('角色待确认')
            self.runner=TaskRunner(base,plan,self.publish_status,lambda i,label:self.events.put(('task',(i,label))),self.force_cleanup.get())
            # The GUI's one key-edge poll handles idle start and active pause;
            # disabling the worker listener prevents a double toggle.
            self.runner.controls.listen_enabled = False
            self.runner.resume_state = resume
            self.runner.resume_boss_duels = self.resume_boss_duels
            self.resume_boss_duels = 0
            self.start_button.configure(state='disabled');self.pause_button.configure(state='normal');self.stop_button.configure(state='normal')
            self.set_queue_locked(True)
            self.status.set('正在初始化…');self.worker=threading.Thread(target=self.run_worker,daemon=True);self.worker.start()
            self.animation_enabled.set(not self.runner.has_orb)
            self.sync_animation_speed()
        except Exception as e:messagebox.showerror('配置错误',str(e))
    def run_worker(self):
        logging.info('DL_DIAGNOSTIC_SESSION_START')
        try:
            result=self.runner.run();self.events.put(('done',self.runner.stop_reason or ('本轮任务列表执行结束' if self.runner.completed_naturally else '已停止，进度已保存')))
        except Exception as error:
            logging.exception('任务执行失败')
            from duel_settings import SettingsError
            self.events.put(('done',str(error) if self.runner.orb_session or isinstance(error,SettingsError) else '运行失败，请查看日志'))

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
            self.shortcut_label.configure(text=self.shortcut_text())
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
        if not blocked and not (getattr(self,'editor_window',None) and self.editor_window.winfo_viewable()):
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
        self.status.set('当前战斗结算后结束并统计，按 '+self.shortcuts['stop']+'立即停止')
    def preset_restoring(self):
        thread=getattr(self,'preset_restore_worker',None)
        return bool(thread and thread.is_alive())

    def restore_duel_settings(self):
        from duel_settings import JOURNAL_NAME
        if self.reliability.running() or self.preset_restoring():
            messagebox.showinfo('恢复玩家决斗设置','请先结束正在运行的任务。',parent=self.settings_window)
            return
        if not (ROOT / JOURNAL_NAME).exists():
            messagebox.showinfo('恢复玩家决斗设置','没有待恢复的决斗设置。',parent=self.settings_window)
            return
        if getattr(self.idle_pve,'thread',None) and self.idle_pve.thread.is_alive():
            messagebox.showinfo('恢复玩家决斗设置','请先关闭独立 PvE。',parent=self.settings_window)
            return
        self.preset_restore_button.configure(state='disabled')
        self.status.set('正在恢复玩家决斗设置…')
        def restore():
            try:
                from duel_assist import live_session_lock
                from duel_settings import SettingsLease
                from duel_settings_screen import DuelSettingsScreen
                with live_session_lock(ROOT / '.live-session.lock'):
                    result=SettingsLease(ROOT / JOURNAL_NAME,
                        DuelSettingsScreen.from_config(load_config(self.config_path))).recover()
                self.events.put(('preset_done', ('玩家决斗设置已恢复' if result else '没有待恢复的决斗设置', False)))
            except Exception as exc:
                logging.exception('手动恢复玩家决斗设置失败')
                self.events.put(('preset_done', (str(exc),True)))
        self.preset_restore_worker=threading.Thread(target=restore,daemon=True)
        self.preset_restore_worker.start()

    def save_settings(self):
        if self.reliability.running():
            messagebox.showinfo('助手设置','请在任务结束后保存。',parent=self.settings_window)
            return
        try:
            plan=self.snapshot()
            save_plan(self.plan_path,plan)
            self.mark_saved(plan)
        except (ValueError,OSError) as exc:
            messagebox.showerror('设置未保存',str(exc),parent=self.settings_window)
            return
        self.status.set('设置已保存')
        self.settings_window.withdraw()

    def open_settings(self):
        self.settings_window.update_idletasks()
        self.fit_settings_page()
        self.settings_window.update_idletasks()
        win=self.settings_window
        x=max(0,min(win.winfo_screenwidth()-win.winfo_reqwidth()-10,self.root.winfo_rootx()+(self.root.winfo_width()-win.winfo_reqwidth())//2))
        y=max(0,min(win.winfo_screenheight()-450,self.root.winfo_rooty()+100))
        win.geometry(f'+{x}+{y}')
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
        if self.editor_window.winfo_viewable():self.cancel_edit()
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
    def _update_rewards(self):
        if self.runner.has_orb:
            self.gems.set('角色对战队列 · 升级宝石未扫描，查看收益分析了解本次对战')
            return
        if not self.runner.plan.get('scan_roster_on_start', True):
            self.gems.set('升级钻石：已关闭全角色扫描，本轮不计算全角色可获得钻石')
            return
        gems=self.runner.reward_ledger.summary()
        partial=' · 统计不完整' if gems['warnings'] or not gems['start_complete'] else ''
        self.gems.set(f"升级钻石：本次预计 +{gems['earned_level_gems']} · 待获得 {gems['remaining_level_gems']} · {gems['characters']} 个角色 · {gems['phase']}{partial}")

    def drain(self):
        now=time.monotonic()
        log_batch=[]
        idle=bool(self.idle_pve.thread and self.idle_pve.thread.is_alive())
        running=bool(self.worker and self.worker.is_alive())
        paused=bool(running and self.runner and self.runner.controls.paused)
        if (idle,paused)!=getattr(self,'_last_controls',None):
            self._last_controls=(idle,paused)
            self.idle_button.configure(text='关闭独立 PvE' if idle else '开启独立 PvE')
            self.pause_button.configure(text='继续' if paused else '暂停')
        s=self.runner.orb_session if self.runner and running else None
        if s is not None:
            key=(s.index,s.duels_completed,self.runner.metrics.remaining)
            if self._progress_key!=key:
                self._show_progress(*key[:2])
                self._progress_key=key
            for counter,n in zip(self.counters,(s.duels_completed,0,len(self.runner.training_session['qualified_switches']),self.runner.total_duels,int(self.runner.elapsed())//60)):
                if counter.get()!=str(n):counter.set(str(n))
            self.character.set('游城十代  ·  新宇结合触发')
            self.status.set('已暂停' if paused else '角色对战 · 前台操作 · PvE 辅助关闭')
        if self.runner and running and now-getattr(self,'_last_summary_at',0)>=1:
            self._last_summary_at=now
            self._update_rewards()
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
                if i is None:
                    self.session_bar.pack_forget()
                    self._progress_key=None
                if i is not None and self.table.exists(str(i)):
                    self.table.selection_set(str(i))
                    self.table.see(str(i))
            elif kind=='assessment_snapshot':
                self.assessment_read_busy=False
                callback,snapshot,error=value
                callback(snapshot,error)
            elif kind=='status':
                paused,page,name,level,target,actions,duels,cleanup,reason=value
                from session_tools import readable_status
                detail=getattr(self.runner,'pause_detail','') if paused else ''
                if self.runner and self.runner.current_task_started:
                    key=(self.runner.current_index,duels)
                    if key!=self._progress_key:
                        self._show_progress(*key)
                        self._progress_key=key
                self.status.set(readable_status(paused,page,reason or detail))
                self.character.set(f'角色：{name}　等级：{level} · 活动boss自动战斗' if target==-1 else f'角色：{name}　等级：{level} / '+(str(target) if target else '满级'))
                switches=len(self.runner.training_session['qualified_switches']) if self.runner else 0
                total=self.runner.total_duels if self.runner else duels
                elapsed=self.runner.elapsed() if self.runner else time.monotonic()-self.started_at
                for counter,number in zip(self.counters,(duels,cleanup,switches,total,int(elapsed)//60)):
                    if counter.get()!=str(number):
                        counter.set(str(number))
            elif kind=='preset_done':
                message,failed=value
                self.preset_restore_button.configure(state='normal')
                self.status.set(message)
                if failed and not self.closing:
                    messagebox.showerror('恢复玩家决斗设置',message,parent=self.settings_window)
            elif kind=='done':
                self.status.set(value);self.start_button.configure(state='normal');self.pause_button.configure(state='disabled');self.stop_button.configure(state='disabled')
                self.set_queue_locked(False)
                self._update_rewards()
                self._show_checkpoint()
                self.task_status.set('任务已完成' if self.runner.completed_naturally else '任务已结束')
                self.counters[3].set(str(self.runner.total_duels))
                self.counters[4].set(str(int(self.runner.elapsed())//60))
                self.reset_animation_speed()
                self.root.after(50,self.reliability.completed)
        if log_batch:
            self.log_hint.place_forget()
            follow=self.log.yview()[1]>=0.995
            self.log.configure(state='normal')
            self.log.insert('end','\n'.join(log_batch)+'\n')
            excess=int(self.log.index('end-1c').split('.')[0])-500
            if excess>0:self.log.delete('1.0',f'{excess+1}.0')
            if follow:self.log.see('end')
            self.log.configure(state='disabled')
        if self.closing and not self.preset_restoring() and (not self.worker or not self.worker.is_alive()):self.root.destroy();return
        self.root.after(100,self.drain)

def main():
    parser=argparse.ArgumentParser();parser.add_argument('--config',type=Path,default=ROOT/('config.live.json' if (ROOT/'config.live.json').is_file() else 'config.json'));parser.add_argument('--autostart',action='store_true');parser.add_argument('--skip-initial-cleanup',action='store_true');parser.add_argument('--resume-boss-duels',type=int,default=0);parser.add_argument('--update-healthcheck',type=Path);parser.add_argument('--idle-pve',action='store_true');args=parser.parse_args()
    if not 0 <= args.resume_boss_duels <= 10000:parser.error('续跑场数必须为0～10000')
    if (ROOT/'launcher_payload.py').is_file():
        from launcher_payload import ensure_launcher
        ensure_launcher(ROOT)
    (ROOT/'diagnostics').mkdir(exist_ok=True)
    root = tk.Tk()
    try:
        AssistantUI(root,args.config,args.autostart,not args.skip_initial_cleanup,args.resume_boss_duels,args.idle_pve)
    except PlanReadError as exc:
        path = ROOT/'task_plan.json'
        recovered = recoverable_plan(path)
        if recovered is None:
            recovered = copy.deepcopy(DEFAULT_PLAN)
            title = '使用默认计划'
            prompt = '没有可用备份。是否使用默认计划？损坏原件将另存，不会自动开始任务。'
        else:
            title = '恢复任务计划'
            prompt = '是否恢复上次保存的计划？损坏原件将另存，不会自动开始任务。'
        if not messagebox.askyesno(title, f'{exc}\n{prompt}', parent=root):
            root.destroy()
            return
        try:
            restore_plan(path, recovered)
        except OSError as error:
            messagebox.showerror('恢复失败', str(error), parent=root)
            root.destroy()
            return
        # Recover and inspect the plan before starting any game actions.
        AssistantUI(root,args.config,False,not args.skip_initial_cleanup,args.resume_boss_duels,False)
    if args.update_healthcheck: root.after(500, lambda: args.update_healthcheck.write_text('ready',encoding='utf-8'))
    root.mainloop()
if __name__=='__main__':main()
