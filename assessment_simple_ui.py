"""Two-column named editor; unresolved terms are saved as inactive drafts."""
import copy
import tkinter as tk
from tkinter import ttk,messagebox
from ui_theme import configure_dialog
from assessment_custom import COMMON_NAMES,default_profile,validate_profile
from assessment_names import NAMED_FIELDS

LABELS={name:name.removesuffix('次数') for name in COMMON_NAMES}
LABELS['单次最大战斗伤害']='单次伤害'
LABELS['单次最大效果伤害']='单次效果伤害'
LABELS['回复生命值']='恢复生命值'
NAMES={label:name for name,label in LABELS.items() if name in NAMED_FIELDS}


def named_limit(name):
    return 65535 if name.endswith('次数') or name.endswith('怪兽数') else 2147483647


def build_profile(rows,enabled):
    from assessment_names import refresh_verified
    refresh_verified()
    result=[]
    for original in rows:
        row=copy.deepcopy(original);name=row['name'];value=row['value']
        if type(value) is not int or not 0<=value<=named_limit(name):
            raise ValueError(f'{LABELS.get(name,name)}请输入0～{named_limit(name)}的整数')
        slot=NAMED_FIELDS.get(name,row.get('slot'))
        row.update(slot=slot,enabled=slot is not None,operation='set');result.append(row)
    return validate_profile({'enabled':bool(enabled and any(r['enabled'] for r in result)),
                             'requested_enabled':bool(enabled),'rows':result})


class AssessmentEditor:
    def __init__(self,owner,parent,profile,on_save):
        self.owner,self.on_save=owner,on_save
        original=validate_profile(profile or default_profile())
        self.rows=copy.deepcopy(original['rows']);self.edit_index=None;self.loading=False;self.dirty=False
        self.window=win=tk.Toplevel(parent);win.title('自定义结算词条')
        configure_dialog(win,parent,600,540,(550,445))
        self.enabled=tk.BooleanVar(value=original['enabled'])
        ttk.Checkbutton(win,text='启用自定义结算',variable=self.enabled,command=self.apply).pack(anchor='w',padx=16,pady=(12,6))
        box=ttk.Frame(win);box.pack(fill='both',expand=True,padx=16,pady=6)
        self.table=ttk.Treeview(box,columns=('name','value'),show='headings',selectmode='browse',height=2)
        for column,label,width in [('name','词条',280),('value','数值',150)]:
            self.table.heading(column,text=label);self.table.column(column,width=width,minwidth=70,anchor="center")
        scrollbar=ttk.Scrollbar(box,command=self.table.yview);self.table.configure(yscrollcommand=scrollbar.set)
        self.table.pack(side='left',fill='both',expand=True);scrollbar.pack(side='right',fill='y')
        self.table.bind('<<TreeviewSelect>>',self.select)
        edit=ttk.Frame(win);edit.pack(fill='x',padx=16,pady=6)
        self.name=tk.StringVar(value='单次伤害');self.value=tk.StringVar(value='5000')
        ttk.Label(edit,text='词条',style='Muted.TLabel').pack(side='left',padx=(0,6))
        self.name_box=ttk.Combobox(edit,textvariable=self.name,values=list(NAMES),state='readonly',width=22)
        self.name_box.pack(side='left',fill='x',expand=True,padx=(0,8))
        ttk.Label(edit,text='数值',style='Muted.TLabel').pack(side='left',padx=(0,6))
        self.number=ttk.Spinbox(edit,textvariable=self.value,from_=0,to=2147483647,width=14)
        self.number.pack(side='left');self.range_text=tk.StringVar()
        ttk.Label(win,textvariable=self.range_text).pack(anchor='w',padx=16)
        for var in (self.name,self.value):var.trace_add('write',self.changed)
        actions=ttk.Frame(win);actions.pack(fill='x',padx=16,pady=8)
        ttk.Button(actions,text='添加 / 更新',style='Accent.TButton',command=self.add).pack(side='left')
        ttk.Button(actions,text='删除选中',command=self.remove).pack(side='left',padx=8)
        ttk.Button(actions,text='校准…',command=self.calibrate).pack(side='right')
        self.status=tk.StringVar()
        ttk.Label(win,textvariable=self.status,wraplength=490).pack(fill='x',padx=16,pady=4)
        footer=ttk.Frame(win);footer.pack(fill='x',padx=16,pady=(6,14))
        ttk.Label(footer,text='修改自动保存',style='Muted.TLabel').pack(side='left')
        ttk.Button(footer,text='完成',style='Accent.TButton',command=self.save).pack(side='right')
        win.protocol('WM_DELETE_WINDOW',self.save)
        self.load(0 if self.rows else None);self.refresh();self.bounds()

    def error(self,error):messagebox.showerror('自定义结算',str(error),parent=self.window)

    def changed(self,*_):
        if not self.loading:self.dirty=True
        self.bounds()

    def bounds(self):
        name=NAMES.get(self.name.get(),self.name.get());maximum=named_limit(name)
        self.number.configure(to=maximum);self.range_text.set(f'范围：0～{maximum}')
        if hasattr(self,'status') and NAMED_FIELDS.get(name) is None and not any(r['name']==name and r.get('slot') for r in self.rows):
            self.status.set('待校准 · 数值会保留')

    def row(self):
        name=NAMES.get(self.name.get(),self.name.get())
        try:value=int(self.value.get())
        except ValueError:raise ValueError('数值必须是整数')
        old=next((r for r in self.rows if r['name']==name),{})
        row={'name':name,'value':value,'slot':old.get('slot'),'enabled':False,'operation':'set'}
        return build_profile([row],False)['rows'][0]

    def commit(self):
        if not self.dirty:return
        row=self.row();index=next((i for i,r in enumerate(self.rows) if r['name']==row['name']),None)
        if index is None:
            if len(self.rows)>=92:raise ValueError('最多添加92项')
            self.rows.append(row);index=len(self.rows)-1
        else:self.rows[index]=row
        self.edit_index=index;self.dirty=False

    def load(self,index):
        self.edit_index=index;self.loading=True
        try:
            if index is not None:
                row=self.rows[index];label=LABELS.get(row['name'],row['name']);choices=list(NAMES)
                if label not in choices:choices.append(label)
                self.name_box.configure(values=choices);self.name.set(label);self.value.set(str(row['value']))
        finally:self.loading=False;self.dirty=False

    def refresh(self):
        self.table.delete(*self.table.get_children())
        for i,row in enumerate(self.rows):
            self.table.insert('', 'end',iid=str(i),values=(LABELS.get(row['name'],row['name']),row['value']))
        if self.edit_index is not None:self.table.selection_set(str(self.edit_index))
        pending=sum(r.get('slot') is None and NAMED_FIELDS.get(r['name']) is None for r in self.rows)
        self.status.set(f'{pending}项待校准，设置值已保留；可用“召唤结算校准”补充。' if pending else '选择词条并填写数值。')

    def select(self,event=None):
        selected=self.table.selection()
        if not selected:return
        index=int(selected[0])
        if index==self.edit_index:return
        previous=self.edit_index
        try:self.commit()
        except ValueError as error:
            if previous is not None:self.table.selection_set(str(previous))
            self.error(error);return
        self.load(index);self.refresh()

    def add(self):
        try:self.dirty=True;self.commit();self.refresh();self.apply()
        except ValueError as error:self.error(error)

    def remove(self):
        if self.edit_index is None:return
        self.rows.pop(self.edit_index)
        if not self.rows:self.enabled.set(False)
        self.load(0 if self.rows else None);self.refresh();self.apply()

    def current(self):
        if self.enabled.get() and not self.rows:self.dirty=True
        self.commit();return build_profile(self.rows,self.enabled.get())

    def calibrate(self):
        try:
            wizard=getattr(self,'calibration',None)
            if wizard and wizard.window.winfo_exists():wizard.window.lift();return
            from assessment_probe import CalibrationWindow
            self.calibration=CalibrationWindow(self.window,self.on_save,self.current())
        except (ValueError,OSError) as error:self.error(error)

    def apply(self):
        try:
            profile=self.current();self.on_save(profile);self.refresh()
            pending=[LABELS.get(row['name'],row['name']) for row in profile['rows'] if row.get('slot') is None]
            if profile['enabled'] and pending:self.status.set('已启用已校准项；'+'、'.join(pending)+'待补充校准。')
            elif profile['enabled']:
                if any(row['enabled'] and str(row.get('slot','')).startswith('r') for row in profile['rows']):
                    self.status.set('已保存召唤记录试验；尚未通过结算验证，可使用召唤结算校准。')
                else:self.status.set('已启用 · 执行任务或独立PvE时生效。')
            elif any(row.get('slot') is None for row in profile['rows']):self.status.set('设置已保存；待校准词条暂不写入，请先补充校准。')
            elif not profile['rows']:self.status.set('设置已保存，当前没有词条。')
            else:self.status.set('设置已保存，自定义结算未启用。')
            return True
        except (ValueError,OSError) as error:self.error(error);return False

    def save(self):
        wizard=getattr(self,'calibration',None)
        if wizard and wizard.window.winfo_exists() and not wizard.close():return
        if self.apply():self.window.destroy()
