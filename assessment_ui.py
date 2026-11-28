"""Assessment editor with committed edits and read-only live comparison."""
import copy
from datetime import datetime
import tkinter as tk
from tkinter import ttk,messagebox,filedialog
from assessment_custom import (SLOTS,COMMON_NAMES,default_profile,validate_profile,
                               score_recipe,load_profile,save_profile)


class AssessmentEditor:
    OPERATIONS={'固定为':'set','至少达到':'min'}
    def __init__(self,owner,parent,profile,on_save):
        self.owner,self.on_save=owner,on_save
        self.profile=validate_profile(profile or default_profile())
        self.edit_index=None;self.loading=False;self.draft_dirty=False
        self.values={};self.baseline=None;self.snapshot=None;self.busy=False
        self.window=win=tk.Toplevel(parent);win.title('自定义结算词条')
        width=min(1080,max(700,win.winfo_screenwidth()-60));height=min(720,max(480,win.winfo_screenheight()-100))
        win.geometry(f'{width}x{height}');win.minsize(min(740,width),min(480,height));win.transient(parent)
        self.enabled=tk.BooleanVar(value=self.profile['enabled'])
        ttk.Checkbutton(win,text='启用自定义结算：取代一万分预设，只写入勾选字段',variable=self.enabled).pack(anchor='w',padx=12,pady=(10,4))
        ttk.Label(win,text='对局中生效，结束后只读。可直接加载高分配方；单独字段的伤害/召唤名称尚未核验，不自动猜测映射。',wraplength=1000).pack(anchor='w',padx=12)
        top=ttk.Frame(win);top.pack(fill='x',padx=12,pady=6)
        for text,command in [('读取当前战斗',lambda:self.read_snapshot(False)),('读取上次结算',lambda:self.read_snapshot(True)),
                             ('设为对照',self.set_baseline),('加入变化字段',self.add_changes),('加载高分配方',self.recipe)]:
            ttk.Button(top,text=text,command=command).pack(side='left',padx=2)
        self.search=tk.StringVar();ttk.Entry(top,textvariable=self.search,width=14).pack(side='right')
        ttk.Label(top,text='筛选').pack(side='right',padx=4)
        self.search.trace_add('write',lambda *_:self.refresh())
        grid=ttk.Frame(win);grid.pack(fill='both',expand=True,padx=12,pady=4)
        self.table=ttk.Treeview(grid,columns=('enabled','name','slot','current','delta','target','operation','range'),show='headings',height=10,selectmode='browse')
        for key,label,w in [('enabled','启用',45),('name','名称',170),('slot','字段（语义待核验）',135),('current','读取值',90),
                            ('delta','较对照变化',90),('target','目标值',110),('operation','方式',85),('range','允许范围',170)]:
            self.table.heading(key,text=label);self.table.column(key,width=w,minwidth=40,stretch=key=='name')
        ys=ttk.Scrollbar(grid,orient='vertical',command=self.table.yview);xs=ttk.Scrollbar(grid,orient='horizontal',command=self.table.xview)
        self.table.configure(yscrollcommand=ys.set,xscrollcommand=xs.set)
        self.table.grid(row=0,column=0,sticky='nsew');ys.grid(row=0,column=1,sticky='ns');xs.grid(row=1,column=0,sticky='ew')
        grid.rowconfigure(0,weight=1);grid.columnconfigure(0,weight=1)
        self.table.bind('<<TreeviewSelect>>',self.select);self.table.bind('<Double-1>',self.double_click)
        self.table.bind('<space>',lambda _:self.toggle_selected())
        edit=ttk.LabelFrame(win,text='编辑词条 · 切换行和保存时自动保留修改',padding=6);edit.pack(fill='x',padx=12,pady=5)
        self.name=tk.StringVar(value=COMMON_NAMES[0]);self.slot=tk.StringVar(value='未映射')
        self.value=tk.StringVar(value='0');self.row_enabled=tk.BooleanVar(value=False);self.operation=tk.StringVar(value='固定为')
        self.slot_labels={'未映射':None,**{f'{v["label"]} [{k}]':k for k,v in SLOTS.items()}}
        ttk.Combobox(edit,textvariable=self.name,values=COMMON_NAMES,width=20).grid(row=0,column=0,sticky='ew',padx=2)
        self.slot_box=ttk.Combobox(edit,textvariable=self.slot,values=tuple(self.slot_labels),state='readonly',width=21)
        self.slot_box.grid(row=0,column=1,sticky='ew',padx=2);self.slot_box.bind('<<ComboboxSelected>>',self.bounds)
        self.number=ttk.Spinbox(edit,textvariable=self.value,from_=0,to=2147483647,width=14);self.number.grid(row=0,column=2,sticky='ew',padx=2)
        ttk.Combobox(edit,textvariable=self.operation,values=tuple(self.OPERATIONS),state='readonly',width=9).grid(row=0,column=3,padx=2)
        ttk.Checkbutton(edit,text='启用此项',variable=self.row_enabled).grid(row=0,column=4,padx=4)
        for col in (0,1,2):edit.columnconfigure(col,weight=1)
        self.range_text=tk.StringVar();ttk.Label(edit,textvariable=self.range_text,wraplength=980).grid(row=1,column=0,columnspan=5,sticky='w',pady=5)
        for var in (self.name,self.slot,self.value,self.row_enabled,self.operation):var.trace_add('write',self.changed)
        actions=ttk.Frame(win);actions.pack(fill='x',padx=12,pady=4)
        for text,command in [('新建草稿',self.new_draft),('新增',self.add),('应用修改',self.update),('删除选中',self.remove),
                             ('全不选',self.disable_rows),('导入',self.import_profile),('导出',self.export_profile)]:
            ttk.Button(actions,text=text,command=command).pack(side='left',padx=2)
        self.status=tk.StringVar(value='数值字段0～2147483647，次数字段0～65535；这是可写范围，不是任务承认上限。')
        ttk.Label(win,textvariable=self.status,wraplength=1000).pack(fill='x',padx=12,pady=4)
        footer=ttk.Frame(win);footer.pack(fill='x',padx=12,pady=(4,10))
        ttk.Label(footer,text='停用后停止后续写入；已写入的本场统计不撤销。').pack(side='left')
        ttk.Button(footer,text='保存并应用',command=self.save).pack(side='right',padx=3)
        ttk.Button(footer,text='取消',command=win.destroy).pack(side='right',padx=3)
        if self.profile['rows']:self.load(0)
        self.refresh();self.bounds()

    def error(self,error):messagebox.showerror('自定义结算',str(error),parent=self.window)
    def changed(self,*_):
        if not self.loading:self.draft_dirty=True

    def bounds(self,event=None):
        spec=SLOTS.get(self.slot_labels.get(self.slot.get()));maximum=spec['max'] if spec else 2147483647
        self.number.configure(to=maximum)
        current=self.values.get(self.slot_labels.get(self.slot.get()),'未读取')
        self.range_text.set(f'允许0～{maximum}整数；当前值：{current}；'+('字段语义待核验' if spec else '未映射可保存草稿，不能启用'))

    def row(self):
        try:value=int(self.value.get())
        except ValueError:raise ValueError('设置值必须为整数')
        if self.slot.get() not in self.slot_labels:raise ValueError('请选择列表中的统计字段')
        row={'name':self.name.get().strip(),'slot':self.slot_labels[self.slot.get()],
             'value':value,'enabled':self.row_enabled.get(),'operation':self.OPERATIONS.get(self.operation.get())}
        validate_profile({'enabled':False,'rows':[row]});return row

    def commit(self):
        if self.edit_index is None or not self.draft_dirty:return
        new=copy.deepcopy(self.profile);new['rows'][self.edit_index]=self.row()
        validate_profile({**new,'enabled':False});self.profile=new;self.draft_dirty=False

    def load(self,index):
        self.loading=True;self.edit_index=index
        try:
            row=self.profile['rows'][index] if index is not None else {'name':COMMON_NAMES[0],'slot':None,'value':0,'enabled':False}
            self.name.set(row['name']);self.value.set(str(row['value']));self.row_enabled.set(row['enabled'])
            self.slot.set(next(k for k,v in self.slot_labels.items() if v==row['slot']))
            self.operation.set('至少达到' if row.get('operation')=='min' else '固定为')
        finally:self.loading=False;self.draft_dirty=False
        self.bounds()

    def refresh(self,selection=None):
        if selection is None:selection=self.edit_index
        self.table.delete(*self.table.get_children());query=self.search.get().strip().lower()
        for i,row in enumerate(self.profile['rows']):
            slot=row['slot'];spec=SLOTS.get(slot)
            if query and query not in (row['name']+' '+str(slot)+' '+(spec['label'] if spec else '')).lower():continue
            current=self.values.get(slot);old=self.baseline.get(slot) if self.baseline else None
            delta=f'{current-old:+}' if current is not None and old is not None else '—'
            self.table.insert('', 'end', iid=str(i),values=('✓' if row['enabled'] else '',row['name'],
                f'{spec["label"]} [{slot}]' if spec else '未映射',current if current is not None else '—',delta,row['value'],
                '至少达到' if row.get('operation')=='min' else '固定为',f'0～{spec["max"]}' if spec else '待映射'))
        if selection is not None and self.table.exists(str(selection)):self.table.selection_set(str(selection))

    def select(self,event=None):
        selected=self.table.selection()
        if not selected:return
        index=int(selected[0])
        if index==self.edit_index:return
        try:self.commit()
        except ValueError as error:
            if self.edit_index is not None and self.table.exists(str(self.edit_index)):self.table.selection_set(str(self.edit_index))
            self.error(error);return
        self.load(index);self.refresh(index)

    def new_draft(self):
        try:self.commit();self.load(None);self.table.selection_remove(*self.table.selection())
        except ValueError as error:self.error(error)

    def add(self):
        try:
            new=copy.deepcopy(self.profile);new['rows'].append(self.row())
            validate_profile({**new,'enabled':False});self.profile=new;self.load(len(new['rows'])-1);self.refresh()
        except ValueError as error:self.error(error)

    def update(self):
        try:self.commit();self.refresh();self.status.set('修改已保留；点击保存并应用后写入运行配置。')
        except ValueError as error:self.error(error)

    def remove(self):
        selected=self.table.selection()
        if not selected:return
        index=int(selected[0]);self.profile['rows'].pop(index)
        self.load(min(index,len(self.profile['rows'])-1) if self.profile['rows'] else None)
        if not any(r['enabled'] for r in self.profile['rows']):self.enabled.set(False)
        self.refresh()

    def disable_rows(self):
        try:self.commit()
        except ValueError as error:self.error(error);return
        for row in self.profile['rows']:row['enabled']=False
        self.enabled.set(False);self.load(self.edit_index);self.refresh()

    def toggle_selected(self):
        selected=self.table.selection()
        if not selected:return 'break'
        try:
            self.commit();index=int(selected[0]);new=copy.deepcopy(self.profile)
            new['rows'][index]['enabled']=not new['rows'][index]['enabled']
            validate_profile({**new,'enabled':False});self.profile=new;self.load(index);self.refresh()
        except ValueError as error:self.error(error)
        return 'break'

    def double_click(self,event):
        if self.table.identify_column(event.x)=='#1':return self.toggle_selected()

    def current(self):
        self.commit();new=copy.deepcopy(self.profile)
        if self.edit_index is None and self.draft_dirty:new['rows'].append(self.row())
        new['enabled']=self.enabled.get();return validate_profile(new)

    def save(self):
        try:self.on_save(self.current());self.window.destroy()
        except (ValueError,OSError) as error:self.error(error)

    def export_profile(self):
        try:
            profile=self.current()
            path=filedialog.asksaveasfilename(parent=self.window,defaultextension='.json',initialfile='结算词条配置.json',filetypes=[('JSON配置','*.json')])
            if path:save_profile(path,profile);self.status.set('配置已导出。')
        except (ValueError,OSError) as error:self.error(error)

    def import_profile(self):
        path=filedialog.askopenfilename(parent=self.window,filetypes=[('JSON配置','*.json')])
        if not path:return
        try:
            profile=load_profile(path);self.profile=profile;self.enabled.set(profile['enabled'])
            self.load(0 if profile['rows'] else None);self.search.set('');self.refresh();self.status.set('配置已导入，点击保存并应用后生效。')
        except (ValueError,OSError) as error:self.error(error)

    def recipe(self):
        try:self.commit()
        except ValueError as error:self.error(error);return
        self.profile=score_recipe();self.enabled.set(False);self.load(0);self.search.set('');self.refresh()
        self.status.set('已加载79项高分配方，默认未开启。次数采用至少达到，保留真实较高次数；额外加分不清除。')

    def read_snapshot(self,previous=False):
        if self.busy:return
        if not hasattr(self.owner,'request_assessment_snapshot'):
            self.status.set('当前窗口不支持战斗读取。');return
        self.busy=True;self.status.set('正在读取上次结算…' if previous else '正在读取当前战斗…')
        self.owner.request_assessment_snapshot(self.snapshot_received,previous=previous)

    def snapshot_received(self,snapshot,error):
        if not self.window.winfo_exists():return
        self.busy=False
        if error:self.status.set('读取失败：'+str(error));return
        if self.snapshot and tuple(self.snapshot.get('token',()))!=tuple(snapshot.get('token',())):self.baseline=None
        self.snapshot=snapshot;self.values=dict(snapshot['values']);self.refresh();self.bounds()
        stamp=datetime.fromtimestamp(snapshot['captured_at']).strftime('%H:%M:%S')
        self.status.set(f'{stamp} 已读取92项 · '+('本场已结束，仅供对照' if snapshot['finished'] else '战斗进行中')+'；可设为对照并观察真实操作后的变化。')

    def set_baseline(self):
        if not self.values:self.status.set('请先读取一份战斗快照。');return
        self.baseline=dict(self.values);self.refresh();self.status.set('已设为对照；再次读取后显示各字段变化。')

    def add_changes(self):
        if self.baseline is None:self.status.set('请先读取并设为对照，完成游戏操作后再次读取。');return
        try:
            self.commit();new=copy.deepcopy(self.profile);used={r['slot'] for r in new['rows']};count=0
            for slot,value in self.values.items():
                if slot in used or value==self.baseline.get(slot) or not 0<=value<=SLOTS[slot]['max']:continue
                new['rows'].append({'name':f'观察字段 {slot}','slot':slot,'value':value,'enabled':False,'operation':'set'});count+=1
            validate_profile({**new,'enabled':False});self.profile=new;self.refresh()
            self.status.set(f'已加入{count}个变化字段，均未启用；请核对用途后再配置。')
        except ValueError as error:self.error(error)
