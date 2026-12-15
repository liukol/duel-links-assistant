"""Opt-in LP modification for a verified local duel engine build.

No injection, hooks, persistent patches, or background worker. Each operation
opens a short-lived handle and writes the active opponent's encoded LP and,
when explicitly enabled, the current PvE player's assessment statistics.
The caller must arm this operation from its own supported PvE task entry.
"""
import ctypes as c
from ctypes import wintypes as w
import hashlib
import struct
import time
from contextlib import contextmanager
from pathlib import Path

SUPPORTED_SHA256 = '041da0cf99f92e8daf390561edb0bdb74935818cdf048791195c1c64fc3caf1a'
LP_CODE = bytes.fromhex('488b0541fe460183e1014869d1d4130000488b0d48fe46010fb70033040ac3')
PLAYER_CODE = bytes.fromhex('488b05110047018b4004c3')
RESULT_CODE = bytes.fromhex('e98b480000')
MEMO_CODE = bytes.fromhex('e9eb4a0000')
# Exact file builds retain independent pointer tables and instruction checks.
ENGINE_BUILDS = {
    SUPPORTED_SHA256: (0x1473948, LP_CODE, PLAYER_CODE),
    'c42d35d34ceb543b159c9b8c3d4e9a55243a5898d75a09efc0bf7d73b3cb5b26': (
        0x1494948,
        bytes.fromhex('488b05410e490183e1014869d1d4130000488b0d480e49010fb70033040ac3'),
        bytes.fromhex('488b05111049018b4004c3')),
    '66193d0d12f5fb5ef2fb9f5df1dfd6defae1432c9336ce6880e44190f7eb1ca7': (
        0x14b5948,
        bytes.fromhex('488b05411e4b0183e1014869d1d4130000488b0d481e4b010fb70033040ac3'),
        bytes.fromhex('488b0511204b018b4004c3')),
}
# Local installed duel.dll, instruction and export addresses checked from PE.
ENGINE_BUILDS['08a49181719b3596b819a22644338b0fcb364ad940ea9d8a2aaaff84b040ee1a'] = (0x14de948, bytes.fromhex('488b0541ae4d0183e1014869d1d4130000488b0d48ae4d010fb70033040ac3'), bytes.fromhex('488b0511b04d018b4004c3'))
# Steam build 26718015 moved both result exports; pin their entry points
# independently while retaining the instruction checks for each file build.
RESULT_ENTRIES = {0x1473948: (0x5c60, 0x5c70),
                  0x1494948: (0x5c60, 0x5c70),
                  0x14b5948: (0x5de0, 0x5df0),
                  0x14de948: (0x5e30, 0x5e40)}
PVE_KINDS = frozenset(('blue', 'red', 'cleanup', 'boss'))


class MemoryUnavailable(RuntimeError):
    pass


class UnsupportedEngineVersion(MemoryUnavailable):
    """File hash rejection before accessing any game battle memory."""


class EngineNotReady(MemoryUnavailable):
    """Engine pointers can briefly refer to freed data during battle loading."""


class Module(c.Structure):
    _fields_ = [('size', w.DWORD), ('id', w.DWORD), ('pid', w.DWORD),
                ('global_usage', w.DWORD), ('usage', w.DWORD),
                ('base', c.c_void_p), ('bytes', w.DWORD), ('handle', w.HMODULE),
                ('name', w.WCHAR * 256), ('path', w.WCHAR * 260)]


@contextmanager
def stable_engine(handle):
    # Keep the game's rotating LP key stable for the short read/write operation.
    native = c.WinDLL('ntdll')
    native.NtSuspendProcess.argtypes = [w.HANDLE]
    native.NtSuspendProcess.restype = c.c_long
    native.NtResumeProcess.argtypes = [w.HANDLE]
    native.NtResumeProcess.restype = c.c_long
    if native.NtSuspendProcess(handle) != 0:
        raise MemoryUnavailable('无法取得一致的战斗快照；未写入')
    try:
        yield
    finally:
        if native.NtResumeProcess(handle) != 0:
            # Retry before reporting, so a transient error cannot leave it frozen.
            if native.NtResumeProcess(handle) != 0:
                raise MemoryUnavailable('游戏进程恢复失败，请重新启动游戏')


class DuelMemory:
    def __init__(self, hwnd):
        self.hwnd = hwnd
        self._verified_file = None
        self.assessment_profile = None
        self.victory_mode = "normal"
        self._hp1_turn_token=None
        self._hp1_prepared_turn=None
        self._hp1_first_player=None
        self._next_end_turn=0
        self._control_restore=None
        self._build = ENGINE_BUILDS[SUPPORTED_SHA256]

    def _api(self):
        k = c.WinDLL('kernel32', use_last_error=True)
        k.CreateToolhelp32Snapshot.argtypes = [w.DWORD, w.DWORD]
        k.CreateToolhelp32Snapshot.restype = w.HANDLE
        k.Module32FirstW.argtypes = [w.HANDLE, c.POINTER(Module)]
        k.Module32NextW.argtypes = k.Module32FirstW.argtypes
        k.OpenProcess.argtypes = [w.DWORD, w.BOOL, w.DWORD]
        k.OpenProcess.restype = w.HANDLE
        k.ReadProcessMemory.argtypes = [w.HANDLE, c.c_void_p, c.c_void_p, c.c_size_t, c.POINTER(c.c_size_t)]
        k.WriteProcessMemory.argtypes = k.ReadProcessMemory.argtypes
        k.CloseHandle.argtypes = [w.HANDLE]
        return k

    def zero_opponent(self, expected_token=None, *, score10000=False):
        return self._finish_victory_request(self._operate(True, expected_token, score10000))

    def restore_control(self):
        saved=getattr(self,'_control_restore',None)
        if not saved:return
        self._control_restore=None
        pid,base,rva,token,original=saved
        engine,players,own=token;k=self._api();h=k.OpenProcess(0xc38,False,pid)
        if not h:return
        def number(address,size=4):
            data=c.create_string_buffer(size);count=c.c_size_t()
            if not k.ReadProcessMemory(h,address,data,size,c.byref(count)) or count.value!=size:return None
            return int.from_bytes(data.raw,'little')
        try:
            with stable_engine(h):
                if (number(base+rva,8)!=engine or number(base+rva+0x18,8)!=players or
                        number(engine+4)!=own or number(engine+8+own*4)!=0):return
                value=c.c_uint32(original);count=c.c_size_t()
                if not k.WriteProcessMemory(h,engine+8+own*4,c.byref(value),4,c.byref(count)) or count.value!=4:
                    raise MemoryUnavailable('原自动出牌状态恢复失败')
                if number(engine+8+own*4)!=original:raise MemoryUnavailable('自动出牌状态恢复回读失败')
        finally:k.CloseHandle(h)

    def reset_victory_state(self):
        self.restore_control()
        self._hp1_turn_token=None
        self._hp1_prepared_turn=self._hp1_first_player=None
        self._next_end_turn=0

    def _finish_victory_request(self,result):
        if result and result.get('record_add'):
            from summon_records import initialize
            try:result['record_initialized']=initialize(result)
            except RuntimeError as error:raise MemoryUnavailable(str(error)) from error
            return result
        if (getattr(self,'victory_mode','normal')!='comeback' or
                (result and result.get('status') in ('written','finishing'))):self.reset_victory_state()
        if result and result.get('request_end_turn') and time.monotonic()>=self._next_end_turn:
            self._next_end_turn=time.monotonic()+1
            from turn_skip import request_end_turn
            try:
                result['end_turn_requested']=request_end_turn(result['pid'],result['module'],result['engine_rva'],result['token'],result['turn'])
            except (OSError,RuntimeError) as error:
                self.reset_victory_state()
                raise MemoryUnavailable(str(error)) from error
        return result

    def read_assessment(self):
        return self._operate(False,None,assessment_read=True)

    def inspect(self, expected_token=None):
        return self._operate(False, expected_token)

    def apply_features(self, *, quick, score):
        if not (quick or score or (self.assessment_profile and self.assessment_profile.get('enabled'))):
            return None
        return self._finish_victory_request(self._operate(True, None, score, zero_lp=quick))

    def _operate(self, write, expected_token, score10000=False, *, zero_lp=True, assessment_read=False):
        from assessment_custom import validate_profile
        profile=getattr(self,'assessment_profile',None)
        profile=validate_profile(profile) if profile is not None else {'enabled':False,'rows':[]}
        score10000=score10000 or profile['enabled']
        mode=getattr(self,'victory_mode','normal')
        if mode not in ('normal','comeback'):raise ValueError('胜利方式无效')
        k = self._api()
        pid = w.DWORD()
        u = c.WinDLL('user32', use_last_error=True)
        u.GetWindowThreadProcessId.argtypes = [w.HWND, c.POINTER(w.DWORD)]
        if not u.GetWindowThreadProcessId(self.hwnd, c.byref(pid)):
            raise MemoryUnavailable('游戏窗口进程已失效')
        snapshot = k.CreateToolhelp32Snapshot(0x18, pid.value)
        if snapshot == c.c_void_p(-1).value:
            raise MemoryUnavailable('无法枚举游戏模块')
        module = Module(); module.size = c.sizeof(module)
        base = None
        try:
            ok = k.Module32FirstW(snapshot, c.byref(module))
            while ok:
                if module.name.lower() == 'duel.dll':
                    base, path = module.base, Path(module.path)
                    break
                ok = k.Module32NextW(snapshot, c.byref(module))
        finally:
            k.CloseHandle(snapshot)
        if base is None:
            raise EngineNotReady('未加载战斗引擎')
        stat = path.stat()
        identity = (str(path), stat.st_size, stat.st_mtime_ns)
        if identity != self._verified_file:
            build = ENGINE_BUILDS.get(hashlib.sha256(path.read_bytes()).hexdigest())
            # Unknown hashes retain the default layout and runtime instruction checks.
            self._build = build if build is not None else self._build
            self._verified_file = identity
        engine_rva, lp_code, player_code = self._build
        handle = k.OpenProcess(0xc38 if write else 0xc10, False, pid.value)
        if not handle:
            raise MemoryUnavailable('无法打开游戏内存；未执行任何修改')
        def read(address, size, transition=False):
            data = c.create_string_buffer(size); count = c.c_size_t()
            if not k.ReadProcessMemory(handle, address, data, size, c.byref(count)) or count.value != size:
                if transition:
                    raise EngineNotReady('战斗数据正在初始化或切换，稍后重读')
                raise MemoryUnavailable('读取战斗函数失败')
            return data.raw
        def integer(address, size=4):
            return int.from_bytes(read(address, size, transition=True), 'little')
        try:
            if read(base + 0x3b00, len(lp_code)) != lp_code or read(base + 0x3930, len(player_code)) != player_code:
                raise MemoryUnavailable('战斗函数与验证版本不一致')
            result_rva, memo_rva = RESULT_ENTRIES[engine_rva]
            if (score10000 or assessment_read) and (read(base+result_rva, 5) != RESULT_CODE or read(base+memo_rva, 5) != MEMO_CODE):
                raise MemoryUnavailable('评分统计函数与验证版本不一致')
            with stable_engine(handle):
                engine = integer(base + engine_rva, 8)
                players = integer(base + engine_rva + 0x18, 8)
                if not engine or not players:
                    return None  # Engine is still loading.
                key = integer(engine, 2)
                own = integer(engine + 4)
                if own not in (0, 1):
                    raise EngineNotReady('玩家编号正在初始化或切换；未写入')
                token = (engine, players, own)
                if expected_token is not None and token != expected_token:
                    return None  # Never follow a different engine into another duel.
                if assessment_read:
                    stats=integer(base+engine_rva+8,8)
                    if not stats or stats+0xa7c!=engine:raise EngineNotReady('当前没有可读取的结算统计')
                    from assessment_custom import decode_values
                    values=decode_values(read(stats+0x128+own*0x44,0x44,transition=True),
                                         read(stats+0x1b0+own*0x96,0x96,transition=True))
                    summon_counts={}
                    if profile['enabled'] and any(row['enabled'] and str(row.get('slot','')).startswith('r') for row in profile['rows']):
                        try:
                            from summon_records import find_module,plan as record_plan
                            if not hasattr(self,'_record_cache'):self._record_cache={}
                            client=find_module(k,pid.value,self._record_cache)
                            _,_,meta=record_plan(read,client,base,profile)
                            summon_counts={row['name']:meta.get('typed_counts',{}).get(row['slot'][1:])
                                for row in profile['rows'] if row['enabled'] and str(row.get('slot','')).startswith('r')}
                        except RuntimeError:pass
                    return {'status':'assessment_snapshot','token':token,'own':own,
                            'finished':integer(engine+0x4c4)!=0,'values':values,'captured_at':time.time(),'summon_records':summon_counts,'engine_build':next(key for key,value in ENGINE_BUILDS.items() if value==self._build)}
                finish = integer(engine + 0x4c4)
                if finish != 0:
                    return {'status': 'finishing', 'token': token, 'winner': integer(engine + 0x4c0)}
                lp = [integer(players + i * 0x13d4) ^ key for i in range(2)]
                if lp[1-own] == 0 and not score10000:
                    return {'status': 'pending', 'token': token}
                if not (0 < lp[own] <= 100000000 and 0 <= lp[1-own] <= 100000000):
                    # A retained ready/loading frame can expose the previous
                    # duel's player block. Reject without writing and retry
                    # within the session's existing bounded arming period.
                    raise EngineNotReady('生命值快照尚未稳定；未写入，稍后重读')
                if not write:
                    return {'status': 'restored', 'token': token, 'opponent_lp': lp[1-own]}
                target = players + (1-own) * 0x13d4
                # Recheck all identity-bearing data immediately before the one write.
                if (integer(base + engine_rva, 8) != engine or
                        integer(base + engine_rva + 0x18, 8) != players or
                        integer(engine, 2) != key or integer(engine + 4) != own or
                        integer(engine + 0x4c4) != 0 or
                        integer(target) ^ key != lp[1-own]):
                    return None
                record_payloads=[]
                from summon_records import CLIENT_SLOTS
                if profile['enabled'] and any(row['enabled'] and row.get('slot') in CLIENT_SLOTS for row in profile['rows']):
                    if engine_rva!=0x1494948:raise UnsupportedEngineVersion('当前战斗引擎尚未验证分类召唤记录')
                    from summon_records import find_module,plan as record_plan
                    if not hasattr(self,'_record_cache'):self._record_cache={}
                    try:
                        client_base=find_module(k,pid.value,self._record_cache)
                        record_payloads,record_add,record_meta=record_plan(read,client_base,base,profile)
                    except RuntimeError as error:
                        if '未就绪' in str(error):raise EngineNotReady(str(error)) from error
                        raise MemoryUnavailable(str(error)) from error
                    if record_add:
                        return {'status':'preparing_assessment','pid':pid.value,'module':base,'engine_rva':engine_rva,
                                'token':token,'client_base':client_base,'record_add':record_add,
                                'record_guards':record_meta['guards']}
                if mode=='comeback':
                    from turn_skip import MOVE_PHASE_CODES
                    # Native phase enum End=5; the engine API checks legality.
                    if read(base+0x4920,5)!=MOVE_PHASE_CODES.get(engine_rva):
                        raise MemoryUnavailable('结束回合接口尚未验证，未写入HP')
                    for entry,field in ((0x3aa0,0x47f8),(0x3ab0,0x480c),(0x3ac0,0x4804)):
                        code=read(base+entry,14)
                        displacement=struct.unpack('<i',code[3:7])[0]
                        if (code[:3]!=bytes.fromhex('488b05') or entry+7+displacement!=engine_rva+0x18 or
                                code[7:]!=bytes.fromhex('8b80')+struct.pack('<I',field)+bytes.fromhex('c3')):
                            raise MemoryUnavailable('回合读取函数未验证，未写入HP')
                    turn=integer(players+0x4804);turn_player=integer(players+0x47f8);phase=integer(players+0x480c)
                    if not 0<=turn<=10000 or turn_player not in (0,1):raise EngineNotReady('回合尚未就绪')
                    if getattr(self,'_hp1_turn_token',None)!=token:
                        self._hp1_turn_token=token
                        self._hp1_prepared_turn=self._hp1_first_player=None
                    if self._hp1_first_player is None:
                        # Native turn 0 is the first turn. Ignore loading/draw
                        # placeholders; accept a real active/end phase too.
                        if phase not in (1,2,3,4,5):
                            return {'status':'preparing_comeback','token':token,'turn':turn,'request_end_turn':False}
                        self._hp1_first_player=turn_player^(turn&1)
                    first=self._hp1_first_player
                    if turn_player==first:
                        if self._hp1_prepared_turn is None and phase not in (1,2,3,4,5):
                            return {'status':'preparing_comeback','token':token,'turn':turn,'request_end_turn':False}
                        original_type=None
                        if first==own:
                            type_code=read(base+0x39a0,16)
                            if (type_code[:3]!=bytes.fromhex('488b05') or
                                    0x39a0+7+struct.unpack('<i',type_code[3:7])[0]!=engine_rva or
                                    type_code[7:]!=bytes.fromhex('4c63c14289548008c3')):
                                raise MemoryUnavailable('自动出牌切换接口未验证，未写入HP')
                            original_type=integer(engine+8+own*4)
                            if original_type not in (0,1):raise MemoryUnavailable('当前并非本地玩家控制，未写入HP')
                        own_target=players+own*0x13d4
                        value=c.c_uint32(key^1);count=c.c_size_t()
                        if not k.WriteProcessMemory(handle,own_target,c.byref(value),4,c.byref(count)) or count.value!=4:
                            raise MemoryUnavailable('己方HP1写入失败，未清零对方HP')
                        if integer(own_target)^key!=1:raise MemoryUnavailable('己方HP1回读失败，未清零对方HP')
                        if original_type==1:
                            self._control_restore=(pid.value,base,engine_rva,token,original_type)
                            human=c.c_uint32(0);count=c.c_size_t()
                            if not k.WriteProcessMemory(handle,engine+8+own*4,c.byref(human),4,c.byref(count)) or count.value!=4:
                                raise MemoryUnavailable('己方自动出牌暂停失败，未清零对方HP')
                            if integer(engine+8+own*4)!=0:raise MemoryUnavailable('己方自动出牌暂停回读失败')
                        self._hp1_prepared_turn=turn
                        return {'status':'preparing_comeback','token':token,'turn':turn,'own_lp':1,
                                'first_player':first,'own_first':first==own,
                                'request_end_turn':first==own and phase==2,
                                'pid':pid.value,'module':base,'engine_rva':engine_rva}
                    if self._hp1_prepared_turn is None or turn<=self._hp1_prepared_turn:
                        return {'status':'preparing_comeback','token':token,'turn':turn,
                                'first_player':first,'own_first':first==own,'request_end_turn':False}
                    # Both openings converge here: first side set own HP1;
                    # the next side's turn is allowed to clear the opponent LP.
                if score10000:
                    stats = integer(base+engine_rva+8, 8)
                    if not stats or stats+0xa7c != engine:
                        raise EngineNotReady('本场评分统计正在初始化或切换；未写入评分')
                    # Engine statistics select assessment terms; they are not
                    # the final score (which can also include event bonuses).
                    numeric = stats+0x128+own*0x44
                    counters = stats+0x1b0+own*0x96
                    numeric_data=read(numeric, 0x44, transition=True)
                    counter_data=read(counters, 0x96, transition=True)
                    from assessment_custom import custom_payloads,decode_values
                    if profile['enabled']:
                        payloads=custom_payloads(profile,stats,own,decode_values(numeric_data,counter_data))
                    else:
                        # Effect-only damage qualifies for its separate bonus;
                        # positive battle damage would disqualify that term.
                        # Keep the existing preset fields n4/n5 until separately
                        # mapped; do not confuse them with damage slots n1/n13.
                        values={0:10000,1:0,4:10000,5:10000,12:10000,13:0}
                        payloads = [(numeric+i*4, struct.pack('<I',value)) for i,value in values.items()]
                        from assessment_names import default_card_counters
                        counts=[1]*75
                        current_build=next(key for key,value in ENGINE_BUILDS.items() if value==self._build)
                        for index,value in default_card_counters(current_build).items():counts[index]=value
                        payloads.append((counters, struct.pack('<75H', *counts)))
                        # Preserve real used-card memos: clearing them removes
                        # earned glossy/prismatic bonuses from the assessment.
                    payloads.extend(record_payloads)
                    for address, payload in payloads:
                        data=c.create_string_buffer(payload); written=c.c_size_t()
                        if not k.WriteProcessMemory(handle,address,data,len(payload),c.byref(written)) or written.value!=len(payload):
                            raise MemoryUnavailable('评分统计写入失败')
                        if read(address,len(payload),transition=True)!=payload:
                            raise MemoryUnavailable('评分统计回读失败')
                if zero_lp:
                    value = c.c_uint32(key); count = c.c_size_t()
                    if not k.WriteProcessMemory(handle, target, c.byref(value), 4, c.byref(count)) or count.value != 4:
                        raise MemoryUnavailable('写入对手生命值失败')
                    if integer(target) ^ key != 0:
                        raise MemoryUnavailable('对手生命值修改未通过回读核对')
                if record_payloads:
                    targets=tuple((row['name'],row['value']) for row in profile['rows'] if row['enabled'] and row.get('slot') in CLIENT_SLOTS)
                    record_key=(token,targets)
                    if getattr(self,'_record_log_key',None)!=record_key:
                        import logging
                        logging.info('分类召唤记录已写入并回读：%s', '；'.join(f'{name}={value}' for name,value in targets))
                        self._record_log_key=record_key
                return {'status': 'written', 'token': token, 'own_lp': lp[own],
                        'opponent_lp_before': lp[1-own], 'opponent_lp_after': 0 if zero_lp else lp[1-own], 'score10000': score10000}
        finally:
            k.CloseHandle(handle)


class PveWinSession:
    """Bounded writes followed by confirmation from the real result screen."""
    def __init__(self):
        self.score10000 = False
        self.assessment_profile = None
        self.armed_until = 0
        self.armed_kind = None
        self.failed = False
        self.memory = None
        self.first_written_at = None
        self.next_probe_at = 0
        self.attempts = 0
        self.token = None
        self.last_outcome = None

    def arm(self, kind, now):
        if kind in PVE_KINDS and not self.failed:
            if self.armed_kind == kind and now < self.armed_until:
                return  # A retained ready frame can acknowledge the same click twice.
            self.reset()
            self.armed_kind = kind
            # Match server rescue wait budget; result/reset still ends ownership.
            self.armed_until = now + 600

    def reset(self):
        self.armed_until = 0
        self.armed_kind = None
        self.first_written_at = None
        self.next_probe_at = 0
        self.attempts = 0
        self.token = None

    def finish(self, won):
        if self.first_written_at is None:
            self.reset()
            return None
        result = {'status': 'confirmed' if won else 'not_confirmed', 'attempts': self.attempts}
        self.last_outcome = result['status']
        self.reset()
        return result

    def attempt(self, hwnd, kind, now, *, dry_run=False, blocked=False):
        if dry_run or blocked or self.failed or kind != self.armed_kind or kind not in PVE_KINDS or not now < self.armed_until or now < self.next_probe_at:
            return None
        try:
            if self.first_written_at is not None and now-self.first_written_at >= 45:
                return self.finish(False)
            if self.memory is None:
                self.memory = DuelMemory(hwnd)
            self.memory.assessment_profile = self.assessment_profile
            self.memory.victory_mode=getattr(self,'victory_mode','normal')
            self.next_probe_at = now + (.8 if self.attempts else .3)
            if self.attempts >= 12:
                result = self.memory.inspect(self.token)
                if result and result['status'] == 'restored':
                    return self.finish(False)
                return None
            if self.score10000 and kind in ('blue','red','cleanup'):
                result = self.memory.zero_opponent(self.token, score10000=True)
            else:
                result = (self.memory.zero_opponent(self.token) if self.token is not None
                      else self.memory.zero_opponent())
            if not result or result['status'] != 'written':
                return None
            self.token = result['token']
            self.attempts += 1
            if self.first_written_at is None:
                self.first_written_at = now
            result['attempt'] = self.attempts
            return result
        except EngineNotReady:
            # No write takes place on an unreadable snapshot. Loading is not
            # an unsupported version, and must not permanently disable PvE.
            return None
        except (OSError, MemoryUnavailable):
            self.failed = True
            self.reset()
            raise
