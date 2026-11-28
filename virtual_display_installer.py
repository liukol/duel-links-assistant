"""Explicit one-click installation of the bundled, hash-pinned x64 VDD.

Uses normal Windows elevation and driver trust dialogs; never changes trust,
signature enforcement, execution policy, or existing VDD configuration.
"""
import argparse
import base64
import ctypes as c
from ctypes import wintypes as w
import hashlib
import io
import json
import os
from pathlib import Path
import sys
import tempfile
import time
import uuid
import zipfile

HARDWARE = 'Root\\MttVDD'
FILES = frozenset(('MttVDD.inf','MttVDD.dll','mttvdd.cat','vdd_settings.xml'))


def driver_files():
    try:
        import vdd_payload
    except ModuleNotFoundError as exc:
        if exc.name != 'vdd_payload':
            raise
        raise RuntimeError('源码仓库未附带虚拟显示驱动。请先自行安装受信任的驱动。') from exc
    archive = base64.b64decode(vdd_payload.ARCHIVE_B64, validate=True)
    if hashlib.sha256(archive).hexdigest() != vdd_payload.ARCHIVE_SHA256:
        raise RuntimeError('内置驱动校验失败，请重新获取官方脚本更新包')
    result = {}
    with zipfile.ZipFile(io.BytesIO(archive)) as package:
        for item in package.infolist():
            if item.is_dir():continue
            name = item.filename
            if name != 'VirtualDisplayDriver/'+Path(name).name or Path(name).name not in FILES or item.file_size > 2*1024*1024:
                raise RuntimeError('驱动包结构异常')
            if Path(name).name in result:raise RuntimeError('驱动包包含重复文件')
            result[Path(name).name] = package.read(item)
    if set(result) != FILES:raise RuntimeError('内置驱动文件不完整')
    return result


class Guid(c.Structure):
    _fields_ = [('data',c.c_ubyte*16)]


class Device(c.Structure):
    _fields_ = [('size',w.DWORD),('guid',Guid),('instance',w.DWORD),('reserved',c.c_void_p)]


def setup_api():
    api=c.WinDLL('setupapi',use_last_error=True)
    api.SetupDiGetClassDevsW.argtypes=[c.POINTER(Guid),w.LPCWSTR,w.HWND,w.DWORD]
    api.SetupDiGetClassDevsW.restype=w.HANDLE
    api.SetupDiEnumDeviceInfo.argtypes=[w.HANDLE,w.DWORD,c.POINTER(Device)]
    api.SetupDiGetDeviceRegistryPropertyW.argtypes=[w.HANDLE,c.POINTER(Device),w.DWORD,c.POINTER(w.DWORD),c.c_void_p,w.DWORD,c.POINTER(w.DWORD)]
    api.SetupDiDestroyDeviceInfoList.argtypes=[w.HANDLE]
    return api


def display_guid():
    return Guid((c.c_ubyte*16).from_buffer_copy(uuid.UUID('4d36e968-e325-11ce-bfc1-08002be10318').bytes_le))


def installed():
    api=setup_api();guid=display_guid();devices=api.SetupDiGetClassDevsW(c.byref(guid),None,None,2)
    if devices == c.c_void_p(-1).value:raise c.WinError(c.get_last_error())
    try:
        index=0
        while True:
            device=Device();device.size=c.sizeof(device)
            if not api.SetupDiEnumDeviceInfo(devices,index,c.byref(device)):
                if c.get_last_error()!=259:raise c.WinError(c.get_last_error())
                return False
            index+=1
            buf=c.create_unicode_buffer(2048);required=w.DWORD();kind=w.DWORD()
            if api.SetupDiGetDeviceRegistryPropertyW(devices,c.byref(device),1,c.byref(kind),buf,c.sizeof(buf),c.byref(required)):
                values=buf[:required.value//c.sizeof(c.c_wchar)].split('\0')
                if any(value.casefold() in (HARDWARE.casefold(),'mttvdd') for value in values):return True
    finally:api.SetupDiDestroyDeviceInfoList(devices)


def native_install(inf):
    api=setup_api();guid=display_guid()
    api.SetupDiCreateDeviceInfoList.argtypes=[c.POINTER(Guid),w.HWND];api.SetupDiCreateDeviceInfoList.restype=w.HANDLE
    api.SetupDiCreateDeviceInfoW.argtypes=[w.HANDLE,w.LPCWSTR,c.POINTER(Guid),w.LPCWSTR,w.HWND,w.DWORD,c.POINTER(Device)]
    api.SetupDiSetDeviceRegistryPropertyW.argtypes=[w.HANDLE,c.POINTER(Device),w.DWORD,c.c_void_p,w.DWORD]
    api.SetupDiCallClassInstaller.argtypes=[w.DWORD,w.HANDLE,c.POINTER(Device)]
    newdev=c.WinDLL('newdev',use_last_error=True)
    newdev.UpdateDriverForPlugAndPlayDevicesW.argtypes=[w.HWND,w.LPCWSTR,w.LPCWSTR,w.DWORD,c.POINTER(w.BOOL)]
    devices=api.SetupDiCreateDeviceInfoList(c.byref(guid),None)
    if devices==c.c_void_p(-1).value:raise c.WinError(c.get_last_error())
    device=Device();device.size=c.sizeof(device);registered=False
    def check(ok):
        if not ok:raise c.WinError(c.get_last_error())
    try:
        check(api.SetupDiCreateDeviceInfoW(devices,'Display',c.byref(guid),'Virtual Display Driver',None,1,c.byref(device)))
        hardware=c.create_unicode_buffer(HARDWARE+'\0')
        check(api.SetupDiSetDeviceRegistryPropertyW(devices,c.byref(device),1,hardware,c.sizeof(hardware)))
        check(api.SetupDiCallClassInstaller(0x19,devices,c.byref(device)));registered=True
        reboot=w.BOOL()
        check(newdev.UpdateDriverForPlugAndPlayDevicesW(None,HARDWARE,str(inf),1,c.byref(reboot)))
        return bool(reboot.value)
    except BaseException:
        if registered:api.SetupDiCallClassInstaller(5,devices,c.byref(device))
        raise
    finally:api.SetupDiDestroyDeviceInfoList(devices)


def install_elevated():
    if not c.windll.shell32.IsUserAnAdmin():raise RuntimeError('需要管理员授权才能安装显示驱动')
    if installed():return {'already_installed':True,'reboot_required':False}
    if c.sizeof(c.c_void_p)!=8 or os.environ.get('PROCESSOR_ARCHITECTURE','').upper() not in ('AMD64','X86_64'):
        raise RuntimeError('内置驱动仅支持 Windows x64，不适用于 ARM64')
    # The elevated process verifies the embedded archive again. Use a fresh
    # administrator-owned folder; never execute extracted tools or scripts.
    files=driver_files()
    folder=Path(os.environ['ProgramFiles'])/'DLAssistantVDD'/str(uuid.uuid4())
    folder.mkdir(parents=True)
    for name,data in files.items():(folder/name).write_bytes(data)
    config=Path(os.environ.get('SystemDrive','C:')+'\\VirtualDisplayDriver')
    if not config.exists():
        config.mkdir()
        import xml.etree.ElementTree as ET
        tree=ET.fromstring(files['vdd_settings.xml'])
        tree.find('global').clear();ET.SubElement(tree.find('global'),'g_refresh_rate').text='60'
        resolutions=tree.find('resolutions');resolutions.clear();resolution=ET.SubElement(resolutions,'resolution')
        for name,value in [('width','1920'),('height','1080'),('refresh_rate','60')]:ET.SubElement(resolution,name).text=value
        ET.ElementTree(tree).write(config/'vdd_settings.xml',encoding='utf-8',xml_declaration=True)
    return {'already_installed':False,'reboot_required':native_install(folder/'MttVDD.inf')}


def enable_virtual_display():
    import virtual_display
    if any(not m['primary'] and 'virtual display' in m['adapter'].lower() for m in virtual_display.monitors()):return
    result=c.windll.user32.SetDisplayConfig(0,None,0,None,0x84)
    if result:raise RuntimeError('驱动已安装，但扩展显示失败（%s），请在 Windows 显示设置启用扩展屏幕'%result)
    time.sleep(2)
    if not any(not m['primary'] and 'virtual display' in m['adapter'].lower() for m in virtual_display.monitors()):
        raise RuntimeError('驱动已安装，尚未检测到可用虚拟屏幕；请检查显示设置或重启电脑')


class ShellInfo(c.Structure):
    _fields_=[('size',w.DWORD),('mask',w.ULONG),('hwnd',w.HWND),('verb',w.LPCWSTR),('file',w.LPCWSTR),('parameters',w.LPCWSTR),('directory',w.LPCWSTR),('show',c.c_int),('instance',w.HINSTANCE),('idlist',c.c_void_p),('class_name',w.LPCWSTR),('class_key',w.HKEY),('hotkey',w.DWORD),('icon',w.HANDLE),('process',w.HANDLE)]


def ensure_installed():
    if installed():
        enable_virtual_display()
        return '虚拟显示驱动已安装，虚拟屏幕已就绪；可以移入游戏。'
    driver_files()  # Fail before elevation if this installation is damaged.
    from subprocess import list2cmdline
    result_path=Path(os.environ['ProgramFiles'])/'DLAssistantVDD'/'InstallResults'/(str(uuid.uuid4())+'.json')
    info=ShellInfo();info.size=c.sizeof(info);info.mask=0x40;info.verb='runas';info.file=sys.executable
    info.parameters=list2cmdline([str(Path(__file__).resolve()),'--elevated-install','--result',str(result_path)])
    info.directory=str(Path(__file__).resolve().parent);info.show=0
    shell=c.WinDLL('shell32',use_last_error=True);shell.ShellExecuteExW.argtypes=[c.POINTER(ShellInfo)]
    if not shell.ShellExecuteExW(c.byref(info)):
        error=c.get_last_error()
        if error==1223:raise RuntimeError('已取消管理员授权，未安装驱动')
        raise c.WinError(error)
    kernel=c.WinDLL('kernel32',use_last_error=True)
    kernel.WaitForSingleObject.argtypes=[w.HANDLE,w.DWORD];kernel.CloseHandle.argtypes=[w.HANDLE]
    try:
        while True:
            wait=kernel.WaitForSingleObject(info.process,1000)
            if wait==0:break
            if wait!=258:raise RuntimeError('无法读取驱动安装进程状态')
    finally:kernel.CloseHandle(info.process)
    if not result_path.exists():raise RuntimeError('安装进程未返回结果，请检查 Windows 安全提示；安装可能被取消')
    result=json.loads(result_path.read_text(encoding='utf-8'))
    if not result.get('ok'):raise RuntimeError('驱动安装未完成：'+result.get('error','未知错误'))
    if result.get('reboot_required'):return '驱动已安装，需要重启电脑后才能使用虚拟屏幕。'
    enable_virtual_display()
    return '虚拟显示驱动安装完成，虚拟屏幕已就绪；可以移入游戏。'


if __name__=='__main__':
    parser=argparse.ArgumentParser();parser.add_argument('--elevated-install',action='store_true');parser.add_argument('--result',type=Path);args=parser.parse_args()
    if not args.elevated_install or not args.result:parser.error('此工具由助手的“检测/安装虚拟屏幕”按钮调用')
    expected=Path(os.environ['ProgramFiles'])/'DLAssistantVDD'/'InstallResults'
    if args.result.parent.resolve()!=expected.resolve() or args.result.suffix!='.json':parser.error('安装结果目录不正确')
    try:uuid.UUID(args.result.stem)
    except ValueError:parser.error('安装结果标识不正确')
    args.result.parent.mkdir(parents=True,exist_ok=True)
    try:result={'ok':True,**install_elevated()}
    except Exception as error:result={'ok':False,'error':str(error)}
    args.result.write_text(json.dumps(result,ensure_ascii=False),encoding='utf-8')
