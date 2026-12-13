"""Local settlement counters. Unknown values never become a claimed reward."""
import copy
import json
import re
import time
import unicodedata
from pathlib import Path
from game_vision import crop

LABELS = dict(standard='普通路人', vagabond='无名', legendary='传奇', event='EVENT',
              blue='蓝门', red='红门', boss='活动 Boss', orb='角色对战', other='未分类')
FIELDS = ('count','wins','losses','xp','xp_samples','score','score_samples','keys','keys_samples','gift','orbs')


def read_line(frame, reader, roi):
    text = reader.single_line(crop(frame,roi))
    return ''.join(unicodedata.normalize('NFKC',text).split()) if isinstance(text,str) else ''


def experience(text):
    match = re.search(r'\(\+(\d{1,6})\)', unicodedata.normalize('NFKC',text))
    return int(match[1]) if match else None


def outcome(text):
    if re.search(r'你赢[了子]|你胜利',text):return 'wins'
    if re.search(r'你输[了子]|你失败',text):return 'losses'


class Earnings:
    def __init__(self, saved=None):
        self.rows = {k:dict.fromkeys(FIELDS,0) for k in LABELS}
        self.last = None
        self.remaining = None
        self.started = time.strftime('%Y-%m-%d %H:%M')
        if saved:
            old = saved.get('earnings') or {}
            if not isinstance(old,dict) or not isinstance(old.get('rows'),dict):old={}
            if any(not isinstance(row,dict) for row in old.get('rows',{}).values()):old={}
            for kind,row in self.rows.items():
                for field in FIELDS:
                    default = saved.get('by_opponent',{}).get(LABELS[kind],0) if field=='count' else 0
                    value = old.get('rows',{}).get(kind,{}).get(field,default)
                    if type(value) is int and value>=0:row[field]=value
            self.rows['other']['count'] += max(0,saved['total_duels']-sum(r['count'] for r in self.rows.values()))
            self.started = old.get('started',self.started)
            self.remaining = old.get('remaining')

    def result(self, kind, text, costs=()):
        kind = kind if kind in LABELS else 'other'
        row = self.rows[kind]
        row['count'] += 1
        status = outcome(text)
        if status:row[status] += 1
        if costs and kind in ('red','blue'):
            row['keys'] += sum(costs)
            row['keys_samples'] += 1
        self.last = dict(kind=kind, seen=set())

    def record(self, key, value):
        if not self.last or key in self.last['seen'] or value is None:return
        row = self.rows[self.last['kind']]
        row[key] += value
        if key+'_samples' in row:row[key+'_samples'] += 1
        self.last['seen'].add(key)

    def gift(self, text):
        match = re.search(r'宝石[×xX*](\d{1,5})',text)
        if match:self.record('gift',int(match[1]))

    def read_rewards(self, frame, reader, page):
        if not self.last:return
        if page=='level_reward' and 'xp' not in self.last['seen']:
            self.record('xp',experience(read_line(frame,reader,[.43,.535,.563,.569])))
        if page=='score' and 'score' not in self.last['seen']:
            if '下一步' not in read_line(frame,reader,[.462,.907,.541,.969]):return
            digits = read_line(frame,reader,[.484,.495,.572,.545])
            if re.fullmatch(r'\d{3,6}',digits) and int(digits)%50==0:
                self.record('score',int(digits))

    def snapshot(self):
        return dict(started=self.started, rows=copy.deepcopy(self.rows), remaining=self.remaining)

    def report(self, seconds, gems):
        return dict(self.snapshot(), seconds=int(seconds), gems=gems, updated=time.strftime('%Y-%m-%d %H:%M'))

    def save(self, root, seconds, gems):
        path = Path(root)/'diagnostics'/'earnings_latest.json'
        path.parent.mkdir(exist_ok=True,parents=True)
        tmp = path.with_suffix('.tmp')
        tmp.write_text(json.dumps(self.report(seconds,gems),ensure_ascii=False,indent=2),encoding='utf8')
        tmp.replace(path)


def dashboard(data):
    rows=data['rows']
    totals={k:sum(r[k] for r in rows.values()) for k in FIELDS}
    seconds=data['seconds']
    def rate(value):
        return f'{value*3600/seconds:.1f}' if seconds>=60 else '—'
    def ratio(r):
        n=r['wins']+r['losses']
        return f"{r['wins']/n:.0%}" if n else '—'
    def value(r,key):
        if not r[key+'_samples']:return '—'
        return str(r[key])+(' *' if r[key+'_samples']<r['count'] else '')
    lines=[]
    for k,r in rows.items():
        if not r['count']:continue
        mean=round(r['score']/r['score_samples']) if r['score_samples'] else '—'
        lines.append((LABELS[k],r['count'],f"{r['wins']} / {r['losses']}",ratio(r),value(r,'xp'),mean,value(r,'keys')))
    gems=data['gems']
    gem_count=gems['earned_level_gems'] if gems['characters'] else None
    top=[('每小时场次',rate(totals['count'])),('每小时经验',rate(totals['xp']) if totals['xp_samples'] else '—'),
         ('胜率',ratio(totals)),('活动礼盒宝石',str(totals['gift']) if totals['gift'] else '—')]
    remaining=data.get('remaining')
    orb='今日额度未核实' if remaining is None else f'最近结算剩余 {remaining} 颗'
    confirmed=f"+{totals['orbs']}" if totals['orbs'] else '—'
    details=[f"升级宝石估算  {gem_count if gem_count is not None else '—'}    ·    宝珠已核对增量 {confirmed}    ·    {orb}",
             f"经验识别 {totals['xp_samples']}/{totals['count']} 场    ·    评分识别 {totals['score_samples']}/{totals['count']} 场",
             '胜率只计明确胜负。钥匙按开战前需求合计，* 表示部分场次。每小时数据含等待，满 1 分钟显示。']
    return top,lines,details


def open_dashboard(app, root):
    import tkinter as tk
    from tkinter import ttk
    from ui_theme import configure_dialog
    if getattr(app,'earnings_win',None) and app.earnings_win.winfo_exists():
        app.earnings_win.lift()
        return
    win=app.earnings_win=tk.Toplevel(app.root)
    win.title('收益分析')
    configure_dialog(win,app.root,780,520,(670,440))
    box=ttk.Frame(win,padding=16)
    box.pack(fill='both',expand=True)
    title=ttk.Label(box,style='Section.TLabel')
    title.pack(anchor='w')
    strip=ttk.Frame(box,style='Card.TFrame',padding=12)
    strip.pack(fill='x',pady=12)
    tiles=[]
    for i in range(4):
        strip.columnconfigure(i,weight=1,uniform='items')
        key=ttk.Label(strip,style='Note.TLabel')
        key.grid(row=0,column=i)
        val=ttk.Label(strip,style='Number.TLabel')
        val.grid(row=1,column=i)
        tiles.append((key,val))
    columns=('对手','场次','胜 / 负','胜率','经验','均分','钥匙')
    table=ttk.Treeview(box,columns=columns,show='headings',height=8)
    for col in columns:
        table.heading(col,text=col)
        table.column(col,width=90,minwidth=52,anchor='center')
    scroll=ttk.Scrollbar(box,orient='vertical',command=table.yview)
    table.configure(yscrollcommand=scroll.set)
    notes=ttk.Label(box,style='Muted.TLabel',justify='left',wraplength=app.u(725))
    notes.pack(side='bottom',anchor='w',fill='x',pady=(10,0))
    notes.bind('<Configure>',lambda e:notes.configure(wraplength=max(280,e.width-4)))
    scroll.pack(side='right',fill='y')
    table.pack(fill='both',expand=True)
    def update():
        runner=app.runner
        if runner:
            data=runner.metrics.report(runner.elapsed(),runner.reward_ledger.summary())
        else:
            try:data=json.loads((Path(root)/'diagnostics/earnings_latest.json').read_text('utf8'))
            except (OSError, ValueError):data=None
        if not data:
            title.configure(text='暂无收益记录')
            notes.configure(text='完成对战后，这里会按对手显示场次、胜率和收益。')
        else:
            try:top,lines,details=dashboard(data)
            except (KeyError,TypeError,ValueError):
                title.configure(text='历史数据不完整，将在下次任务时更新')
                win.after(2000,update)
                return
            title.configure(text=f"{'本次' if runner else '最近一次'}任务    {data['started']}  ·  {data['seconds']//60} 分钟")
            for (key,val),(k,v) in zip(tiles,top):
                key.configure(text=k)
                val.configure(text=v)
            for row in lines:
                if table.exists(row[0]):table.item(row[0],values=row)
                else:table.insert('','end',iid=row[0],values=row)
            for key in set(table.get_children())-{r[0] for r in lines}:table.delete(key)
            notes.configure(text='\n'.join(details))
        win.after(2000,update)
    update()
