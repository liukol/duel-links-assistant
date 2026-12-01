"""Signed, bounded HTTPS code/asset updates; user data and runtime are excluded."""
import base64
import hashlib
import json
import re
import shutil
import stat
import tempfile
import urllib.request
import zipfile
from pathlib import Path, PurePosixPath
from urllib.parse import urlsplit

CURRENT_VERSION = '0.5.31'
MAX_PACKAGE = 200 * 1024 * 1024
MAX_EXPANDED = 256 * 1024 * 1024
DEFAULT_SETTINGS = {'manifest_url': '', 'public_key': '', 'auto_check': True}


def version_tuple(value):
    if not isinstance(value, str) or not re.fullmatch(r'v?\d{1,5}\.\d{1,5}(?:\.\d{1,5})?', value):
        raise ValueError('版本号格式应为 0.5.1')
    parts = tuple(map(int, value.lstrip('v').split('.')))
    return parts + (0,) * (3 - len(parts))


def https_url(value):
    parsed = urlsplit(value)
    if parsed.scheme != 'https' or not parsed.hostname or parsed.username or parsed.password or parsed.fragment:
        raise ValueError('更新地址必须是 HTTPS 地址，且不能带账号密码或片段')
    return value


def canonical(payload):
    return json.dumps(payload, ensure_ascii=False, sort_keys=True, separators=(',', ':'), allow_nan=False).encode('utf-8')


def load_settings(root):
    try:
        settings = json.loads((root/'update_settings.json').read_text(encoding='utf-8'))
        if not isinstance(settings, dict): raise ValueError('invalid settings')
        result = {key: settings.get(key, value) for key, value in DEFAULT_SETTINGS.items()}
        if not isinstance(result['manifest_url'], str) or not isinstance(result['public_key'], str) or type(result['auto_check']) is not bool:
            raise ValueError('invalid settings types')
        return result
    except (OSError, ValueError):
        return dict(DEFAULT_SETTINGS)


def save_settings(root, settings):
    if settings['manifest_url']: https_url(settings['manifest_url'])
    if settings['public_key'] and len(base64.b64decode(settings['public_key'], validate=True)) != 32:
        raise ValueError('发布公钥应为 Base64 编码的 32 字节 Ed25519 公钥')
    temporary = root/'update_settings.tmp'
    temporary.write_text(json.dumps(settings, ensure_ascii=False, indent=2), encoding='utf-8')
    temporary.replace(root/'update_settings.json')


class HTTPSRedirect(urllib.request.HTTPRedirectHandler):
    def redirect_request(self, req, fp, code, msg, headers, newurl):
        https_url(newurl)
        return super().redirect_request(req, fp, code, msg, headers, newurl)


def open_https(url):
    https_url(url)
    response = urllib.request.build_opener(HTTPSRedirect()).open(
        urllib.request.Request(url, headers={'User-Agent': 'DLAssistant/'+CURRENT_VERSION, 'Cache-Control': 'no-cache'}), timeout=20)
    https_url(response.geturl())
    return response


def verify_manifest(document, public_key):
    from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PublicKey
    from cryptography.exceptions import InvalidSignature
    try:
        payload = document['payload']
        key = Ed25519PublicKey.from_public_bytes(base64.b64decode(public_key, validate=True))
        key.verify(base64.b64decode(document['signature'], validate=True), canonical(payload))
    except (KeyError, TypeError, ValueError, InvalidSignature) as exc:
        raise ValueError('更新信息签名验证失败，请核对发布公钥') from exc
    if payload.get('format') != 1: raise ValueError('不支持此更新格式，请手动更新')
    version_tuple(payload['version'])
    if version_tuple(payload.get('min_updater', '0.5.1')) > version_tuple(CURRENT_VERSION):
        raise ValueError('此版本需要新版更新器，请手动下载完整包')
    https_url(payload['url'])
    if not re.fullmatch('[0-9a-f]{64}', payload.get('sha256', '')): raise ValueError('缺少有效的 SHA256')
    if type(payload.get('size')) is not int or not 0 < payload['size'] <= MAX_PACKAGE: raise ValueError('更新包大小超出限制')
    if not isinstance(payload.get('notes', ''), str): raise ValueError('更新公告格式错误')
    return payload


def check_update(settings):
    if not settings['manifest_url'] or not settings['public_key']:
        raise ValueError('更新服务尚未配置，请在“更新设置”填写 HTTPS 地址和发布公钥')
    with open_https(settings['manifest_url']) as response:
        raw = response.read(256 * 1024 + 1)
    if len(raw) > 256 * 1024: raise ValueError('版本信息过大')
    payload = verify_manifest(json.loads(raw), settings['public_key'])
    return payload if version_tuple(payload['version']) > version_tuple(CURRENT_VERSION) else None


def allowed_path(name):
    if not isinstance(name, str) or not name or '\\' in name or ':' in name:
        return False
    parts = PurePosixPath(name).parts
    if name.startswith('/') or any(p in ('', '.', '..') or p.endswith(('.', ' ')) for p in name.split('/')):
        return False
    if any(p.split('.')[0].upper() in {'CON','PRN','AUX','NUL',*(f'COM{i}' for i in range(10)),*(f'LPT{i}' for i in range(10))} for p in parts):
        return False
    if len(parts) == 1:
        return name.endswith(('.py', '.md')) or name == 'requirements.txt'
    return (parts[0] == 'assets' and not any(p.startswith('.') for p in parts)
            and parts[-1].lower() != 'background_custom.png'
            and Path(name).suffix.lower() in ('.png', '.jpg', '.jpeg', '.webp', '.bmp', '.json'))


def unpack_package(archive, destination):
    seen = set(); total = 0
    with zipfile.ZipFile(archive) as package:
        entries = [item for item in package.infolist() if not item.is_dir()]
        if not entries or len(entries) > 1000: raise ValueError('更新包文件数量异常')
        for item in entries:
            name = item.filename
            if not allowed_path(name) or stat.S_ISLNK(item.external_attr >> 16):
                raise ValueError('更新包包含不允许覆盖的文件：'+name)
            if name.casefold() in seen: raise ValueError('更新包有重复路径')
            seen.add(name.casefold()); total += item.file_size
            if total > MAX_EXPANDED: raise ValueError('更新包解压大小超出限制')
        if 'gui.py' not in seen or 'online_update.py' not in seen:
            raise ValueError('不是有效的助手增量更新包')
        for item in entries:
            target = destination/item.filename
            target.parent.mkdir(parents=True, exist_ok=True)
            with package.open(item) as source, target.open('wb') as output:
                shutil.copyfileobj(source, output)
    return [item.filename for item in entries]


class DownloadCancelled(Exception):
    """A user-requested cancellation; no installer should be launched."""


def download_update(payload, progress=lambda current, total: None, cancelled=lambda: False):
    def check_cancelled():
        if cancelled(): raise DownloadCancelled('下载已取消，当前版本未改变')
    check_cancelled()
    workspace = Path(tempfile.mkdtemp(prefix='dl-update-'))
    archive = workspace/'package.zip'; size = 0; digest = hashlib.sha256()
    with open_https(payload['url']) as response, archive.open('wb') as output:
        while True:
            check_cancelled()
            block = response.read(128 * 1024)
            if not block: break
            size += len(block)
            if size > payload['size']: raise ValueError('更新包大小与发布信息不符')
            digest.update(block); output.write(block); progress(size, payload['size'])
    check_cancelled()
    if size != payload['size'] or digest.hexdigest() != payload['sha256']:
        raise ValueError('更新包校验失败，未安装；请重新下载')
    stage = workspace/'stage'; stage.mkdir()
    unpack_package(archive, stage)
    check_cancelled()
    return workspace
