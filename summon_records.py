"""Build-pinned DuelResume typed summon counters; no guessed native result slots."""
import ctypes as c
from ctypes import wintypes as w
import hashlib
from pathlib import Path
import struct

CLIENT_SLOTS={f'r{i}':{'max':65535,'min':0} for i in range(1,7)}
HASH='78a0b31bca2aa02914fbb02dd0f004616e9808fff551dbcba6b7052d3f942c6a'
CLASS_SLOT=0x3041350
ADD_RVA=0x5ac060
ADD_CODE=bytes.fromhex('48895c24084889742418574883ec3080')
KINDS={1:4,2:2,3:17,4:22,5:25,6:42}


def entries(read,dictionary):
    """Return live int/int dictionary value addresses, with bounded layout checks."""
    integer=lambda a,n=4:int.from_bytes(read(a,n),'little')
    count=integer(dictionary+0x20);free=integer(dictionary+0x28)
    if count>4096 or free>count:raise RuntimeError('召唤记录字典长度无效')
    if not count:return {}
    array=integer(dictionary+0x18,8)
    if not array or integer(array+0x18,8)<count:raise RuntimeError('召唤记录数组无效')
    data=read(array+0x20,count*16);result={}
    for i in range(count):
        hashcode,next_entry,key,value=struct.unpack_from('<iiIi',data,i*16)
        if hashcode<0:continue
        if not 1<=key<=100000 or value<0 or key in result:raise RuntimeError('召唤记录内容无效')
        result[key]=(array+0x2c+i*16,value)
    if len(result)!=count-free:raise RuntimeError('召唤记录活动条目不一致')
    return result


def plan(read,client_base,duel_base,profile):
    """Pure read/planning step, called while the verified duel is suspended."""
    selected={int(r['slot'][1:]):r['value'] for r in profile['rows']
              if r['enabled'] and r.get('slot') in CLIENT_SLOTS}
    if not selected:return [],[],{}
    integer=lambda a,n=4:int.from_bytes(read(a,n),'little')
    if read(client_base+ADD_RVA,len(ADD_CODE))!=ADD_CODE:raise RuntimeError('召唤记录函数不匹配')
    if read(client_base+0x5a7565,7)!=bytes.fromhex('488b0de49da902'):raise RuntimeError('召唤记录入口不匹配')
    klass=integer(client_base+CLASS_SLOT,8)
    if not klass:return [],[(0,0)],{'guards':[]}
    static=integer(klass+0xb8,8)
    instance=integer(static,8) if static else 0
    if not instance:
        guards=[(client_base+CLASS_SLOT,klass)]
        if static:guards.extend([(klass+0xb8,static),(static,0)])
        return [],[(0,0)],{'guards':guards}
    array=integer(instance+0x10,8)
    if not array or integer(array+0x18,8)!=8:raise RuntimeError('召唤记录分类数组未就绪')
    states={};objects={}
    for kind in range(8):
        obj=integer(array+0x20+kind*8,8)
        dictionary=integer(obj+0x10,8) if obj else 0
        if not dictionary:raise RuntimeError('召唤记录计数器未就绪')
        objects[kind]=obj;states[kind]=entries(read,dictionary)
    desired={};requests=[];guards=[(client_base+CLASS_SLOT,klass),(klass+0xb8,static),(static,instance),(instance+0x10,array)]
    for kind,target in selected.items():
        values=states[kind]
        if not values and target==0:continue
        if values:key=next(iter(values))
        else:
            start=integer(duel_base+0x1492a20);end=integer(duel_base+0x1492a28)
            mapping=integer(duel_base+0x14948e8,8);properties=integer(duel_base+0x14948e0,8)
            if not 0<start<end<=100000 or not mapping or not properties:raise RuntimeError('卡片类型表未就绪')
            indices=read(mapping,(end-start)*2);key=None
            for offset,(index,) in enumerate(struct.iter_unpack('<H',indices)):
                if integer(properties+index*8+2,2)&63==KINDS[kind]:key=start+offset;break
            if key is None:raise RuntimeError('未找到匹配召唤类型的卡片记录键')
        for card,(address,value) in values.items():desired[(kind,card)]=target if card==key else 0
        if key not in values:
            requests.append((objects[kind],key));guards.append((array+0x20+kind*8,objects[kind]))
        desired[(kind,key)]=target
        for card in {key,*values}:
            if card not in states[0]:
                requests.append((objects[0],card));guards.append((array+0x20,objects[0]))
    if requests:return [],list(dict.fromkeys(requests)),{'guards':guards,'instance':instance,
        'typed_counts':{str(i):sum(v for a,v in states[i].values()) for i in selected}}
    payloads=[];totals={}
    for (kind,key),value in desired.items():
        payloads.append((states[kind][key][0],struct.pack('<i',value)))
        totals[key]=sum(desired.get((i,key),states[i].get(key,(0,0))[1]) for i in range(1,8))
    for key,value in totals.items():
        if value>2147483647:raise RuntimeError('召唤总次数越界')
        payloads.append((states[0][key][0],struct.pack('<i',value)))
    return payloads,[],{'typed_counts':{str(i):sum(v for a,v in states[i].values()) for i in selected}}


def find_module(k,pid,cache):
    from pve_memory import Module
    snapshot=k.CreateToolhelp32Snapshot(0x18,pid);m=Module();m.size=c.sizeof(m)
    try:
        ok=k.Module32FirstW(snapshot,c.byref(m))
        while ok:
            if m.name.lower()=='gameassembly.dll':
                path=Path(m.path);stat=path.stat();identity=(str(path),stat.st_size,stat.st_mtime_ns)
                if cache.get('identity')!=identity:
                    if hashlib.sha256(path.read_bytes()).hexdigest()!=HASH:raise RuntimeError('召唤记录客户端版本未验证')
                    cache['identity']=identity
                return int(m.base)
            ok=k.Module32NextW(snapshot,c.byref(m))
    finally:k.CloseHandle(snapshot)
    raise RuntimeError('召唤记录客户端模块未加载')


def init_code(request):
    """Attach a one-shot managed thread, check duel/record ownership, add real keys."""
    base=request['client_base'];module=request['module'];rva=request['engine_rva']
    engine,players,own=request['token']
    if own not in (0,1) or not 1<=len(request['record_add'])<=14:raise ValueError('召唤记录初始化参数无效')
    if any((obj,key)!=(0,0) and (not obj or not 1<=key<=100000) for obj,key in request['record_add']):raise ValueError('召唤记录键无效')
    code=bytearray(bytes.fromhex('4883ec3848c744242000000000'));branches=[]
    def rax(value):code.extend(b'\x48\xb8'+struct.pack('<Q',value))
    def reject():code.extend(b'\x0f\x85');branches.append(len(code));code.extend(bytes(4))
    def guard(slot,value):rax(slot);code.extend(b'\x48\xba'+struct.pack('<Q',value)+bytes.fromhex('483910'));reject()
    def checks():
        guard(module+rva,engine);guard(module+rva+0x18,players)
        rax(engine);code.extend(b'\x83\x78\x04'+bytes([own]));reject()
        code.extend(bytes.fromhex('83b8c404000000'));reject()
        for slot,value in request['record_guards']:guard(slot,value)
    checks();rax(base+0x247560);code.extend(bytes.fromhex('ffd04889c1'))
    rax(base+0x2a7350);code.extend(bytes.fromhex('ffd048894424204885c00f84'));branches.append(len(code));code.extend(bytes(4))
    for obj,key in request['record_add']:
        checks()
        if (obj,key)==(0,0):
            code.extend(bytes.fromhex('31c9'));rax(base+0x5a7540);code.extend(bytes.fromhex('ffd0'));continue
        code.extend(b'\x48\xb9'+struct.pack('<Q',obj)+b'\xba'+struct.pack('<I',key)+bytes.fromhex('4531c0'))
        rax(base+ADD_RVA);code.extend(bytes.fromhex('ffd0'))
    code.extend(bytes.fromhex('b801000000eb02'));rejected=len(code)
    code.extend(bytes.fromhex('31c089442428488b4c24204885c9740c'))
    rax(base+0x2a7360);code.extend(bytes.fromhex('ffd08b4424284883c438c3'))
    for off in branches:struct.pack_into('<i',code,off,rejected-off-4)
    return bytes(code)


def initialize(request):
    code=init_code(request);k=c.WinDLL('kernel32',use_last_error=True)
    specs=[('OpenProcess',[w.DWORD,w.BOOL,w.DWORD],w.HANDLE),('CloseHandle',[w.HANDLE],w.BOOL),
        ('WriteProcessMemory',[w.HANDLE,c.c_void_p,c.c_void_p,c.c_size_t,c.POINTER(c.c_size_t)],w.BOOL),
        ('VirtualAllocEx',[w.HANDLE,c.c_void_p,c.c_size_t,w.DWORD,w.DWORD],c.c_void_p),
        ('VirtualFreeEx',[w.HANDLE,c.c_void_p,c.c_size_t,w.DWORD],w.BOOL),
        ('FlushInstructionCache',[w.HANDLE,c.c_void_p,c.c_size_t],w.BOOL),
        ('CreateRemoteThread',[w.HANDLE,c.c_void_p,c.c_size_t,c.c_void_p,c.c_void_p,w.DWORD,c.c_void_p],w.HANDLE),
        ('WaitForSingleObject',[w.HANDLE,w.DWORD],w.DWORD),('GetExitCodeThread',[w.HANDLE,c.POINTER(w.DWORD)],w.BOOL)]
    for name,args,result in specs:f=getattr(k,name);f.argtypes=args;f.restype=result
    h=k.OpenProcess(0x43a,False,request['pid'])
    if not h:raise RuntimeError('无法初始化召唤记录')
    allocation=thread=None;completed=True
    try:
        allocation=k.VirtualAllocEx(h,None,len(code),0x3000,0x40)
        if not allocation:raise RuntimeError('召唤记录请求分配失败')
        count=c.c_size_t()
        if not k.WriteProcessMemory(h,allocation,code,len(code),c.byref(count)) or count.value!=len(code):raise RuntimeError('召唤记录请求写入失败')
        if not k.FlushInstructionCache(h,allocation,len(code)):raise RuntimeError('召唤记录请求刷新失败')
        thread=k.CreateRemoteThread(h,None,0,allocation,None,0,None)
        if not thread:raise RuntimeError('召唤记录初始化线程失败')
        completed=False
        if k.WaitForSingleObject(thread,3000)!=0:raise RuntimeError('召唤记录初始化超时，已停止辅助')
        completed=True;status=w.DWORD()
        if not k.GetExitCodeThread(thread,c.byref(status)) or status.value not in (0,1):raise RuntimeError('召唤记录初始化异常')
        return status.value==1
    finally:
        if thread:k.CloseHandle(thread)
        if allocation and completed:k.VirtualFreeEx(h,allocation,0,0x8000)
        k.CloseHandle(h)
