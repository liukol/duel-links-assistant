"""Offline Ed25519 key generation and signed incremental release publishing."""
import argparse
import base64
import hashlib
import json
from pathlib import Path
import zipfile
from cryptography.hazmat.primitives import serialization
from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PrivateKey
from online_update import allowed_path, canonical, https_url, version_tuple, unpack_package
import tempfile


def keygen(path):
    key = Ed25519PrivateKey.generate()
    data = key.private_bytes(serialization.Encoding.PEM, serialization.PrivateFormat.PKCS8, serialization.NoEncryption())
    with path.open('xb') as output: output.write(data)
    return base64.b64encode(key.public_key().public_bytes(serialization.Encoding.Raw, serialization.PublicFormat.Raw)).decode('ascii')


def publish(source, output, private_key, version, url, notes):
    version_tuple(version); https_url(url)
    output.mkdir(parents=True, exist_ok=True)
    package = output/('dl-assistant-'+version.lstrip('v')+'.zip')
    paths = [p for p in source.rglob('*') if p.is_file() and allowed_path(p.relative_to(source).as_posix())]
    with zipfile.ZipFile(package, 'x', compression=zipfile.ZIP_DEFLATED) as archive:
        for path in sorted(paths): archive.write(path, path.relative_to(source).as_posix())
    with tempfile.TemporaryDirectory() as temporary:
        unpack_package(package, Path(temporary))
    payload = {'format': 1, 'version': version, 'min_updater': '0.5.1', 'url': url,
               'size': package.stat().st_size, 'sha256': hashlib.sha256(package.read_bytes()).hexdigest(), 'notes': notes}
    key = serialization.load_pem_private_key(private_key.read_bytes(), password=None)
    if not isinstance(key, Ed25519PrivateKey): raise ValueError('需要 Ed25519 发布私钥')
    envelope = {'payload': payload, 'signature': base64.b64encode(key.sign(canonical(payload))).decode('ascii')}
    (output/'latest.json').write_text(json.dumps(envelope, ensure_ascii=False, indent=2), encoding='utf-8')
    return package


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description='生成离线发布密钥或签名更新包；私钥请保存在发布目录以外')
    commands = parser.add_subparsers(dest='command', required=True)
    generate = commands.add_parser('keygen'); generate.add_argument('--private-key', required=True, type=Path)
    build = commands.add_parser('publish')
    for flag in ('source', 'output', 'private-key', 'notes-file'): build.add_argument('--'+flag, required=True, type=Path)
    build.add_argument('--version', required=True); build.add_argument('--url', required=True)
    args = parser.parse_args()
    if args.command == 'keygen': print('发布公钥：'+keygen(args.private_key))
    else: print(publish(args.source, args.output, args.private_key, args.version, args.url, args.notes_file.read_text(encoding='utf-8')))
