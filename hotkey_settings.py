"""Shared configurable global shortcuts; capture taps and exact modifier combinations."""
import json
DEFAULTS={'toggle':'Tab','stop':'F9'}
KEYS={'Tab':9,'Space':32,'Pause':19,'Home':36,'End':35,'Insert':45,**{f'F{i}':111+i for i in range(1,13)},**{chr(i):i for i in range(65,91)},**{str(i):48+i for i in range(10)}}
MODS={'Ctrl':17,'Alt':18,'Shift':16}

def parse(value):
    if not isinstance(value,str):raise ValueError('快捷键格式无效')
    parts=value.split('+');key=parts[-1];mods=parts[:-1]
    if key not in KEYS or len(set(mods))!=len(mods) or any(m not in MODS for m in mods):raise ValueError('请选择有效的按键组合')
    return tuple(m for m in MODS if m in mods),key

def validate(settings):
    result={}
    for action in DEFAULTS:
        mods,key=parse(settings[action]);result[action]='+'.join((*mods,key))
    if result['toggle']==result['stop']:raise ValueError('开始/暂停和停止不能使用相同快捷键')
    if any(v in ('Alt+F4','Ctrl+Alt+Delete') for v in result.values()):raise ValueError('此组合由系统使用')
    return result

def load(root):
    try:return validate(json.loads((root/'hotkey_settings.json').read_text(encoding='utf-8')))
    except (OSError,ValueError,KeyError,TypeError):return dict(DEFAULTS)

def save(root,settings):
    settings=validate(settings);p=root/'hotkey_settings.json';tmp=p.with_suffix('.tmp')
    tmp.write_text(json.dumps(settings,ensure_ascii=False,indent=2),encoding='utf-8');tmp.replace(p)
    return settings

def pressed(value,get_state):
    mods,key=parse(value)
    return bool(get_state(KEYS[key])&0x8001) and all(bool(get_state(v)&0x8000)==(m in mods) for m,v in MODS.items()) and not any(get_state(v)&0x8000 for v in (91,92))

def show_dialog(parent,settings,on_save):
    import tkinter as tk
    from tkinter import ttk,messagebox
    from ui_theme import configure_dialog
    win=tk.Toplevel(parent);win.title('快捷键设置');configure_dialog(win,parent,470,245,(450,218))
    box=ttk.Frame(win,padding=20);box.pack(fill='both',expand=True)
    ttk.Label(box,text='开始 / 暂停 / 恢复共用一个快捷键。',style='Muted.TLabel').grid(row=0,column=0,columnspan=3,sticky='w',pady=(0,16))
    box.columnconfigure(1,weight=1)
    values={}
    modifiers=('无','Ctrl','Alt','Shift','Ctrl+Alt','Ctrl+Shift','Alt+Shift','Ctrl+Alt+Shift')
    for row,(action,label) in enumerate((('toggle','开始 / 暂停'),('stop','立即停止')),1):
        mods,key=parse(settings[action]);m=tk.StringVar(value='+'.join(mods) or '无');k=tk.StringVar(value=key);values[action]=(m,k)
        ttk.Label(box,text=label).grid(row=row,column=0,sticky='w',padx=(0,14),pady=8)
        ttk.Combobox(box,textvariable=m,values=modifiers,state='readonly',width=17).grid(row=row,column=1,padx=5,pady=5,sticky='ew')
        ttk.Combobox(box,textvariable=k,values=list(KEYS),state='readonly',width=10).grid(row=row,column=2,padx=5)
    def defaults():
        for action,(m,k) in values.items():m.set('无');k.set(DEFAULTS[action])
    def accept():
        try:on_save({a:('' if m.get()=='无' else m.get()+'+')+k.get() for a,(m,k) in values.items()})
        except (ValueError,OSError) as e:messagebox.showerror('无法保存',str(e),parent=win);return
        win.destroy()
    footer=ttk.Frame(box);footer.grid(row=3,column=0,columnspan=3,sticky='ew',pady=(18,0))
    ttk.Button(footer,text='恢复默认',command=defaults).pack(side='left')
    ttk.Button(footer,text='保存',style='Accent.TButton',command=accept).pack(side='right')
    ttk.Button(footer,text='取消',command=win.destroy).pack(side='right',padx=6)
    win.bind('<Escape>',lambda e:win.destroy());win.grab_set()
    return win
