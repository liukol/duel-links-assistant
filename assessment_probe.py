"""Controlled native assessment calibration, based on observed result entries."""
import copy
import json
from pathlib import Path
import struct
import time

PROBE_SLOT='probe'
PROBE_SPEC={'min':0,'max':7}
SUMMON_NAMES=('仪式召唤次数','融合召唤次数','同调召唤次数','超量召唤次数','灵摆召唤次数','连接召唤次数','特殊召唤次数','上级召唤次数')
from assessment_names import CARD_ACTIVATION_NAMES
CALIBRATION_NAMES=SUMMON_NAMES+CARD_ACTIVATION_NAMES


def pattern(round_number):
    if type(round_number) is not int or not 0<=round_number<=7:raise ValueError('校准组编号无效')
    return [1 if round_number==0 else (i>>(round_number-1))&1 for i in range(75)]


def probe_profile(round_number):
    pattern(round_number)
    return {'enabled':True,'rows':[{'name':f'召唤结算校准·第{round_number}组','slot':PROBE_SLOT,
                                  'value':round_number,'enabled':True,'operation':'set'}]}


def verification_profile(name,index):
    if name not in CALIBRATION_NAMES or type(index) is not int or not 0<=index<75:raise ValueError('候选字段无效')
    return {'enabled':True,'rows':[{'name':f'结算复验·次数{i}','slot':f'c{i}',
                                  'value':int(i==index),'enabled':True,'operation':'set'} for i in range(75)]}


def probe_payload(stats,own,round_number):
    return stats+0x1b0+own*0x96,struct.pack('<75H',*pattern(round_number))


def infer(records):
    if len(records)!=8:raise ValueError('需要完成0～7组对照')
    present=records[0]['present'];result={}
    for name in present:
        candidates=[i for i in range(75) if all(
            (record['values'][f'c{i}']>0)==(name in record['present']) for record in records)]
        if len(candidates)!=1:raise ValueError(f'{name}尚未唯一定位，候选{len(candidates)}个；未启用映射')
        result[name]=candidates[0]
    if len(set(result.values()))!=len(result):raise ValueError('多个词条指向同一候选，未启用映射')
    return result


class Calibration:
    def __init__(self,targets=None):
        self.targets=tuple(SUMMON_NAMES if targets is None else targets)
        if not self.targets or not set(self.targets)<=set(CALIBRATION_NAMES):raise ValueError('校准目标无效')
        self.records=[];self.candidates={};self.verified={};self.verification_records={};self.prepared_at=0;self.build=None

    def prepare(self):
        self.prepared_at=time.time()
        if len(self.records)<8:return probe_profile(len(self.records))
        remaining=[n for n in self.candidates if n not in self.verified]
        if not remaining:return None
        name=remaining[0];return verification_profile(name,self.candidates[name])

    def record(self,snapshot,present):
        from assessment_custom import validate_snapshot
        snapshot=validate_snapshot(snapshot)
        if not snapshot['finished'] or snapshot['captured_at']<self.prepared_at:
            raise ValueError('未读到本组的新结算快照，请完成新一场PvE后记录')
        build=snapshot.get('engine_build')
        from pve_memory import ENGINE_BUILDS
        if build not in ENGINE_BUILDS:raise ValueError('快照没有当前引擎版本，请重启新版脚本')
        if self.build is not None and build!=self.build:raise ValueError('游戏版本在校准中发生变化')
        self.build=build;present=set(present)
        if not present<=set(self.targets):raise ValueError('校准词条名称无效')
        record={'present':sorted(present),'values':snapshot['values'],'captured_at':snapshot['captured_at']}
        if len(self.records)<8:
            if self.records and not present<=set(self.records[0]['present']):
                raise ValueError('本组出现基线中没有的词条，请核对完整结算列表')
            new=self.records+[record]
            candidates=infer(new) if len(new)==8 else {}
            self.records=new;self.candidates=candidates
            if len(new)==1 and not present:return 'empty'
        else:
            name=next(n for n in self.candidates if n not in self.verified)
            if name not in present:raise ValueError(f'{name}单字段复验未通过；候选不作为有效映射')
            if present!={name}:raise ValueError('单字段复验出现其他召唤词条，未启用映射')
            if snapshot['values'][f'c{self.candidates[name]}']!=1:raise ValueError('单字段回读值未保持为1，未启用映射')
            self.verified[name]=self.candidates[name]
            self.verification_records[name]=record
        return 'complete' if self.candidates and self.verified==self.candidates else 'next'

    def report(self):
        return {'schema_version':1,'engine_build':self.build,'targets':list(self.targets),'records':copy.deepcopy(self.records),
                'candidates':dict(self.candidates),'verified':dict(self.verified),
                'verification_records':copy.deepcopy(self.verification_records)}


class CalibrationWindow:
    def __init__(self,parent,on_save,original):
        import tkinter as tk
        from tkinter import ttk
        from assessment_names import refresh_verified,CONFIRMED_FIELDS
        refresh_verified()
        targets=tuple(n for n in CALIBRATION_NAMES if n not in CONFIRMED_FIELDS) or SUMMON_NAMES
        self.on_save=on_save;self.original=copy.deepcopy(original);self.model=Calibration(targets);self.active=False
        self.window=win=tk.Toplevel(parent);win.title('结算次数校准');win.transient(parent)
        from ui_theme import configure_dialog
        configure_dialog(win,parent,590,620,(520,580))
        ttk.Label(win,text='先开启独立PvE。校准临时覆盖本场次数，关闭后恢复设置；本场已写入的统计不撤销。',wraplength=540).pack(fill='x',padx=18,pady=12)
        self.status=tk.StringVar(value='第0组会给原生次数统计设置基线；若仍无召唤词条，停止继续定位。')
        ttk.Label(win,textvariable=self.status,wraplength=540).pack(fill='x',padx=18,pady=8)
        ttk.Label(win,text='本次补充：'+'、'.join(n.removesuffix('次数') for n in targets)+'；已有映射保留。',wraplength=540).pack(fill='x',padx=18,pady=4)
        self.choices={}
        choices=ttk.Frame(win);choices.pack(fill='x',padx=18)
        for i,name in enumerate(targets):
            var=tk.BooleanVar();self.choices[name]=var
            ttk.Checkbutton(choices,text=name.removesuffix('次数'),variable=var).grid(row=i//2,column=i%2,sticky='w',padx=6,pady=3)
        self.checked=tk.BooleanVar()
        ttk.Checkbutton(win,text='已检查完整结算列表',variable=self.checked).pack(anchor='w',padx=18,pady=10)
        controls=ttk.Frame(win);controls.pack(fill='x',padx=18,pady=10)
        self.button=ttk.Button(controls,text='准备第0组',command=self.start);self.button.pack(side='left')
        ttk.Button(controls,text='结束并恢复原设置',command=self.close).pack(side='right')
        win.protocol('WM_DELETE_WINDOW',self.close);win.grab_set()

    def error(self,error):
        from tkinter import messagebox
        messagebox.showerror('结算校准',str(error),parent=self.window)

    def start(self):
        try:
            self.activate(self.model.prepare())
            self.status.set('第0组已准备。请新开一场PvE；在结算页勾选实际出现的召唤词条。')
            self.button.configure(text='记录本场并准备下一组',command=self.record)
        except (ValueError,OSError,RuntimeError) as error:self.error(error)

    def activate(self,profile):
        profile=copy.deepcopy(profile);profile['calibration_restore']=copy.deepcopy(self.original)
        self.on_save(profile);self.active=True

    def record(self):
        from assessment_custom import load_snapshot,_save_json
        from duel_assist import ROOT
        previous=copy.deepcopy(self.model)
        try:
            if not self.checked.get():raise ValueError('请先检查完整结算列表并勾选确认')
            snapshot=load_snapshot(ROOT/'diagnostics/last_assessment_snapshot.json')
            outcome=self.model.record(snapshot,[n for n,v in self.choices.items() if v.get()])
            report=ROOT/'diagnostics/summon_assessment_calibration.json';report.parent.mkdir(exist_ok=True)
            _save_json(report,self.model.report())
            if outcome=='empty':
                self.status.set('基线也未出现召唤词条。报告已保存，原设置已恢复，请反馈此结果。')
                self.on_save(self.original);self.active=False;self.button.configure(state='disabled');return
            if outcome=='complete':
                from assessment_names import register_verified
                register_verified(self.model.report());self.on_save(self.original);self.active=False
                self.status.set('已通过单字段复验并保存映射；原设置已恢复。仍需另测精确任务计数。')
                self.button.configure(state='disabled');return
            self.activate(self.model.prepare())
            self.checked.set(False)
            for var in self.choices.values():var.set(False)
            stage=len(self.model.records)
            if stage<8:self.status.set(f'第{stage}组已准备，请新开下一场。')
            else:
                name=next(n for n in self.model.candidates if n not in self.model.verified)
                self.status.set(f'本场单字段复验：{name.removesuffix("次数")}。请新开下一场。')
        except (ValueError,OSError,RuntimeError) as error:self.model=previous;self.error(error)

    def close(self):
        try:
            if self.active:self.on_save(self.original)
            self.window.grab_release();self.window.destroy();return True
        except (ValueError,OSError,RuntimeError) as error:self.error(error);return False
