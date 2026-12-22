"""Optional AES ZIP transport. Keep plaintext credentials out of model inputs and SQLite."""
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


_SEP = r'[:：]|为|是'
_FIELD = (r'(?:(?:本次|新的?|回信|回复|解压|加密|压缩包|自定义|临时|一次性|邮件|ZIP)\s*)*(?:口令|密码)'
          r'|password|passcode|回复加密|回信加密|不加密|加密')
CONTROL_RE = re.compile(
    r'\s*(?:[-*•·]\s*|\d{1,2}[.、)]\s*)?'
    rf'(?P<field>{_FIELD})\s*(?P<sep>{_SEP})\s*(?P<value>.*)',
    re.I,
)
PASSWORD_HINT = re.compile(
    r'^(\s*(?:[-*•·]\s*|\d{1,2}[.、)]\s*)?[^\n]{0,24}(?:口令|密码|password|passcode)\s*(?:[:：]|为|是)\s*)(.*)$',
    re.I,
)
_SPLIT = re.compile(rf'(\s*[，,；;]\s*)(?=(?:{_FIELD})\s*(?:{_SEP}))', re.I)
_BARE_MODES = {'加密': True, '回复加密': True, '回信加密': True, '不加密': False}


def _is_secret(field):
    return field.lower() in ('password', 'passcode') or field.endswith(('口令', '密码'))


def _strip_bullet(part):
    return re.sub(r'^\s*(?:[-*•·]\s*|\d{1,2}[.、)]\s*)?', '', part).strip()


def _parse_line(line):
    parts = _SPLIT.split(line)
    segments, found, key, mode = [], False, '', None
    for pos in range(0, len(parts), 2):
        text = parts[pos]
        delim = parts[pos + 1] if pos + 1 < len(parts) else ''
        match = CONTROL_RE.fullmatch(text)
        field = value = None
        if match:
            field, value = match['field'], match['value'].strip()
        elif _strip_bullet(text) in _BARE_MODES:
            field = _strip_bullet(text)
            value = ''
        if field is None:
            segments.append((text, delim, None, None, None))
            continue
        found = True
        if _is_secret(field):
            if value and not key:
                key = value
        elif mode is None:
            if field in _BARE_MODES and not match:
                mode = _BARE_MODES[field]
            else:
                mode = value.lower() not in ('否', '不加密', '关闭', 'no')
        segments.append((text, delim, match, field, value))
    return segments, found, key, mode


def unparsed_key(text):
    for line in (text or '').splitlines()[:8]:
        _, found, _, _ = _parse_line(line)
        if PASSWORD_HINT.fullmatch(line) and not found:
            return True
    return False


def strip_key_lines(text):
    kept = [line for line in (text or '').splitlines() if not PASSWORD_HINT.fullmatch(line)]
    return '\n'.join(kept).strip() or None


def controls(text):
    lines, key, mode = [], '', None
    for line in (text or '').splitlines():
        segments, found, line_key, line_mode = _parse_line(line)
        if not found:
            lines.append(line)
            continue
        if line_key and not key:
            key = line_key
        if line_mode is not None and mode is None:
            mode = line_mode
        leftover = ''.join(part + delim for part, delim, match, field, _ in segments if field is None)
        leftover = leftover.strip().strip('，,；;').strip()
        if leftover:
            lines.append(leftover)
    return '\n'.join(lines) or None, key, mode


def redact_controls(text):
    """Keep the original mail readable for the local console, masking only secrets."""
    lines = []
    for line in (text or '').splitlines():
        segments, found, _, _ = _parse_line(line)
        if found:
            line = ''.join((part[:match.start('value')] + '[已隐藏]' if match and _is_secret(field)
                            else part) + delim
                           for part, delim, match, field, _ in segments)
        else:
            hint = PASSWORD_HINT.fullmatch(line)
            if hint:
                line = hint.group(1) + '[已隐藏]'
        lines.append(line)
    return '\n'.join(lines)


def _dpapi(data, decrypt):
    """Protect one history value for the current Windows user, without prompting."""
    import ctypes as ct
    if sys.platform != 'win32':
        raise OSError('Windows DPAPI unavailable')
    class Blob(ct.Structure):
        _fields_ = [('size', ct.c_uint32), ('data', ct.c_void_p)]
    buf = ct.create_string_buffer(data)
    src = Blob(len(data), ct.addressof(buf))
    purpose = ct.create_string_buffer(b'CodePost:ZIP-history:v1')
    entropy = Blob(len(purpose.raw), ct.addressof(purpose))
    dst = Blob()
    api = ct.WinDLL('crypt32', use_last_error=True)
    fn = api.CryptUnprotectData if decrypt else api.CryptProtectData
    # CRYPTPROTECT_UI_FORBIDDEN; deliberately not CRYPTPROTECT_LOCAL_MACHINE.
    if not fn(ct.byref(src), None, ct.byref(entropy), None, None, 1, ct.byref(dst)):
        raise ct.WinError(ct.get_last_error())
    try:
        return ct.string_at(dst.data, dst.size)
    finally:
        ct.windll.kernel32.LocalFree(ct.c_void_p(dst.data))


def protect(key):
    return _dpapi(key.encode('utf8'), False)


def reveal(blob):
    return _dpapi(blob, True).decode('utf8')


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


def pack(text, files, rid, text_name='reply.txt'):
    import pyzipper
    buf = io.BytesIO()
    with pyzipper.AESZipFile(buf, 'w', compression=pyzipper.ZIP_DEFLATED) as z:
        z.setpassword(task_key(rid).encode())
        z.setencryption(pyzipper.WZ_AES, nbits=256)
        if text is not None:
            z.writestr(text_name, text.encode())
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