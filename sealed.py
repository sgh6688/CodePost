"""Optional AES ZIP transport. Never pass credentials to the model or SQLite."""
import io
import re
import sys
import sysconfig
import zipfile
from pathlib import Path


def enable_bundle(base, platform):
    # Native extensions must be unpacked, not imported from a wheel archive.
    folder = base / 'vendor' / 'win_amd64'
    if platform == 'win-amd64' and folder.is_dir() and str(folder) not in sys.path:
        sys.path.insert(0, str(folder))


enable_bundle(Path(__file__).resolve().parent, sysconfig.get_platform())


def controls(text):
    lines, key, mode = [], '', None
    for line in (text or '').splitlines():
        match = re.fullmatch(r'\s*(口令|解压口令|加密口令|回信加密|加密)\s*[:：](.*)', line)
        if not match:
            lines.append(line)
            continue
        field, value = match[1], match[2].strip()
        if field.endswith('口令'):
            key = value
        else:
            mode = value not in ('否', '不加密', '关闭', 'no')
    return '\n'.join(lines) or None, key, mode


def default_key(account):
    from desk import credential
    try:
        return credential('zip/default/' + account)
    except (ValueError, OSError, AttributeError):
        return ''


def task_key(rid, value=''):
    from desk import credential
    return credential('zip/job/' + rid, value)


def forget(rid):
    try:
        task_key(rid, None)
    except (ValueError, OSError, AttributeError):
        pass


def pack(text, files, rid):
    import pyzipper
    buf = io.BytesIO()
    with pyzipper.AESZipFile(buf, 'w', compression=pyzipper.ZIP_DEFLATED) as z:
        z.setpassword(task_key(rid).encode())
        z.setencryption(pyzipper.WZ_AES, nbits=256)
        z.writestr('reply.txt', text.encode())
        for i, item in enumerate(files, 1):
            z.writestr(f"{i:02d}-{item['filename']}", Path(item['path']).read_bytes())
    return buf.getvalue()

class NeedKey(Exception):
    pass


class InvalidArchive(Exception):
    pass


def inspect_files(items):
    locked = []
    for i, item in enumerate(items):
        raw = item['data']
        if not (raw.startswith(b'PK') or item['filename'].lower().endswith('.zip')):
            continue
        try:
            with zipfile.ZipFile(io.BytesIO(raw)) as z:
                if any(info.flag_bits & 1 for info in z.infolist()):
                    locked.append(i)
        except zipfile.BadZipFile:
            if item['filename'].lower().endswith('.zip'):
                raise InvalidArchive()
    return locked


def unpack(items, locked, key, limit):
    import pyzipper
    if not key:
        raise NeedKey()
    result = []
    remaining = limit
    for i, item in enumerate(items):
        if i not in locked:
            result.append(item)
            continue
        with pyzipper.AESZipFile(io.BytesIO(item['data'])) as z:
            if len(z.infolist()) > 128:
                raise InvalidArchive()
            for info in z.infolist():
                name = info.filename.replace(chr(92), '/')
                if (name.startswith('/') or ':' in name or '..' in name.split('/')
                        or (info.external_attr >> 16) & 0o170000 == 0o120000):
                    raise InvalidArchive()
                if info.is_dir():
                    continue
                if info.file_size > remaining or len(result) >= 128 or info.compress_type not in (0, 8):
                    raise InvalidArchive()
                try:
                    with z.open(info, pwd=key.encode()) as f:
                        data = f.read(remaining + 1)
                except (RuntimeError, pyzipper.BadZipFile) as exc:
                    raise NeedKey() from exc
                if len(data) != info.file_size or len(data) > remaining:
                    raise InvalidArchive()
                remaining -= len(data)
                result.append(dict(filename=name.split('/')[-1], data=data,
                                   request=name.lower() == 'request.txt' and bool(info.flag_bits & 1)))
    return result