import ctypes as ct
import json
import os
import re
import sqlite3
import subprocess
import sys
import tempfile
import time
from time import time as wall_clock
from contextlib import contextmanager, ExitStack
from pathlib import Path

import managed
import storage
import audit
import checks
import guard
import post as p

KEY_VISIBLE_MS = 30_000
DETAIL_MS = 600_000
VERSION = '2.10.0'
RUN_KEY = r'Software\Microsoft\Windows\CurrentVersion\Run'
AUTOSTART_VALUE = 'CodePost'


def markdown_plain(text):
    text = re.sub(r'\[([^\]]+)\]\([^)]+\)', r'\1', text)
    text = re.sub(r'`([^`]*)`', r'\1', text)
    return text.replace('**', '')


def parse_changelog(content):
    releases = []
    current = group = None
    for raw in content.splitlines():
        line = raw.strip()
        if line.startswith('## '):
            match = re.match(r'##\s+\[([^]]+)\](?:\s+-\s+(.+))?$', line)
            if not match:
                current = group = None
                continue
            current = {'version': match.group(1), 'date': (match.group(2) or '').strip(), 'groups': []}
            releases.append(current)
            group = None
        elif line.startswith('### ') and current is not None:
            group = {'title': line[4:].strip(), 'items': []}
            current['groups'].append(group)
        elif line.startswith(('- ', '* ')) and group is not None:
            group['items'].append(line[2:].strip())
        elif line and group is not None and group['items']:
            group['items'][-1] += ' ' + line
    return releases


def changelog_releases():
    content = Path(__file__).with_name('CHANGELOG.md').read_text(encoding='utf8')
    return parse_changelog(content)


def startup_command():
    exe = Path(sys.executable)
    windowless = exe.with_name('pythonw.exe')
    if os.name == 'nt' and windowless.is_file():
        exe = windowless
    launcher = Path(__file__).resolve().with_name('CodePost.pyw')
    return subprocess.list2cmdline([str(exe), str(launcher), '--autostart'])


def autostart_info(*, platform=None, registry=None, command=None):
    platform = os.name if platform is None else platform
    if platform != 'nt':
        return 'unsupported', ''
    reg = registry or __import__('winreg')
    expected = startup_command() if command is None else command
    try:
        with reg.OpenKey(reg.HKEY_CURRENT_USER, RUN_KEY) as key:
            value, _ = reg.QueryValueEx(key, AUTOSTART_VALUE)
    except FileNotFoundError:
        return 'missing', ''
    except OSError:
        return 'error', ''
    if not value:
        return 'missing', ''
    if value == expected:
        return 'active', ''
    return 'stale', ''


def set_autostart(enabled, *, platform=None, registry=None):
    platform = os.name if platform is None else platform
    if platform != 'nt':
        if enabled:
            raise ValueError('开机自启动仅支持 Windows')
        return False
    reg = registry or __import__('winreg')
    if enabled:
        with reg.CreateKey(reg.HKEY_CURRENT_USER, RUN_KEY) as key:
            reg.SetValueEx(key, AUTOSTART_VALUE, 0, reg.REG_SZ, startup_command())
        return True
    try:
        with reg.OpenKey(reg.HKEY_CURRENT_USER, RUN_KEY) as key:
            reg.DeleteValue(key, AUTOSTART_VALUE)
    except FileNotFoundError:
        pass
    except OSError as exc:
        if getattr(exc, 'winerror', None) != 2:
            raise
    return False


def autostart_value(*, platform=None, registry=None):
    """登录启动项里保存的命令；不存在、不可读或非 Windows 时返回空串。"""
    if (os.name if platform is None else platform) != 'nt':
        return ''
    reg = registry or __import__('winreg')
    try:
        with reg.OpenKey(reg.HKEY_CURRENT_USER, RUN_KEY) as key:
            value, _ = reg.QueryValueEx(key, AUTOSTART_VALUE)
    except OSError:
        return ''
    return value if isinstance(value, str) else ''


def autostart_target(command):
    """从启动命令里取程序入口（*.pyw）路径；无法识别时返回空串。"""
    if not isinstance(command, str) or not command.strip():
        return ''
    import shlex
    try:
        parts = shlex.split(command, posix=False)
    except ValueError:
        return ''
    for part in parts[1:]:
        item = part.strip('"')
        if item.lower().endswith('.pyw'):
            return item
    return ''


def launcher_version(launcher):
    """读取另一份程序入口旁 desk.py 的 VERSION；读不到返回空串。"""
    try:
        with open(Path(launcher).with_name('desk.py'), encoding='utf8', errors='replace') as handle:
            head = handle.read(4096)
    except OSError:
        return ''
    found = re.search(r"^VERSION\s*=\s*['\"]([0-9][0-9.]*)['\"]", head, re.M)
    return found.group(1) if found else ''


def version_key(text):
    """把 x.y.z 转成可比较的元组；无法识别时返回空元组。"""
    parts = str(text).split('.')
    return tuple(int(x) for x in parts if x.isdigit()) if all(x.isdigit() for x in parts) else ()


def autostart_platform():
    return os.name == 'nt'


def autostart_action(state_value, command, keep, own_launcher):
    """按启动项现状决定动作：('skip', '')、('fix', '') 或 ('ask', 信息)。"""
    if state_value in ('active', 'error'):
        return ('skip', '')
    own = Path(own_launcher).resolve()
    target = autostart_target(command)
    if not target or not Path(target).is_file():
        return ('fix', '')
    target_path = Path(target).resolve()
    if target_path == own:
        return ('skip', '')
    pair = f'{target_path}|{own}'
    if keep == pair:
        return ('skip', '')
    other = launcher_version(target)
    other_key = version_key(other)
    older = not other_key or other_key < version_key(VERSION)
    newer = bool(other_key) and other_key > version_key(VERSION)
    return ('ask', {'dir': str(target_path.parent), 'other': other, 'older': older,
                    'newer': newer, 'pair': pair})


def profile_folder():
    override = os.environ.get("CODEPOST_PROFILE_DIR")
    if override:
        return Path(override)
    if os.name == "nt":
        base = os.environ.get("APPDATA") or str(Path.home() / "AppData" / "Roaming")
    else:
        base = os.environ.get("XDG_CONFIG_HOME") or str(Path.home() / ".config")
    return Path(base) / "CodePost"


# The launcher may create this directory; never create program-local data.
home = _initial_home = profile_folder() / 'data'


def profile_path():
    return profile_folder() / "settings.json"


def save_profile(c):
    path = profile_path()
    path.parent.mkdir(parents=True, exist_ok=True)
    save(path, c)
    return path


def history_candidates(folder):
    return Path(folder) / 'data' / 'settings.json', Path(folder) / 'settings.json'


def history_settings(folder):
    folder = Path(folder)
    if folder.is_file() and folder.name == "settings.json":
        return folder
    for path in history_candidates(folder):
        if path.is_file():
            return path
    raise FileNotFoundError("未找到历史版本配置 data/settings.json")


def diagnostic_summary(area, text, level):
    # Keep only known classifications and numeric codes, even for nested errors.
    row = audit.diagnostic_row('system', '', area, text, level)
    parts = [row['outcome']]
    if isinstance(text, str):
        match = re.search(r'(?:^| · )退出码 (-?[0-9]{1,10})(?: · |$)', text)
        if match:
            parts.append('退出码 ' + match[1])
        if text == '收信失败':
            parts[0] = text
    if 'error_type' in row:
        parts.append(row['error_type'])
    parts.extend(f'{k}={v}' for k, v in row['context'].items())
    if row.get('hint'):
        parts.append(row['hint'])
    if 'job' in row:
        parts.insert(0, f"#{row['job']}")
    elif 'intake' in row:
        parts.insert(0, f"流水 #{row['intake']}")
    return ' · '.join(parts)


def record(area, text, level="INFO"):
    if not isinstance(area, str) or area not in audit.LOG_STAGES:
        area = '系统'
    if not isinstance(level, str) or level not in audit.LOG_LEVELS:
        level = 'WARN'
    # Legacy producers can still supply pre-2.1 previews and exception text.
    # Rebuild a metadata-only event, rather than removing a matched value.
    # CodePost-composed business detail (sender, subject, rule, config paths) is
    # explicitly marked with audit.Detail and kept for local troubleshooting.
    if (not isinstance(text, str) or (not isinstance(text, audit.Detail) and re.search(
            r'[\r\n@]|回复详情|回答摘要|(?:主题|正文|发件人|收件人|口令|密码|附件路径)(?:[:：]| (?!·))|'
            r'cwd=|(?:token|password|secret)\s*[:=]|(?:Error|Exception)[:(]|[A-Z]:[\\/]', text, re.I))):
        text = diagnostic_summary(area, text, level)
    try:
        audit.log(home, area, text, level)
    except (sqlite3.Error, OSError) as exc:
        try:
            safe = diagnostic_summary(area, text, level)
            audit.append_log(home, time.strftime('%Y-%m-%d %H:%M:%S') +
                f' {level} {area} | {safe} · 日志库异常 {type(exc).__name__}\n', audit.log_kind(area, text))
        except OSError:
            pass


fields = "account login allow key imap imap_port imap_mode smtp smtp_port smtp_mode workspace opencode_path poll_seconds mail_limit_mb api_port guard_words guard_prompt rate_limit_pm encrypt_reply cross_mail concurrency timeout_minutes progress_notice autostart data_dir autostart_keep".split()


NOTICE_MODES = ('关闭', '5分钟', '5和30分钟')


def save(path, c):
    p.validate(c)
    payload = {k: c[k] for k in fields if k in c}
    if 'data_dir' in c:
        payload['data_dir'] = str(storage.checked(c['data_dir']))
    tmp = path.with_suffix(".new")
    tmp.write_text(
        json.dumps(payload, ensure_ascii=False, indent=2),
        encoding="utf8",
    )
    tmp.replace(path)


def load(path):
    c=json.loads(path.read_text(encoding="utf8"))
    if not isinstance(c, dict):
        raise ValueError('配置格式无效')
    c.setdefault('concurrency','3')
    c.setdefault('timeout_minutes','60')
    c.setdefault('progress_notice','关闭')
    c.setdefault('autostart','否')
    c.setdefault('autostart_keep','')
    c.setdefault("poll_seconds",30)
    c.setdefault("mail_limit_mb",20)
    c.setdefault("guard_words","")
    c.setdefault("guard_prompt",guard.DEFAULT_PROMPT)
    c.setdefault("rate_limit_pm",p.RATE_PM)
    return p.validate(c)


def startup_home(*, setup=None):
    shared = profile_path()
    shared.parent.mkdir(parents=True, exist_ok=True)
    if shared.exists():
        config = json.loads(shared.read_text(encoding='utf8'))
        if 'data_dir' in config:
            active = storage.checked(config['data_dir'])
            # A swap interrupted before startup may have left no usable root DB.
            # Never open/create one until recovery has inspected this generation.
            if os.path.lexists(active / '.codepost'):
                with ExitStack() as locks, storage.Trace(active, '清理恢复') as trace:
                    trace.mark('获取后台锁')
                    handle = lock_open(active)
                    if handle is None:
                        trace.mark('检查清理状态')
                        state = storage.cleanup_state(active)
                        if state and state['phase'] in ('staging', 'swapping'):
                            raise ValueError('主库清理尚未结束，请稍后重新启动')
                    else:
                        locks.callback(lock_close, handle)
                        storage.recover_cleanup(active)
            if not (active / 'queue.db').is_file():
                raise ValueError('当前目录缺少 queue.db，请恢复数据后重试；不会自动启用旧副本')
            storage.validate_existing(active, attachments=False)
            if 'account' in config:
                load(shared)
            return active
    if shared.exists() or setup not in ('new', 'import'):
        raise ValueError('启动配置缺失或无效，请选择现有数据目录；首次使用可新建数据')
    target = storage.checked(shared.parent / 'data', create=True)
    # Import is a separate, explicit choice; new setup never replays an old queue.
    if setup == 'import':
        return move_data(audit.ROOT / 'data', target, upgrade=True)
    with tempfile.TemporaryDirectory(dir=shared.parent) as empty:
        return move_data(Path(empty), target, upgrade=True)


def relink_data(target):
    """Reconnect an existing directory; never copy, initialize or rewrite it."""
    target = Path(target)
    storage.safe_directory(target)
    target = storage.checked(target)
    shared = profile_path()
    shared.parent.mkdir(parents=True, exist_ok=True)
    storage.safe_directory(shared.parent)
    if target == shared.parent.resolve():
        raise ValueError('请选择独立于启动配置的数据目录')
    handle = lock_open(target)
    if handle is None:
        raise ValueError('数据目录正被占用，请稍后重试')
    try:
        state = storage.cleanup_state(target)
        if state and state['phase'] in ('staging', 'swapping'):
            raise ValueError('所选目录有未完成的主库清理，请恢复后重试')
        storage.validate_existing(target)
        if not storage._safe(target / 'settings.json'):
            raise ValueError('所选数据目录缺少 settings.json，请恢复配置后重试')
        c = dict(load(target / 'settings.json'), data_dir=str(target))
        p.validate(c)
        # Keep prior startup evidence, including malformed JSON. Unique files
        # avoid overwriting an interrupted settings.new or a previous recovery.
        if storage._safe(shared):
            with tempfile.NamedTemporaryFile(dir=shared.parent, prefix='settings.relink-',
                                             suffix='.bak', delete=False) as backup:
                backup.write(shared.read_bytes())
        payload = {k: c[k] for k in fields if k in c}
        with tempfile.NamedTemporaryFile('w', encoding='utf8', dir=shared.parent,
                                         prefix='settings.relink-', delete=False) as out:
            temp = Path(out.name)
            try:
                json.dump(payload, out, ensure_ascii=False, indent=2)
                out.flush()
                os.fsync(out.fileno())
            except BaseException:
                temp.unlink(missing_ok=True)
                raise
        try:
            os.replace(temp, shared)
        finally:
            temp.unlink(missing_ok=True)
        return target
    finally:
        lock_close(handle)


def migration_notice(source, target):
    source, target, profile = Path(source).resolve(), Path(target).resolve(), profile_folder().resolve()
    retained = f'请保留启动配置目录：\n{profile}\n其中 settings.json 保存数据位置；desktop.lock 用于防止重复打开，关闭后删除也会在下次启动重建。不要删除整个启动配置目录。'
    protected = (profile, target)
    overlap = any(source == x or source in x.parents or x in source.parents for x in protected)
    # The usual profile/data leaf is deletable; its parent profile is not.
    if profile in source.parents and not (source == target or source in target.parents or target in source.parents):
        overlap = False
    advice = '此旧目录与启动配置或当前数据目录重叠，不能整目录删除；请只核对清理旧数据文件。' if overlap else '确认新位置的历史记录和附件正常后，可以删除上述旧数据目录。'
    return f'迁移完成，当前数据目录：\n{target}\n\n原数据目录（原件保留）：\n{source}\n{advice}\n\n{retained}'


def startup_dialog(root):
    """Explicit setup/reconnect choices. Cancellation never creates a queue."""
    import tkinter as tk
    from tkinter import ttk, filedialog, messagebox
    result = None
    win = tk.Toplevel(root)
    if root.state() not in ('withdrawn', 'iconic'):
        win.transient(root)
    win.title('选择数据目录')
    ttk.Label(win, text='欢迎使用 CodePost 飞笺。\n\n'
                        '• 第一次使用：点「首次使用：新建数据」，稍后按提示填写邮箱和配置。\n'
                        '• 已有历史数据：点「选择现有数据目录」，选择包含 queue.db 和 settings.json 的原数据目录。\n\n'
                        '程序不会自动导入旧副本，也不会覆盖已有数据。', padding=16, justify='left').pack()

    def attempt(action):
        nonlocal result
        try:
            value = action()
        except Exception:
            messagebox.showerror('数据目录不可用',
                '未切换数据目录。请核对本机路径、数据库、附件和有效的 settings.json，关闭占用该目录的飞笺后重试。原数据未覆盖。', parent=win)
            return
        if value is not None:
            result = value
            win.destroy()

    def existing():
        folder = filedialog.askdirectory(title='选择现有数据目录（含 queue.db 和 settings.json）', parent=win, mustexist=True)
        return relink_data(Path(folder)) if folder else None

    ttk.Button(win, text='选择现有数据目录', command=lambda: attempt(existing)).pack(padx=16, pady=6, fill='x')
    if not profile_path().exists():
        ttk.Button(win, text='首次使用：新建数据', command=lambda: attempt(lambda: startup_home(setup='new'))).pack(padx=16, pady=6, fill='x')
        if (audit.ROOT / 'data').is_dir():
            def legacy():
                source = audit.ROOT / 'data'
                active = startup_home(setup='import')
                messagebox.showinfo('迁移完成', migration_notice(source, active), parent=win)
                return active
            ttk.Button(win, text='从程序旁旧 data 目录导入', command=lambda: attempt(legacy)).pack(padx=16, pady=6, fill='x')
    ttk.Button(win, text='取消启动', command=win.destroy).pack(padx=16, pady=12)
    win.update_idletasks()
    width, height = win.winfo_reqwidth(), win.winfo_reqheight()
    sw, sh = root.winfo_screenwidth(), root.winfo_screenheight()
    win.geometry(f'{width}x{height}+{max(0, (sw-width)//2)}+{max(0, (sh-height)//2-20)}')
    win.deiconify()
    win.lift()
    win.focus_force()
    win.wait_visibility()
    win.grab_set()
    win.focus_set()
    root.wait_window(win)
    return result


def cleanup_data(root):
    with ExitStack() as locks, storage.Trace(root, '清理主库') as trace:
        trace.mark('获取后台锁')
        handle = lock_open(root)
        if handle is None:
            raise ValueError('数据目录正被占用，请稍后重试')
        locks.callback(lock_close, handle)
        trace.mark('检查当前目录')
        if json.loads(profile_path().read_text(encoding='utf8')).get('data_dir') != str(root):
            raise ValueError('数据目录已变更，请重新启动')
        db = root / 'queue.db'
        previous_size = db.stat().st_size
        storage.cleanup_in_place(root)
        size = db.stat().st_size
        trace.mark('清理完成', before=previous_size, after=size)
        return previous_size, size


def move_data(source, target, *, upgrade=False):
    # Do not modify legacy data or create a log tree on first installation.
    with ExitStack() as locks, storage.Trace(None if upgrade else source, '迁移数据') as trace:
        trace.mark('检查目标目录')
        target = storage.checked(target, source=source)
        if not upgrade:
            trace.mark('检查当前目录')
            shared = profile_path()
            if not shared.is_file() or json.loads(shared.read_text(encoding='utf8')).get('data_dir') != str(source):
                raise ValueError('数据目录已变更，请重新启动')
            if not (source / 'queue.db').is_file():
                raise ValueError('原数据库不可用，请恢复后重试')
        trace.mark('获取后台锁')
        handle = lock_open(source) if source.is_dir() else lock_open(profile_folder(), 'setup.lock')
        if handle is None:
            raise ValueError('数据目录正被占用，请稍后重试')
        locks.callback(lock_close, handle)
        with storage.staged_copy(source, target, upgrade=upgrade):
            trace.mark('切换配置')
            cfg = target / 'settings.json'
            if cfg.exists():
                c = dict(load(cfg), data_dir=str(target))
                save(cfg, c)
            elif profile_path().exists() and 'account' in json.loads(profile_path().read_text(encoding='utf8')):
                c = dict(load(profile_path()), data_dir=str(target))
            else:
                c = None
            if c:
                save_profile(c)
            else:
                # No account yet: pin the verified queue without fabricating settings.
                tmp = profile_path().with_suffix('.new')
                tmp.write_text(json.dumps({'data_dir': str(target)}), encoding='utf8')
                tmp.replace(profile_path())
        if not upgrade:
            trace.folder = target
            trace.mark('迁移完成')
        return target


def lock_open(folder=None, name="worker.lock"):
    path = (folder or home) / name
    storage._safe(path)
    f = path.open("a+b")
    try:
        f.seek(0)
        if os.name == "nt":
            import msvcrt

            msvcrt.locking(f.fileno(), msvcrt.LK_NBLCK, 1)
        else:
            import fcntl

            fcntl.flock(f, fcntl.LOCK_EX | fcntl.LOCK_NB)
    except OSError:
        f.close()
        return None
    return f


def lock_close(f):
    try:
        f.seek(0)
        f.truncate(0)
        f.flush()
    except OSError:
        pass
    try:
        f.seek(0)
        if os.name == "nt":
            import msvcrt

            msvcrt.locking(f.fileno(), msvcrt.LK_UNLCK, 1)
        else:
            import fcntl

            fcntl.flock(f, fcntl.LOCK_UN)
    except OSError:
        pass
    finally:
        f.close()


def lock_note(handle, **info):
    """Record the running panel in a held lock file; the OS lock keeps byte 0."""
    record_data = dict(version=VERSION, dir=str(Path(__file__).resolve().parent),
                       pid=os.getpid(), started=time.strftime('%Y-%m-%d %H:%M:%S'))
    record_data.update(info)
    payload = json.dumps(record_data, ensure_ascii=False).encode('utf8')
    handle.seek(0)
    handle.truncate(0)
    handle.write(b'\n')
    handle.write(payload)
    handle.flush()


def lock_info(path):
    """Read a lock note; empty, legacy or damaged content means unknown."""
    try:
        with Path(path).open('rb') as stream:
            stream.seek(1)
            info = json.loads(stream.read(8192).decode('utf8'))
    except (OSError, ValueError, UnicodeDecodeError):
        return None
    if not isinstance(info, dict):
        return None
    if not isinstance(info.get('version'), str) or not isinstance(info.get('dir'), str):
        return None
    return info


def instance_notice(info):
    """(title, body) for another running panel, using only versions and folders."""
    version = info.get('version') if isinstance(info, dict) else ''
    folder = info.get('dir') if isinstance(info, dict) else ''
    other = version_key(version) if isinstance(version, str) else ()
    if not other or not isinstance(folder, str) or not folder:
        return ('飞笺已在运行',
                '已有一个飞笺在运行，版本未知（可能是较旧的版本）。请先在托盘里退出它，再打开这一份。')
    if other < version_key(VERSION):
        return ('已有旧版本正在运行',
                f'已有版本 {version} 正在运行：{folder}。请先退出旧版本，再打开这一份（{VERSION}）。')
    if other == version_key(VERSION):
        return ('飞笺已在运行',
                f'版本 {version} 已在运行（{folder}）。请先在托盘里退出它，再重新打开。')
    return ('已有更新的版本正在运行',
            f'正在运行的是版本 {version}：{folder}。建议直接使用那一份，或者先退出它再打开这一份（{VERSION}）。')


_worker_entry = __name__ == '__main__' and sys.argv[1:] == ['worker']


@contextmanager
def lock():
    f = lock_open()
    try:
        # A worker may have resolved the old profile just before a migration.
        if f is not None and _worker_entry:
            selected = json.loads(profile_path().read_text(encoding='utf8'))['data_dir']
            yield Path(selected).resolve() == home
        else:
            yield f is not None
    finally:
        if f is not None:
            lock_close(f)


def credential(name, value=""):
    from ctypes.wintypes import DWORD, FILETIME, LPWSTR

    class Cred(ct.Structure):
        _fields_ = [
            ("flags", DWORD),
            ("kind", DWORD),
            ("target", LPWSTR),
            ("comment", LPWSTR),
            ("written", FILETIME),
            ("size", DWORD),
            ("blob", ct.c_void_p),
            ("persist", DWORD),
            ("count", DWORD),
            ("attrs", ct.c_void_p),
            ("alias", LPWSTR),
            ("user", LPWSTR),
        ]

    lib = ct.WinDLL("Advapi32", use_last_error=True)
    target = "CodePost/" + name
    if value is None:
        if not lib.CredDeleteW(ct.c_wchar_p(target), 1, 0) and ct.get_last_error() != 1168:
            raise OSError('凭据清除失败')
        return
    if value:
        raw = value.encode("utf-16-le")
        buf = ct.create_string_buffer(raw)
        item = Cred(
            kind=1,
            target=target,
            size=len(raw),
            blob=ct.addressof(buf),
            persist=2,
            user=name,
        )
        if not lib.CredWriteW(ct.byref(item), 0):
            raise OSError("凭据写入失败")
        return value
    ptr = ct.POINTER(Cred)()
    if not lib.CredReadW(ct.c_wchar_p(target), 1, 0, ct.byref(ptr)):
        code = ct.get_last_error()
        if name.startswith('zip/default/') and code != 1168:
            raise ct.WinError(code)
        raise ValueError("请输入密码：" + name)
    try:
        return ct.string_at(ptr.contents.blob, ptr.contents.size).decode("utf-16-le")
    finally:
        lib.CredFree(ptr)


def service(c, emit):
    folder = c.get('workspace') or str(Path.home() / 'CodePostWorkspace')
    from adapter import Channel
    return Channel(folder, emit, executable=c.get("opencode_path", ""))


def start_label(active, starting, stopping, status):
    if stopping and (active or starting):
        return '停止中'
    if starting or (active and ('正在检查' in status or '首次收信' in status)):
        return '启动中'
    if active:
        if '暂停收信' in status or '容量阈值' in status:
            return '收信暂停'
        return '重试中' if '失败' in status else '运行中'
    return '重新启动' if '失败' in status or '暂停' in status else '启动'


def worker(preflight=False):
    import scheduler
    with lock() as acquired:
        if not acquired:
            return
        status = home / "status.txt"
        stop = home / "stop"
        cfg = home / "settings.json"

        def report(text, *, log=True):
            text = f"PID {os.getpid()} · " + text
            if not status.exists() or status.read_text(encoding="utf8") != text:
                tmp = status.with_suffix('.new')
                tmp.write_text(text, encoding='utf8')
                tmp.replace(status)
                if not log:
                    return
                record(
                    "后台",
                    text,
                    "ERROR" if "失败" in text or "暂停" in text else "INFO",
                )

        api = db = pool = None
        try:
            c = load(cfg)
            pw = credential(c["account"])
            api = service(c, record)
            gate = lock_open(home, 'admission.lock')
            if gate is None:
                raise ValueError('手动收信正在入库，请待完成后重新启动')
            try:
                db = p.open_db(home / "queue.db", record)
            finally:
                lock_close(gate)
            if preflight:
                report('正在检查 IMAP、SMTP 和 OpenCode · 尚未开始收信')
                errors = []
                passed = set()
                def observe(area, text, level):
                    area = area if area in ('IMAP', 'SMTP', 'OpenCode') else '自检'
                    safe = diagnostic_summary(area, text, level)
                    # Steps come from CodePost's own check code; keep them
                    # readable instead of replacing every step with 「记录」.
                    # Failures still pass through the safe summary (no raw detail).
                    record(area, audit.Detail(safe if level == 'ERROR' else text), level)
                    if level == 'ERROR':
                        errors.append(area + ' · ' + safe)
                    if level == 'INFO' and text.startswith('通过'):
                        passed.add(area)
                checks.run(c, pw, api, observe)
                if stop.exists():
                    report('已停止')
                    return
                missing = sorted({'IMAP','SMTP','OpenCode'} - passed)
                if errors or missing:
                    report('启动失败 · ' + ('；'.join(errors) or '未通过：'+'、'.join(missing)))
                    return
            report('首次收信 · 正在建立收件进度')
            delay = c['poll_seconds']
            due = 0
            interrupted = False
            woke = False
            pool = scheduler.Pool(home, c, api, lambda m: p.smtp(c, pw, m, lambda step: record('SMTP', step)), record)
            pool.start(db)

            def poll_log(area, text, level='INFO'):
                nonlocal interruption
                if area == 'IMAP' and text.startswith('收信中断'):
                    interruption = text
                else:
                    record(area, text, level)

            while not stop.exists():
                offset = wall_clock() - time.monotonic()
                if load(cfg) != c:
                    report("配置已变，请重启")
                    return
                if time.monotonic() >= due:
                    interruption = None
                    try:
                        paused = audit.capacity(home)
                        status_in = paused or p.poll(db, c, pw, poll_log)
                        if interrupted and not paused:
                            interrupted = False
                            record('IMAP', '收信恢复', 'INFO')
                            if not woke:
                                pool.recheck()
                        delay = c['poll_seconds']
                        if '暂停' in status_in:
                            report(status_in)
                        else:
                            report('收信：' + status_in + f' · 约每 {delay} 秒检查一次')
                    except Exception as e:
                        record('IMAP', interruption or '收信中断 · ' + p.reason(e),
                               'INFO' if interrupted else 'ERROR')
                        interrupted = True
                        status_in = "收信失败 · " + p.reason(e)
                        delay = min(900, delay * 2)
                        report(status_in + f' · {delay} 秒后重试', log=False)
                    due = time.monotonic() + delay
                if stop.exists():
                    break
                pool.publish(db)
                before, wall = time.monotonic(), wall_clock()
                time.sleep(3)
                now, real = time.monotonic(), wall_clock()
                # On machines whose monotonic clock stops during suspend, the
                # clock offset changes even if suspend occurred inside poll().
                woke = max(now - before, real - wall, real - now - offset) >= 15
                if woke:
                    due = 0
                    pool.recheck()
            pool.close()
            pool = None
            api.close()
            report("已停止")
        except Exception as e:
            report('后台失败 · ' + p.reason(e))
        finally:
            if pool:
                pool.close()
            if db is not None:
                db.close()
            if api:
                api.close()


def log_text(folder, kind='task'):
    dbfile = folder / 'queue.db'
    if not dbfile.exists():
        return ''
    from contextlib import closing
    try:
        with closing(sqlite3.connect(dbfile.resolve().as_uri()+'?mode=ro', uri=True,timeout=.15)) as db:
            table = audit.LOG_TABLES[kind]
            rows = []
            if db.execute("SELECT 1 FROM sqlite_master WHERE type='table' AND name=?", (table,)).fetchone():
                rows = db.execute(f'SELECT stamp,level,area,detail FROM {table} ORDER BY id DESC LIMIT 120').fetchall()
        if kind == 'system':
            events = [(t,l,a,d) for t,a,d,l in audit.storage_records(folder)]
            rows.extend(reversed(events))
            rows.sort(key=lambda r:r[0], reverse=True)
        return '\n'.join(f'{t[11:19]}  {level}  {area} | {detail}' for t,level,area,detail in reversed(rows[:120]))
    except sqlite3.Error:
        return ''


def after_clear(cleared, full):
    if not cleared:
        return full
    if full == cleared:
        return ''
    if full.startswith(cleared):
        return full[len(cleared):].lstrip('\n')
    old, new = cleared.splitlines(), full.splitlines()
    for k in range(len(old)):
        overlap = old[k:]
        if overlap and new[:len(overlap)] == overlap:
            return '\n'.join(new[len(overlap):])
    return full


def exit_ready(stop, free, busy):
    if not stop.exists():
        stop.touch()
    return free and not busy


HELP = {
    'concurrency': ('并发上限','默认 3，范围 1–8。同会话按顺序处理。不同会话共用工程目录，若可能同时修改同一文件，请设为 1。'),
    'timeout_minutes': ('任务超时','默认 60 分钟，范围 1–240。超时或手动终止后，服务端可能仍在执行，请先核对结果。异常通知为明文，不含业务答复。'),
    'account': ('邮箱账号', '这是CodePost用来收取任务、发送答复的通道邮箱。\n\n例如：codepost@example.org。发送任务时，收件人栏只填这个地址。如需自己发任务，可将它加入允许通信的邮箱。'),
    'password': ('邮箱密码', '用于登录 IMAP 和 SMTP。请按邮件服务要求填写邮箱密码或邮件客户端授权码，不是模型密钥。\n\n保存后，凭据由当前 Windows 用户的凭据管理器保管。****** 只表示已保存，不是实际密码。留空沿用，输入新值并保存即可更新。'),
    'login': ('登录名（选填）', '这是连接邮件服务器时使用的用户名。默认留空，程序会使用完整邮箱地址。\n\n只有在邮件服务器要求用工号、短用户名等方式登录时才填写。它不会改变收发邮件的地址。'),
    'key': ('主题标记 Key', ''),
    'allow': ('允许通信的邮箱', '只有这里列出的发件人才能通过邮件向 OpenCode 提交任务。请只授权可信人员。\n\n每行一个完整邮箱地址，按实际发件地址填写，区分大小写。例如：\ndev@example.org\nreview@example.org\n\n可填写通道邮箱本身，仅限能验证发件身份的可信邮件系统。不要填显示名或通配符。即使在名单中，邮件主题也必须包含 Key。移除地址并保存后，该地址不能通过回复旧邮件继续使用。'),
    'imap': ('IMAP 收信设置', 'CodePost通过 IMAP 只读检查收件箱，不主动把邮件标记为已读。\n\n填写收信服务器主机名，不要加 https://。TLS 常用 993，STARTTLS 常用 143，以邮件服务提供方提供的参数为准。首次启动建立起点后才处理新信。'),
    'smtp': ('SMTP 发信设置', 'CodePost通过 SMTP 把答复发回获准的原发件人。\n\n填写发信服务器主机名。TLS 常用 465，STARTTLS 常用 587，以邮件服务提供方提供的参数为准。「连接检查」只验证登录，不发信；「诊断中心」内的「自发自收测试」经确认会给通道邮箱自己发信。'),
    'mail_limit_mb': ('附件上限（MB）', '单个附件解码后的大小上限，默认 20 MB，可填 1–200 的整数。\n\n读取整封邮件时会为 Base64 编码和邮件头开销自动放宽约 1/3 加 2 MB；超过上限的来信不会交给模型，会回复失败说明。回信附件也按此上限检查。'),
    'workspace': ('OpenCode 工程目录', '选择希望 OpenCode 处理的项目根目录，相当于先进入该目录再启动 OpenCode。\n\n建议使用独立工作副本，避免与手动开发互相覆盖。不要选择CodePost安装目录及其上、下级。工程目录不是权限沙箱，请在 OpenCode 中另行限制文件和工具权限。'),
    'opencode_path': ('OpenCode 程序路径', '留空自动查找，或选择本机可信的 OpenCode 命令行程序（如 opencode.exe 或 opencode.cmd）。不要填写文件夹、桌面快捷方式或启动参数。\n\n可在终端运行 where.exe opencode 查看已安装的位置，保存后点「诊断中心」检查连接。'),
}


def help_text(key, marker=''):
    if key != 'key':
        return HELP[key][1]
    tag = marker.strip() or '[OC]'
    return ('Key 用来区分任务邮件和普通邮件，不是密码，也不是 API Key。标记不能为空。\n\n'
            f'邮件主题示例：{tag} 测试查询接口\n\n'
            '标记可以出现在主题的任意位置，区分大小写。只写在正文里无效。回复追问时也要保留标记。\n\n'
            '只有发件人在允许名单内、收件人栏仅填写通道邮箱时，带标记的邮件才可能被受理。')


def open_console(viewer):
    os.startfile(viewer.url)


STARTUP_NOTICE_LEAD = ('CodePost 飞笺是 OpenCode 等智能体的邮件交互通道。'
                       '邮件指令可能触发本机文件访问、代码修改和结果回传，请仅在可信环境中使用。')
STARTUP_NOTICE_POINTS = (
    '不通过本通道处理、传输国家秘密、工作秘密、商业秘密，以及其他未经授权对外提供的资料。',
    '不提交危险命令、破坏性操作、实际资金操作或其他违法违规任务。',
    '不传输账号密码、私钥、访问令牌等身份凭据，不向智能体开放与任务无关的敏感目录。',
    '仅授权可信邮箱，并确认使用者具备相应资料的访问、处理和外发权限。',
)
STARTUP_NOTICE_FOOT = ('安全提示与关键词检查不能替代保密审查；'
                       '未命中关键词不代表内容可以外发，加密发送也不改变资料的保密要求。')
STARTUP_NOTICE = (STARTUP_NOTICE_LEAD + '\n\n请遵守法律法规、所在单位的安全保密要求及本项目使用约定：\n'
                  + '\n'.join('• ' + item for item in STARTUP_NOTICE_POINTS)
                  + '\n\n' + STARTUP_NOTICE_FOOT)


def write_notice(text, blocks):
    """Lay out a notice with readable paragraphs and hanging-indent bullets."""
    text.tag_configure('body', spacing3=8)
    text.tag_configure('item', lmargin1=6, lmargin2=24, spacing3=6)
    text.tag_configure('foot', spacing1=10)
    for kind, value in blocks:
        if kind == 'bullet':
            text.insert('end', '•   ' + value + '\n', 'item')
        elif kind == 'foot':
            text.insert('end', value, 'foot')
        else:
            text.insert('end', value + '\n\n', 'body')


def safety_notice(root, on_continue, on_exit):
    """Count real elapsed time only after the reading window is mapped."""
    import math
    import tkinter as tk
    from tkinter import ttk
    from tkinter.scrolledtext import ScrolledText
    win = tk.Toplevel(root)
    win.withdraw()
    win.transient(root)
    win.title('安全使用须知')
    frame = ttk.Frame(win, padding=20)
    frame.pack(fill='both', expand=True)
    ttk.Label(frame, text='安全使用须知', font=('', 15, 'bold')).pack(anchor='w', pady=(0, 12))
    text = ScrolledText(frame, width=72, height=18, wrap='char', padx=16, pady=14,
                        relief='flat', borderwidth=0)
    write_notice(text, [('body', STARTUP_NOTICE_LEAD), ('body', '请遵守法律法规、所在单位的安全保密要求及本项目使用约定：'),
                        *[('bullet', point) for point in STARTUP_NOTICE_POINTS],
                        ('foot', STARTUP_NOTICE_FOOT)])
    text.configure(state='disabled')
    text.pack(fill='both', expand=True)
    foot = ttk.Frame(frame)
    foot.pack(fill='x', pady=(12, 0))
    started = None
    timer = None

    def dismiss(callback):
        if started is None or time.monotonic() - started < 10:
            return 'break'
        if timer:
            win.after_cancel(timer)
        win.grab_release()
        win.destroy()
        callback()
        return 'break'

    proceed = ttk.Button(foot, text='请阅读（剩余 10 秒）', state='disabled', command=lambda: dismiss(on_continue))
    proceed.pack(side='left')
    leave = ttk.Button(foot, text='退出', state='disabled', command=lambda: dismiss(on_exit))
    leave.pack(side='right')
    win.protocol('WM_DELETE_WINDOW', lambda: dismiss(on_exit))
    win.bind('<Escape>', lambda e: dismiss(on_exit))
    win.bind('<Return>', lambda e: dismiss(on_continue))

    def tick():
        nonlocal timer
        remaining = max(0, math.ceil(10 - (time.monotonic() - started)))
        if remaining:
            proceed.configure(text=f'请阅读（剩余 {remaining} 秒）')
            timer = win.after(50, tick)
        else:
            proceed.configure(text='已了解，继续使用', state='normal')
            leave.configure(state='normal')
            timer = None

    win.update_idletasks()
    width = min(win.winfo_reqwidth(), root.winfo_screenwidth() - 40)
    height = min(win.winfo_reqheight(), root.winfo_screenheight() - 90)
    x = max(0, root.winfo_rootx() + (root.winfo_width() - width) // 2)
    y = max(0, root.winfo_rooty() + (root.winfo_height() - height) // 2)
    win.geometry(f'{width}x{height}+{x}+{y}')
    win.deiconify()
    win.wait_visibility()
    started = time.monotonic()
    win.grab_set()
    win.focus_set()
    tick()
    return win


AUTHORIZATION_LEAD = '授权邮箱可以通过邮件向本机智能体提交任务，并接收任务答复及获准回传的附件。'
AUTHORIZATION_POINTS = (
    '新增或保留的邮箱属于可信使用者，并已核对地址，避免误授权。',
    '使用者具备相关资料的访问、处理和外发权限。',
    '邮箱白名单与邮件主题标记不能单独证明发件人身份，仍需依赖可信邮件系统的身份认证。',
    '不得利用本通道传输涉密资料、未经授权的商业资料或身份凭据。',
)
AUTHORIZATION_FOOT = '授权邮箱不等于授予无限制的本机访问权限，也不代表所有资料均可外发。'
AUTHORIZATION_NOTICE = (AUTHORIZATION_LEAD + '\n\n请确认：\n'
                        + '\n'.join('• ' + item for item in AUTHORIZATION_POINTS)
                        + '\n\n' + AUTHORIZATION_FOOT)


def confirm_authorization_change(root, added, removed, private):
    import tkinter as tk
    from tkinter import ttk
    from tkinter.scrolledtext import ScrolledText
    win = tk.Toplevel(root)
    win.withdraw()
    win.transient(root)
    win.title('确认授权邮箱变更')
    frame = ttk.Frame(win, padding=20)
    frame.pack(fill='both', expand=True)
    ttk.Label(frame, text='确认授权邮箱变更', font=('', 15, 'bold')).pack(anchor='w')
    text = ScrolledText(frame, width=72, height=20, wrap='char', padx=16, pady=14,
                        relief='flat', borderwidth=0)
    text.pack(fill='both', expand=True, pady=12)
    write_notice(text, [('body', AUTHORIZATION_LEAD), ('body', '请确认：'),
                        *[('bullet', point) for point in AUTHORIZATION_POINTS],
                        ('foot', AUTHORIZATION_FOOT)])
    for title, addresses in (('新增', added), ('移除', removed)):
        values = (f'已隐藏（{len(addresses)} 个邮箱）' if private and addresses else '\n'.join(addresses)) or '无'
        text.insert('end', '\n\n' + title + '：\n' + values)
    text.configure(state='disabled')
    accepted = False
    previous = root.grab_current()
    def dismiss(value=False):
        nonlocal accepted
        accepted = value
        win.grab_release()
        win.destroy()
        if previous and previous.winfo_exists():
            previous.grab_set()
    foot = ttk.Frame(frame)
    foot.pack(fill='x')
    ttk.Button(foot, text='返回修改', command=dismiss).pack(side='right')
    ttk.Button(foot, text='确认变更并保存', command=lambda: dismiss(True)).pack(side='right', padx=8)
    win.protocol('WM_DELETE_WINDOW', dismiss)
    win.bind('<Escape>', lambda e: dismiss())
    win.update_idletasks()
    width, height = min(win.winfo_reqwidth(), root.winfo_screenwidth()-40), min(win.winfo_reqheight(), root.winfo_screenheight()-90)
    x = max(0, root.winfo_rootx() + (root.winfo_width()-width)//2)
    y = max(0, root.winfo_rooty() + (root.winfo_height()-height)//2)
    win.geometry(f'{width}x{height}+{x}+{y}')
    win.deiconify()
    win.wait_visibility()
    win.grab_set()
    win.focus_set()
    root.wait_window(win)
    return accepted


def confirm_autostart_copy(root, *, older, newer=False, other_version, other_dir, own_version, own_dir):
    """说明开机自启动与当前副本的差异；返回 True 表示改到当前版本。"""
    import tkinter as tk
    from tkinter import ttk
    win = tk.Toplevel(root)
    win.withdraw()
    win.transient(root)
    win.title('开机自启动')
    frame = ttk.Frame(win, padding=20)
    frame.pack(fill='both', expand=True)
    if older:
        heading = '开机自启动指向旧版本'
    elif newer:
        heading = '这次打开的是旧版本'
    else:
        heading = '这次打开的不是开机自启动的版本'
    ttk.Label(frame, text=heading, font=('', 15, 'bold')).pack(anchor='w')
    other = f'版本 {other_version}' if other_version else '另一份飞笺'
    if newer:
        tail = (f'这次打开的是旧版本 {own_version}，建议关闭窗口和当前程序，'
                f'然后到上面的 {other_version} 目录里双击 CodePost.pyw 重新打开。')
    elif older:
        tail = f'要把开机自启动改为打开当前这一份（{own_version}）吗？'
    else:
        tail = '要让开机自启动改为打开这一份吗？'
    lines = [
        f'开机自启动打开的是：{other}',
        other_dir,
        '',
        f'这次打开的是：版本 {own_version}',
        own_dir,
        '',
        tail,
    ]
    ttk.Label(frame, text='\n'.join(lines), wraplength=520, justify='left').pack(anchor='w', pady=(12, 16))
    result = False
    previous = root.grab_current()
    def dismiss(value=False):
        nonlocal result
        result = value
        win.grab_release()
        win.destroy()
        if previous and previous.winfo_exists():
            previous.grab_set()
    foot = ttk.Frame(frame)
    foot.pack(fill='x')
    if older:
        ttk.Button(foot, text='改到当前版本', command=lambda: dismiss(True)).pack(side='right')
        ttk.Button(foot, text='保持原样', command=dismiss).pack(side='right', padx=(0, 8))
    elif newer:
        ttk.Button(foot, text='知道了', command=dismiss).pack(side='right')
    else:
        ttk.Button(foot, text='知道了', command=dismiss).pack(side='right')
        ttk.Button(foot, text='改到当前版本', command=lambda: dismiss(True)).pack(side='right', padx=(0, 8))
    win.protocol('WM_DELETE_WINDOW', dismiss)
    win.bind('<Escape>', lambda e: dismiss())
    win.update_idletasks()
    sw, sh = root.winfo_screenwidth(), root.winfo_screenheight()
    width, height = win.winfo_reqwidth(), win.winfo_reqheight()
    x = max(0, root.winfo_rootx() + (root.winfo_width() - width)//2)
    y = max(0, root.winfo_rooty() + (root.winfo_height() - height)//2)
    win.geometry(f'{width}x{height}+{min(x, max(0, sw-width-12))}+{min(y, max(0, sh-height-65))}')
    win.deiconify()
    win.wait_visibility()
    win.grab_set()
    win.focus_set()
    root.wait_window(win)
    return result


def gui():
    global home
    import tkinter as tk
    from queue import Queue
    from threading import Thread, Event
    from tkinter import messagebox, ttk

    from tkinter import font
    from tray import Tray, enable_dpi_awareness, bind_window_icon
    enable_dpi_awareness()
    icon = Path(__file__).resolve().with_name('CodePost.ico')
    if os.name == 'nt':
        ct.windll.shell32.SetCurrentProcessExplicitAppUserModelID('CodePost.Desktop')
    root = tk.Tk()
    root.withdraw()
    def callback_failure(kind, error, trace):
        import traceback
        frames = traceback.extract_tb(trace)
        location = f'{frames[-1].name}:{frames[-1].lineno}' if frames else '未知'
        record('面板', '操作异常 · ' + location + ' · ' + p.reason(error), 'ERROR')
    root.report_callback_exception = callback_failure

    def observe_edit(widget, label):
        # Field edits and selections stay in the UI; they are not audit events.
        return
    tray = Tray(icon)
    if tray.secondary:
        root.destroy()
        return
    desktop_lock = None
    try:
        profile_folder().mkdir(parents=True, exist_ok=True)
        desktop_lock = lock_open(profile_folder(), 'desktop.lock')
        if desktop_lock is None:
            title, body = instance_notice(lock_info(profile_folder() / 'desktop.lock'))
            root.deiconify()
            messagebox.showinfo(title, body, parent=root)
            tray.close()
            root.destroy()
            return
        lock_note(desktop_lock)
        if home is _initial_home:
            try:
                home = startup_home()
            except Exception:
                selected = startup_dialog(root)
                if selected is None:
                    lock_close(desktop_lock)
                    tray.close()
                    root.destroy()
                    return
                home = selected
    except Exception as exc:
        # A startup error must be visible even when the main window has not
        # been shown yet (for example, another instance still holds the lock).
        root.deiconify()
        messagebox.showerror('数据目录不可用', f'未启动，未切换到其他数据库。请核对原目录、磁盘空间和访问权限。\n{exc}', parent=root)
        if desktop_lock:
            lock_close(desktop_lock)
        tray.close()
        root.destroy()
        return
    face = 'Microsoft YaHei' if os.name=='nt' else 'PingFang SC'
    normal = (face,10 if os.name=='nt' else 11)
    small = (face,9 if os.name=='nt' else 10)
    BG='#f7f9fc'; CARD='#ffffff'; BORDER='#e2e8f0'; FIELD='#d8e2ec'
    INK='#0f172a'; BODY='#334155'; MUTED='#64748b'; ACCENT='#0e7490'; ACCENT_DARK='#0b5f75'
    ACCENT_SOFT='#e6f4f7'
    for name in font.names(root):
        if name.startswith('Tk'):
            font.Font(root=root,name=name,exists=True).configure(family=face)
    root.option_add('*Font', normal)
    root.option_add('*TCombobox*Listbox.font',normal)
    style = ttk.Style(root)
    style.theme_use('clam')
    # Clam's native selected indicator is an X. Draw a DPI-aware tick, not a font glyph.
    def checkbox_image(checked):
        n = max(16, round(root.winfo_fpixels('12p')))
        image = tk.PhotoImage(master=root, width=n+6, height=n)
        image.put(ACCENT if checked else '#b6c2cf', to=(0,0,n,n))
        if not checked:
            image.put('#ffffff', to=(1,1,n-1,n-1))
        else:
            r = max(1, n//15)
            for x in range(round(n*.2),round(n*.84)):
                y = round(n*.7 - abs(x-n*.41))
                image.put('#ffffff', to=(x-r,y-r,x+r+1,y+r+1))
        return image
    root.tick_icons = (checkbox_image(False), checkbox_image(True))
    style.element_create('Tick.indicator', 'image', root.tick_icons[0], ('selected',root.tick_icons[1]))
    layout = style.layout('TCheckbutton')
    layout[0][1]['children'][0] = ('Tick.indicator', {'side':'left', 'sticky':'w'})
    style.layout('TCheckbutton', layout)
    style.configure('.',background=BG,foreground=BODY,font=normal)
    style.configure('TFrame',background=BG)
    style.configure('TLabelframe',background=BG,bordercolor=BORDER,lightcolor=BG,darkcolor=BG,relief='solid',borderwidth=1)
    style.configure('TLabelframe.Label',background=BG,foreground=BODY,font=(face,normal[1],'bold'))
    style.configure('TButton',background=CARD,bordercolor=FIELD,lightcolor=CARD,darkcolor=FIELD,foreground=BODY,padding=(9,4),relief='solid',borderwidth=1)
    style.map('TButton',background=[('active','#f1f5f9'),('pressed','#e8eef4')],foreground=[('active',ACCENT)])
    style.configure('Start.TButton',background=ACCENT,foreground='white',bordercolor=ACCENT,lightcolor=ACCENT,darkcolor=ACCENT,padding=(14,5),font=(face,normal[1],'bold'))
    style.map('Start.TButton',background=[('active',ACCENT_DARK),('pressed',ACCENT_DARK),('disabled','#dbe5ea')],foreground=[('disabled','#f8fafc')],bordercolor=[('disabled','#dbe5ea')])
    style.configure('TEntry',fieldbackground=CARD,bordercolor=FIELD,lightcolor=CARD,darkcolor=CARD,padding=(6,4),foreground=INK)
    style.map('TEntry',bordercolor=[('focus',ACCENT)],lightcolor=[('focus',ACCENT)])
    style.configure('TCombobox',fieldbackground=CARD,background=CARD,bordercolor=FIELD,lightcolor=CARD,darkcolor=CARD,arrowcolor=MUTED,padding=(6,4),foreground=INK)
    style.map('TCombobox',fieldbackground=[('readonly',CARD)],selectbackground=[('readonly',CARD)],selectforeground=[('readonly',INK)],background=[('active','#f1f5f9')],bordercolor=[('focus',ACCENT)],arrowcolor=[('active',INK)])
    for kind in ('TLabel','TEntry','TButton','TCombobox'):
        style.configure(kind,font=normal)
    style.configure('TLabelframe.Label',font=(face,normal[1],'bold'))
    style.configure('Header.TButton', padding=(8,3), width=0, font=(face,9 if os.name=='nt' else 11), foreground='#475569', background='#eef3f8', bordercolor='#eef3f8', lightcolor='#eef3f8', darkcolor='#eef3f8', relief='flat')
    style.map('Header.TButton', background=[('active','#e0edf5'),('pressed','#d6e6f0')], foreground=[('active',ACCENT)], bordercolor=[('active','#e0edf5')])
    style.configure('Vertical.TScrollbar', arrowsize=0, background='#cbd5e1', troughcolor=CARD, bordercolor=CARD, lightcolor='#cbd5e1', darkcolor='#cbd5e1', gripcount=0, relief='flat')
    style.layout('Vertical.TScrollbar', [('Vertical.Scrollbar.trough', {'sticky':'ns','children':[('Vertical.Scrollbar.thumb', {'expand':'1','sticky':'nswe'})]})])

    class SlimScrollbar(tk.Canvas):
        """Thin rounded scrollbar without the dated clam arrow buttons."""
        def __init__(self, master, command, *, bg=CARD, width=10):
            super().__init__(master, width=width, height=1, highlightthickness=0, bd=0, bg=bg, takefocus=0)
            self._command=command; self._width=width
            self._first=0.0; self._last=1.0; self._drag=None; self._active=False
            self.bind('<Configure>', lambda e: self._draw())
            self.bind('<Button-1>', self._press)
            self.bind('<B1-Motion>', self._motion)
            self.bind('<ButtonRelease-1>', lambda e: setattr(self, '_drag', None))
            self.bind('<Enter>', lambda e: self._hover(True))
            self.bind('<Leave>', lambda e: self._hover(False))
        def _hover(self, active):
            self._active=active; self._draw()
        def set(self, first, last):
            try:
                self._first=float(first); self._last=float(last)
            except (TypeError, ValueError):
                return
            self._draw()
        def _geometry(self):
            h=max(1, self.winfo_height())
            first=max(0.0, min(1.0, self._first))
            last=max(first, min(1.0, self._last))
            y1=first*h; y2=last*h
            if last-first < 0.999 and y2-y1 < 30:
                y2=min(h, y1+30); y1=max(0, y2-30)
            return h, y1, y2
        def _draw(self):
            self.delete('all')
            h, y1, y2 = self._geometry()
            if self._last-self._first >= 0.999 or h < 12:
                return
            pad=3
            color='#94a3b8' if self._active else '#cbd5e1'
            self.create_line(self._width//2, y1+pad, self._width//2, max(y1+pad+2, y2-pad),
                             width=max(4, self._width-4), capstyle='round', fill=color, tags='thumb')
        def _press(self, event):
            if self._last-self._first >= 0.999:
                return
            h, y1, y2 = self._geometry()
            span=max(1e-6, self._last-self._first)
            if not (y1 <= event.y <= y2):
                target=event.y/max(1,h)-span/2
                self._command('moveto', max(0.0, min(1.0-span, target)))
                h, y1, y2 = self._geometry()
            self._drag=(event.y, self._first)
        def _motion(self, event):
            if not self._drag:
                return
            y0, first = self._drag
            h, _, _ = self._geometry()
            span=max(1e-6, self._last-self._first)
            target=first+(event.y-y0)/max(1,h)
            self._command('moveto', max(0.0, min(1.0-span, target)))

    def attach_smooth_wheel(widget, speed=3, delay=14, limit=24):
        def wheel(event):
            if getattr(event, 'num', None) == 4:
                direction=-1
            elif getattr(event, 'num', None) == 5:
                direction=1
            elif getattr(event, 'delta', 0):
                direction=-1 if event.delta > 0 else 1
            else:
                return 'break'
            q=getattr(widget, '_smooth_queue', 0) + direction*speed
            widget._smooth_queue=max(-limit, min(limit, q))
            if not getattr(widget, '_smooth_running', False):
                widget._smooth_running=True
                widget.after(delay, tick)
            return 'break'
        def tick():
            if not widget.winfo_exists():
                return
            q=int(getattr(widget, '_smooth_queue', 0))
            if q:
                step=1 if q > 0 else -1
                widget.yview_scroll(step, 'units')
                widget._smooth_queue=q-step
                widget.after(delay, tick)
            else:
                widget._smooth_running=False
        for sequence in ('<MouseWheel>', '<Button-4>', '<Button-5>'):
            widget.bind(sequence, wheel)
    logo = tk.PhotoImage(file=str(icon.with_suffix('.png')))
    if os.name=='nt':
        root.iconbitmap(default=str(icon))
        root.iconbitmap(str(icon))
    else:
        root.iconphoto(True,logo)
    root.title("CodePost 飞笺")
    closing_app = False
    notice_accepted = False
    notice_window = None
    starting_auto = False
    auto_launch = sys.argv[1:] == ['--autostart']
    child = None
    root.resizable(True, True)
    base = ttk.Frame(root, padding=12)
    base.pack(fill="both", expand=True)
    cfg = home / "settings.json"
    stop = home / "stop"
    status = home / "status.txt"
    defaults = dict(
        concurrency='3', timeout_minutes='60', progress_notice='关闭',
        poll_seconds=30,
        mail_limit_mb=20,
        imap_port=993,
        smtp_port=465,
        workspace=str(Path.home() / "CodePostWorkspace"),
        imap_mode="TLS",
        smtp_mode="TLS",
        key="",
        guard_words="",
        guard_prompt=guard.DEFAULT_PROMPT,
        rate_limit_pm=p.RATE_PM,
        encrypt_reply="否",
        cross_mail="否",
    )
    startup_msg = "先保存设置，再启动。启动会自动检查连接；其他测试请打开诊断中心。"
    if cfg.exists():
        try:
            defaults.update(load(cfg))
        except Exception:
            messagebox.showwarning(
                "配置不可用", "原配置无法读取，通道关闭。请核对 settings.json。"
            )
    else:
        shared = profile_path()
        if shared.exists():
            try:
                if 'account' in json.loads(shared.read_text(encoding='utf8')):
                    defaults.update(load(shared))
                    startup_msg = f"已载入上次保存的配置（不含密码），请核对后保存。来源：{shared}"
            except Exception:
                messagebox.showwarning(
                    "上次配置不可用", "用户配置目录中的 settings.json 无法读取，请检查或从历史版本加载。"
                )
    v = {}
    for key in ("guard_words", "guard_prompt", "rate_limit_pm", "encrypt_reply", "cross_mail"):
        v[key] = tk.StringVar(value=str(defaults.get(key, "")))
    msg = tk.StringVar(value=startup_msg)
    state = tk.StringVar()


    help_win = None
    style.configure('Hint.TButton',font=(face,10,'bold'),padding=(2,0),width=2,
                    foreground='#07677c',background='#e3f2f5',bordercolor='#bddbe2')
    def show_help(key):
        nonlocal help_win
        record('帮助','打开 · '+HELP[key][0])
        if help_win is not None and help_win.winfo_exists():
            help_win.destroy()
        win = help_win = tk.Toplevel(root)
        win.bind('<Destroy>', lambda e: record('帮助','关闭 · '+HELP[key][0]) if e.widget is win else None)
        win.withdraw()
        win.transient(root)
        win.title('CodePost 飞笺 · 配置说明')
        win.resizable(False, False)
        frame=ttk.Frame(win,padding=22)
        frame.pack(fill='both',expand=True)
        ttk.Label(frame,text=HELP[key][0],font=(face,14,'bold'),foreground='#086e82').pack(anchor='w')
        text=help_text(key,v['key'].get())
        ttk.Label(frame,text=text,wraplength=min(440,root.winfo_screenwidth()-90),justify='left',font=normal).pack(anchor='w',pady=16)
        close=ttk.Button(frame,text='知道了',style='Start.TButton',command=win.destroy)
        close.pack(anchor='e')
        win.bind('<Escape>',lambda e:win.destroy())
        win.bind('<Return>',lambda e:win.destroy())
        win.update_idletasks()
        x=root.winfo_rootx()+(root.winfo_width()-win.winfo_reqwidth())//2
        y=root.winfo_rooty()+(root.winfo_height()-win.winfo_reqheight())//2
        win.geometry(f'+{max(0,x)}+{max(0,y)}')
        win.deiconify()
        close.focus_set()

    def caption(box,row,col,key,label):
        group=ttk.Frame(box)
        group.grid(row=row,column=col,sticky='ew',padx=5,pady=4)
        ttk.Label(group,text=label).pack(side='left')
        if key in HELP:
            button=ttk.Button(group,text='?',style='Hint.TButton',width=2,command=lambda:show_help(key))
            button.help_key=key
            button.pack(side='right',padx=(5,0))

    inputs = []
    def field(box, row, col, key, label):
        caption(box,row,col,key,label)
        var = v[key] = tk.StringVar(value=defaults.get(key, ""))
        choices = ('TLS', 'STARTTLS') if key.endswith('_mode') else None
        if key == 'progress_notice':
            choices = NOTICE_MODES
        if choices:
            e = ttk.Combobox(
                box,
                textvariable=var,
                values=choices,
                state="readonly",
                width=10,
            )
        else:
            e = ttk.Entry(
                box,
                textvariable=var,
                width=8 if key.endswith("_port") else 23,
                show="*" if "password" in key else "",
            )
        observe_edit(e, label.replace('\n',' '))
        inputs.append((e, "readonly" if choices else "normal"))
        e.grid(row=row, column=col + 1, sticky="ew", padx=5)

        return e

    # Unmap the entire live view so refreshes and history selections cannot
    # expose data. Do not touch the configuration, drafts, or background worker.
    shield = ttk.Frame(root, padding=24)
    private = False
    hidden_windows = []
    previous_grab = None

    def toggle_privacy(event=None):
        nonlocal private, previous_grab
        if not notice_accepted:
            show_notice()
            return 'break'
        private = not private
        if private:
            previous_grab = root.grab_current()
            if previous_grab:
                previous_grab.grab_release()
            for child in root.winfo_children():
                if isinstance(child, tk.Toplevel) and child.state() != 'withdrawn':
                    hidden_windows.append(child)
                    child.withdraw()
            base.pack_forget()
            shield.pack(fill='both', expand=True)
            resume.focus_set()
        else:
            shield.pack_forget()
            base.pack(fill='both', expand=True)
            root.focus_set()
            for child in hidden_windows:
                if child.winfo_exists():
                    child.deiconify()
            hidden_windows.clear()
            if previous_grab and previous_grab.winfo_exists():
                previous_grab.grab_set()
                previous_grab.focus_set()
        record('面板', '开启隐私模式' if private else '恢复显示')
        return 'break'

    ttk.Label(shield, text='桌面隐私模式 · 收发状态不变。浏览器控制台请单独遮挡。').pack(pady=32)
    resume = ttk.Button(shield, text='恢复显示', command=toggle_privacy)
    resume.pack()
    root.bind_all('<Control-Shift-P>', toggle_privacy, add='+')
    buttons = {}
    header = ttk.Frame(base)
    header.pack(fill='x')
    ttk.Label(header,image=logo).pack(side='left',padx=(0,8))
    ttk.Label(header,text='CodePost 飞笺',font=(face,15,'bold'),foreground=INK).pack(side='left')
    footnote = ttk.Label(header,text='很惭愧，只做了一点微小的工作',foreground='#526d82',
                         font=(face,10 if os.name=='nt' else 12,'bold'))
    footnote.pack(side='left',padx=(12,0))
    def changelog():
        from tkinter.scrolledtext import ScrolledText
        try:
            releases = changelog_releases()
        except OSError:
            record('面板','更新日志读取失败','WARN')
            messagebox.showwarning('更新日志','无法读取 CHANGELOG.md，请检查安装目录。',parent=root)
            return
        past = releases[1:]
        if not past:
            messagebox.showinfo('往期版本更新日志','当前没有更早的版本记录。',parent=root)
            return
        win = tk.Toplevel(root)
        win.withdraw()
        win.transient(root)
        win.title('飞笺 · 往期版本更新日志')
        win.configure(background=BG)
        outer = ttk.Frame(win,padding=(20,18,20,16))
        outer.pack(fill='both',expand=True)
        heading = ttk.Frame(outer)
        heading.pack(fill='x',pady=(0,12))
        ttk.Label(heading,text='往期版本更新日志',font=(face,15,'bold'),foreground=INK).pack(side='left')
        ttk.Label(heading,text='选择版本查看更新内容',foreground=MUTED,font=small).pack(side='left',padx=(12,0))
        body = ttk.Frame(outer)
        body.pack(fill='both',expand=True)
        left = tk.Frame(body,bg=CARD,highlightbackground=BORDER,highlightthickness=1)
        left.pack(side='left',fill='y',padx=(0,12))
        list_row = tk.Frame(left,bg=CARD)
        list_row.pack(fill='both',expand=True,padx=8,pady=8)
        versions = tk.Listbox(list_row,width=19,height=20,font=normal,exportselection=False,
                              relief='flat',bd=0,highlightthickness=0,
                              selectbackground='#dceef3',selectforeground=ACCENT,
                              selectborderwidth=0,background='#f8fafc',foreground='#475569',
                              activestyle='none')
        versions.pack(side='left',fill='both',expand=True)
        list_bar = SlimScrollbar(list_row, command=versions.yview, bg='#f8fafc', width=10)
        versions.configure(yscrollcommand=list_bar.set)
        list_bar.pack(side='right',fill='y',padx=(2,0))
        attach_smooth_wheel(versions)
        for release in past:
            versions.insert('end', release['version'] + ('  ' + release['date'] if release['date'] else ''))
        view_card = tk.Frame(body,bg=CARD,highlightbackground=BORDER,highlightthickness=1)
        view_card.pack(side='left',fill='both',expand=True)
        view = tk.Text(view_card,wrap='char',width=68,height=21,padx=18,pady=14,
                       spacing3=0,font=normal,background=CARD,foreground=INK,
                       relief='flat',highlightthickness=0,bd=0)
        view.pack(side='left',fill='both',expand=True)
        view_bar = SlimScrollbar(view_card, command=view.yview, bg=CARD, width=10)
        view.configure(yscrollcommand=view_bar.set)
        view_bar.pack(side='right',fill='y',padx=(0,4),pady=4)
        attach_smooth_wheel(view)
        view.tag_configure('title',font=(face,15,'bold'),foreground=INK,spacing3=10)
        view.tag_configure('heading',font=(face,15,'bold'),foreground=INK,spacing3=10)
        view.tag_configure('subheading',font=(face,12,'bold'),foreground=ACCENT,spacing1=10,spacing3=6)
        view.tag_configure('body',spacing3=4,lmargin1=2,lmargin2=2)
        view.tag_configure('item',spacing3=5,lmargin1=18,lmargin2=34)
        def render_release(release):
            view.configure(state='normal')
            view.delete('1.0','end')
            view.insert('end', release['version'] + (' · ' + release['date'] if release['date'] else ''), 'heading')
            for group in release['groups']:
                view.insert('end','\n','body')
                view.insert('end', markdown_plain(group['title']),'subheading')
                for item in group['items']:
                    view.insert('end','\n','body')
                    view.insert('end','•  ' + markdown_plain(item),'item')
            view.configure(state='disabled')
            view.yview_moveto(0)
        def select_version(event=None):
            chosen = versions.curselection()
            index = chosen[0] if chosen else 0
            render_release(past[index])
        versions.bind('<<ListboxSelect>>',select_version)
        def keep_focus(event=None):
            win.after_idle(win.focus_set)
        versions.bind('<FocusIn>', keep_focus)
        def move_selection(delta):
            chosen = versions.curselection()
            index = (chosen[0] if chosen else 0) + delta
            index = max(0, min(len(past)-1, index))
            versions.selection_clear(0, 'end')
            versions.selection_set(index)
            versions.activate(index)
            versions.see(index)
            select_version()
            return 'break'
        win.bind('<Up>', lambda e: move_selection(-1))
        win.bind('<Down>', lambda e: move_selection(1))
        versions.selection_set(0)
        select_version()
        footer = ttk.Frame(outer)
        footer.pack(fill='x',pady=(12,0))
        ttk.Label(footer,text='左侧选择版本，右侧查看对应更新记录',foreground=MUTED,font=small).pack(side='left')
        ttk.Button(footer,text='关闭',width=7,command=win.destroy).pack(side='right')
        win.bind('<Escape>', lambda e: win.destroy())
        win.update_idletasks()
        width = min(max(win.winfo_reqwidth(), 760), max(420, root.winfo_screenwidth()-80))
        height = min(max(win.winfo_reqheight(), 380), max(320, root.winfo_screenheight()-120))
        x = root.winfo_rootx() + (root.winfo_width() - width) // 2
        y = root.winfo_rooty() + (root.winfo_height() - height) // 2
        win.geometry(f'{width}x{height}+{max(0,x)}+{max(0,y)}')
        win.deiconify()
        win.focus_set()
    header_tools = ttk.Frame(header)
    header_tools.pack(side='right')
    for key,label,cmd in [('控制台','控制台','管理平台'),('安全中心','安全中心','安全中心'),('诊断中心','诊断中心','诊断中心')]:
        button = buttons[key] = ttk.Button(header_tools,text=label,command=lambda k=cmd:action(k),style='Header.TButton')
        button.pack(side='left',padx=(0,2))
    buttons['隐私模式'] = ttk.Button(header_tools,text='隐私模式',command=toggle_privacy,style='Header.TButton')
    buttons['隐私模式'].pack(side='left',padx=(6,0))
    band = tk.Frame(base, bg=CARD, padx=14,pady=9, highlightbackground=BORDER, highlightthickness=1)
    band.pack(fill='x',pady=(8,8))
    light = tk.Label(band,text='未启动',font=(face,small[1],'bold'),width=7,background='#eef2f6',fg='#475569',pady=3,padx=4)
    light.pack(side='left')
    detail = tk.Label(band,textvariable=state,anchor='w',justify='left',background=CARD,fg=BODY,wraplength=620)
    detail.pack(side='left',fill='x',expand=True,padx=12)
    controls = tk.Frame(band,bg=CARD)
    controls.pack(side='right',before=detail)
    style.configure('Side.TFrame',background='#fafcfe')
    style.configure('Nav.TButton',anchor='w',padding=(10,6),background='#fafcfe',foreground='#64748b',bordercolor='#fafcfe',lightcolor='#fafcfe',darkcolor='#fafcfe',relief='flat',font=(face,normal[1]))
    style.map('Nav.TButton',background=[('active','#edf5f9')],foreground=[('active',ACCENT)],bordercolor=[('active','#edf5f9')])
    style.configure('NavActive.TButton',anchor='w',padding=(10,6),background=ACCENT_SOFT,foreground=ACCENT,bordercolor=ACCENT_SOFT,lightcolor=ACCENT_SOFT,darkcolor=ACCENT_SOFT,relief='flat',font=(face,normal[1],'bold'))
    style.map('NavActive.TButton',background=[('active',ACCENT_SOFT)],foreground=[('active',ACCENT)],bordercolor=[('active',ACCENT_SOFT)])
    style.configure('SideNav.TNotebook',background=BG,bordercolor=BG,lightcolor=BG,darkcolor=BG,borderwidth=0,tabmargins=(0,0,0,0))
    style.layout('SideNav.TNotebook',[('Notebook.client',{'sticky':'nswe'})])
    style.layout('SideNav.TNotebook.Tab',[])
    settings_box = ttk.Frame(base)
    settings_box.pack(fill='both', expand=True)
    sidebar = ttk.Frame(settings_box,style='Side.TFrame',padding=(0,6,10,6))
    sidebar.pack(side='left',fill='y')
    tabs = ttk.Notebook(settings_box,style='SideNav.TNotebook')
    tabs.pack(side='left',fill='both',expand=True)
    nav_buttons = {}
    page_frames = {}
    def show_page(key):
        frame = page_frames.get(key)
        if frame is not None:
            tabs.select(frame)
            sync_nav()
    nav_top = ttk.Frame(sidebar,style='Side.TFrame')
    nav_top.pack(side='top',fill='x')
    for key,label in [('mail','邮箱与授权'),('srv','服务器与 OpenCode'),('general','常规与启动'),('data','数据存储')]:
        button = nav_buttons[key] = ttk.Button(nav_top,text=label,style='Nav.TButton',command=lambda k=key:show_page(k))
        button.pack(fill='x',pady=(0,2))
    nav_bottom = ttk.Frame(sidebar,style='Side.TFrame')
    nav_bottom.pack(side='bottom',fill='x',pady=(10,0))
    ttk.Separator(nav_bottom,orient='horizontal').pack(fill='x',pady=(0,6))
    nav_buttons['about'] = ttk.Button(nav_bottom,text='关于',style='Nav.TButton',command=lambda:show_page('about'))
    nav_buttons['about'].pack(fill='x')
    def sync_nav():
        current = str(tabs.select())
        for key,button in nav_buttons.items():
            button.configure(style='NavActive.TButton' if str(page_frames[key]) == current else 'Nav.TButton')
    def tab_change_nav(event=None):
        sync_nav()
    root.bind_all('<<NotebookTabChanged>>',tab_change_nav,add='+')
    bar = ttk.Frame(base)
    bar.pack(fill='x', pady=(6, 4))
    main = ttk.Frame(tabs,padding=(16,10))
    tabs.add(main,text='邮箱与授权')
    page_frames['mail'] = main
    main.columnconfigure(1,weight=1);main.columnconfigure(3,weight=1)
    field(main, 0, 0, "account", "邮箱账号")
    password = field(main, 0, 2, "password", "邮箱密码")
    # The visual marker is never part of the password variable.
    mask = ttk.Label(password, text='******',font=(face,11),background='white',foreground='#365169')
    saved_for = ''
    def display_mask(*_):
        if saved_for and saved_for == v['account'].get().strip() and not v['password'].get() and root.focus_get() != password:
            mask.place(x=4,rely=.5,anchor='w')
        else:
            mask.place_forget()
    def saved():
        nonlocal saved_for
        saved_for = v['account'].get().strip()
        v['password'].set('')
        root.focus_set()
        display_mask()
    def account_edit(*_):
        v['password'].set('')
    v['account'].trace_add('write',account_edit)
    v['password'].trace_add('write',display_mask)
    mask.bind('<Button-1>',lambda e:password.focus_set())
    password.bind('<FocusIn>',lambda e:mask.place_forget())
    password.bind('<FocusOut>',lambda e:root.after_idle(display_mask))
    if defaults.get('account'):
        try:
            if credential(defaults['account']):
                saved_for = defaults['account']
                display_mask()
        except (AttributeError,ValueError,OSError):
            pass
    field(main, 1, 0, "login", "登录名（选填）")
    field(main, 1, 2, "key", "主题标记 Key（必填）")
    caption(main,2,0,"allow","允许通信的邮箱\n每行一个")
    users = tk.Text(main,width=55,height=3,font=normal,relief="flat",padx=6,pady=4,highlightthickness=1,highlightbackground=FIELD,background=CARD,foreground=INK)
    users.grid(row=2, column=1, columnspan=3, sticky="ew", padx=5, pady=4)
    users.insert("1.0", "\n".join(defaults.get("allow", [])))
    observe_edit(users,'允许通信的邮箱')
    inputs.append((users,'normal'))
    ttk.Label(main, foreground=MUTED, font=small,
              text=r'从历史版本加载：选旧版安装目录（含 CodePost.pyw 和 data\settings.json），或含 settings.json 的用户配置目录。'
              ).grid(row=3, column=0, columnspan=4, sticky='w', padx=5)

    def fill(c):
        nonlocal saved_for
        values = dict(defaults)
        values.update(c)
        values["cross_mail"] = c.get("cross_mail", "否")
        values["encrypt_reply"] = c.get("encrypt_reply", "否")
        for key, var in v.items():
            if key != "password":
                var.set(str(values.get(key, "")))
        users.delete("1.0", "end")
        users.insert("1.0", "\n".join(values.get("allow", [])))
        saved_for = ""
        v["password"].set("")
        if values.get("account"):
            try:
                if credential(values["account"]):
                    saved_for = values["account"]
            except (AttributeError, ValueError, OSError):
                pass
        display_mask()
        refresh_autostart_state()

    srv = ttk.Frame(tabs,padding=(16,8))
    tabs.add(srv,text='服务器与 OpenCode')
    page_frames['srv'] = srv
    srv.columnconfigure(1, weight=1)

    def server_hint(row, text):
        ttk.Label(srv, text=text, foreground=MUTED, font=small, anchor='w').grid(
            row=row, column=3, columnspan=3, sticky='ew', padx=(10, 5), pady=0)

    for i, k in enumerate(("imap", "smtp")):
        field(srv, i, 0, k, k.upper() + " 服务器")
        field(srv, i, 2, k + "_port", "端口")
        field(srv, i, 4, k + "_mode", "加密")
    field(srv, 2, 0, "workspace", "OpenCode 工程目录")
    from tkinter import filedialog
    def browse():
        folder = filedialog.askdirectory(title="选择 OpenCode 执行邮件任务的工程目录")
        record('面板', '已选择工程目录' if folder else '取消选择工程目录')
        if folder:
            v["workspace"].set(folder)
    ttk.Button(srv, text="选择目录", command=browse).grid(row=2, column=2, sticky='ew', padx=5)
    server_hint(2, '执行邮件任务时使用的工作目录。')

    field(srv, 3, 0, "opencode_path", "OpenCode 程序路径")
    def choose_cli():
        filename = filedialog.askopenfilename(title="选择可信的 OpenCode 命令行程序", filetypes=[("OpenCode CLI", "*.exe *.cmd *.bat")])
        record('面板','已选择程序' if filename else '取消选择程序')
        if filename:
            v["opencode_path"].set(filename)
    ttk.Button(srv, text="选择程序", command=choose_cli).grid(row=3, column=2, sticky='ew', padx=5)
    server_hint(3, '留空自动查找，或选择命令行程序。')

    field(srv, 4, 0, 'poll_seconds', '收信间隔（秒）')
    server_hint(4, '默认 30 秒，范围 10–900 秒。')
    field(srv, 5, 0, 'mail_limit_mb', '附件上限（MB）')
    server_hint(5, '默认 20 MB，范围 1–200 MB。')
    field(srv, 6, 0, 'concurrency', '并发上限')
    server_hint(6, '默认 3 项，范围 1–8 项。')
    field(srv, 7, 0, 'timeout_minutes', '任务超时（分钟）')
    server_hint(7, '默认 60 分钟，范围 1–240 分钟。')
    for btn in srv.winfo_children():
        if isinstance(btn,ttk.Button):
            inputs.append((btn,'normal'))

    general = ttk.Frame(tabs, padding=(20, 8))
    tabs.add(general, text='常规与启动')
    page_frames['general'] = general
    ttk.Label(general, text='常规与启动', font=(face,15,'bold'), foreground=INK).pack(anchor='w')
    ttk.Label(general, text='应用启动与通知偏好', foreground=MUTED, font=small).pack(anchor='w', pady=(2,10))
    auto_box = ttk.LabelFrame(general, text='启动', padding=(12,8))
    auto_box.pack(fill='x', pady=(0,8))
    v['autostart'] = tk.StringVar(value=defaults.get('autostart','否'))
    autostart_state = tk.StringVar()
    def refresh_autostart_state():
        if os.name != 'nt':
            autostart_state.set('仅 Windows 支持开机自启动；当前平台不写入启动项。')
            return
        state_value, _ = autostart_info()
        enabled = v['autostart'].get() == '是'
        if state_value == 'error':
            autostart_state.set('仅当前 Windows 用户 · 无法读取启动项，请核对用户权限。')
        elif enabled and state_value == 'active':
            autostart_state.set('仅当前 Windows 用户，无需管理员权限 · 已启用，登录后自动启动并最小化到托盘')
        elif enabled:
            autostart_state.set('仅当前 Windows 用户，无需管理员权限 · 启动项路径已失效或缺失，保存设置即可修复')
        elif state_value in ('active','stale'):
            autostart_state.set('仅当前 Windows 用户，无需管理员权限 · 当前用户仍有启动项，取消勾选并保存可移除')
        else:
            autostart_state.set('仅当前 Windows 用户，无需管理员权限 · 默认关闭，勾选并保存后生效')
    auto_check = ttk.Checkbutton(auto_box, text='登录 Windows 后自动启动飞笺', variable=v['autostart'],
                                 onvalue='是', offvalue='否',
                                 command=refresh_autostart_state)
    auto_check.pack(anchor='w')
    ttk.Label(auto_box, text='默认不勾选。勾选并保存后生效；登录后最小化到托盘，并开始后台收发。', foreground=MUTED, font=small).pack(anchor='w', padx=24, pady=(4,0))
    ttk.Label(auto_box, textvariable=autostart_state, foreground='#526d82', wraplength=620, justify='left').pack(anchor='w', padx=24, pady=(3,0))
    if os.name != 'nt':
        auto_check.state(['disabled'])
    else:
        inputs.append((auto_check, 'normal'))
    refresh_autostart_state()

    def remember_autostart_keep(value):
        defaults['autostart_keep'] = value
        if not cfg.exists():
            return
        c = dict(defaults, autostart_keep=value)
        try:
            save(cfg, c)
            save_profile(c)
        except (OSError, ValueError):
            record('面板', '未记录开机自启动选择', 'WARN')

    def autostart_review():
        """手动打开时核对登录启动项：失效就直接修正，指向副本则询问。"""
        if not autostart_platform() or auto_launch or closing_app:
            return
        if defaults.get('autostart') != '是':
            return
        own = Path(__file__).resolve().with_name('CodePost.pyw')
        action, info = autostart_action(autostart_info()[0], autostart_value(),
                                        defaults.get('autostart_keep', ''), own)
        if action == 'skip':
            return
        if action == 'fix':
            old_entry = autostart_value() or '未设置'
            try:
                set_autostart(True)
            except (OSError, ImportError, ValueError):
                record('面板', '开机自启动未能自动更新 · 请核对当前用户权限', 'WARN')
                return
            refresh_autostart_state()
            record('面板', audit.Detail(
                f'开机自启动已修正为当前版本 · 入口「{old_entry}」→「{own.parent}」'))
            msg.set('已把开机自启动修正为当前版本。')
            return
        if confirm_autostart_copy(root, older=info['older'], newer=info['newer'], other_version=info['other'],
                                  other_dir=info['dir'], own_version=VERSION, own_dir=str(own.parent)):
            try:
                set_autostart(True)
            except (OSError, ImportError, ValueError):
                record('面板', '开机自启动未能更新 · 请核对当前用户权限', 'WARN')
                return
            remember_autostart_keep('')
            refresh_autostart_state()
            previous_dir = info['dir']
            record('面板', audit.Detail(
                f'开机自启动已改为当前版本 · 入口「{previous_dir}」→「{own.parent}」'))
            msg.set('开机自启动已改为当前版本。')
        else:
            if info['newer']:
                record('面板', '开机自启动指向更新版本 · 已提示从新版本打开')
                return
            if defaults.get('autostart_keep') != info['pair']:
                remember_autostart_keep(info['pair'])
            record('面板', '保留原来的开机自启动')

    notice_box = ttk.LabelFrame(general, text='提醒', padding=(12,8))
    notice_box.pack(fill='x')
    field(notice_box, 0, 0, 'progress_notice', '进度提醒')
    ttk.Label(notice_box, text='默认关闭。执行满所选时长，仅发编号、阶段、耗时和上限。', foreground=MUTED, font=small).grid(row=0,column=2,sticky='w',padx=(10,0))

    data_page = ttk.Frame(tabs, padding=(20, 10))
    tabs.add(data_page, text='数据存储')
    page_frames['data'] = data_page
    location = tk.StringVar(value=str(home))
    storage_state = tk.StringVar()
    ttk.Label(data_page, textvariable=storage_state, foreground=ACCENT).pack(anchor='w')
    ttk.Entry(data_page, textvariable=location, state='readonly').pack(fill='x', pady=6)
    ttk.Label(data_page, justify='left', text=(
        '如果要更换数据存放位置，直接点「迁移数据」，再选择文件夹即可。\n'
        '程序会自动停止后台、复制并校验，完成后自动切换。\n'
        '选择文件夹的要求：\n'
        '· 空文件夹\n'
        '· 本机磁盘上的文件夹，不能用网络共享\n'
        '· 不能在程序目录内，也不能是当前数据目录或与其互相包含\n'
        '· 原目录会完整保留，确认新位置正常后可自行删除\n'
        '完成后重新打开控制台查看。'
    )).pack(anchor='w')

    storage_action = ''

    def choose_storage(trim=False):
        nonlocal storage_action
        sync()
        if private or migrate.instate(['disabled']):
            return
        action = '清理主库' if trim else '迁移数据'
        storage.event(home, action, '请求操作')
        folder = None
        if trim:
            prompt = ('清除所有已成功投递的普通问答正文及对应来信正文，不分日期。\n'
                      '保留编号、会话关联、收信进度、附件、异常和未完成任务。数据位置不变。')
        else:
            folder = filedialog.askdirectory(title='迁移数据 · 选择本机空目录', mustexist=True, parent=root)
            if not folder:
                storage.event(home, action, '取消选择目录')
                return
            prompt = f'从 {home}\n复制到 {folder}\n校验通过后切换，原目录保留，仍占磁盘。'
        if child is not None:
            prompt += '\n程序会自动停止后台，操作结束后恢复运行。'
        if not messagebox.askyesno(action, prompt + f'\n操作期间请勿关闭程序。确认{action}？',
                                   parent=root, default='no'):
            storage.event(home, action, '取消确认')
            return
        # Native dialogs run a nested event loop: check ownership and tasks again.
        sync()
        if private or migrate.instate(['disabled']):
            storage.event(home, action, '操作条件已变化', 'WARN')
            msg.set(storage_state.get())
            return
        storage_action = action
        resume_worker = child is not None
        if resume_worker:
            try:
                stop.touch()
            except OSError as exc:
                storage_action = ''
                storage.event(home, action, '请求停止后台', 'ERROR', error=exc)
                messagebox.showerror(action+'失败', '无法请求停止后台，请检查目录权限。', parent=root)
                return
            storage.event(home, action, '请求停止后台')
            msg.set('正在等待后台退出，请勿关闭程序…')
        sync()

        def wait_for_exit():
            nonlocal storage_action
            if closing_app:
                storage_action = ''
                return
            if child is not None and child.poll() is None:
                root.after(150, wait_for_exit)
                return
            try:
                sync()
                if resume_worker:
                    storage.event(home, action, '后台已停止')
                problem = apply_storage(action, folder)
            finally:
                storage_action = ''
                if resume_worker and not closing_app:
                    try:
                        storage.event(home, action, '请求恢复后台')
                        start_worker()
                        storage.event(home, action, '已启动后台进程')
                    except Exception as exc:
                        storage.event(home, action, '请求恢复后台', 'ERROR', error=exc)
                        msg.set(msg.get()+' · 后台未恢复，请核对后重新启动。')
                sync()
            if problem:
                messagebox.showerror(action+'失败', problem, parent=root)

        if resume_worker:
            root.after(150, wait_for_exit)
        else:
            wait_for_exit()

    def apply_storage(action, folder):
        global home
        nonlocal cfg, stop, status, console_thread, console_requests
        trim = folder is None
        msg.set('正在清理主库，请勿关闭程序…' if trim else '正在复制并校验，请勿关闭程序…')
        root.update_idletasks()
        console_requests.put('stop')
        console_thread.join()
        try:
            if trim:
                previous_size, size = cleanup_data(home)
            else:
                try:
                    old = load(cfg) if cfg.exists() else {}
                except Exception as exc:
                    storage.event(home, action, '读取配置', 'ERROR', error=exc)
                    raise
                source = home
                home = move_data(source, Path(folder))
                cfg, stop, status = home / 'settings.json', home / 'stop', home / 'status.txt'
                location.set(str(home))
                defaults['data_dir'] = str(home)
                update_storage_state('后台已停止，可迁移')
        except Exception as exc:
            raw = str(exc)
            msg.set(action+'失败，仍使用原目录。')
            if isinstance(exc, PermissionError):
                reason = '无法访问文件，请检查目录权限并关闭占用文件的程序。'
            elif getattr(exc, 'errno', None) == 28 or getattr(exc, 'sqlite_errorcode', None) == sqlite3.SQLITE_FULL:
                reason = '磁盘空间不足，请先腾出空间。'
            elif isinstance(exc, ValueError) and not any(x in raw for x in ('settings.json', 'data_dir', '%APPDATA%')):
                reason = raw
            elif isinstance(exc, sqlite3.Error):
                reason = '无法读写主库，请检查文件是否被占用或损坏。'
            else:
                reason = '请检查数据目录、磁盘空间和文件访问权限。'
            return '仍使用原目录。\n' + reason
        else:
            if trim:
                msg.set(f'主库 {previous_size/1048576:.2f} → {size/1048576:.2f} MiB')
            else:
                msg.set('已切换到新位置，原目录保留。请重新打开控制台查看。')
                messagebox.showinfo('迁移完成', migration_notice(source, home), parent=root)
                if old:
                    audit.settings(home, old, dict(old, data_dir=str(home)), False, False)
        finally:
            console_requests = Queue()
            console_thread = Thread(target=console_worker, name='console-server', daemon=False)
            console_thread.start()

    def update_storage_state(condition):
        kind = '默认目录' if home == profile_folder() / 'data' else '自定义目录'
        storage_state.set(f'当前数据目录（{kind}） · {condition}')

    tools = ttk.Frame(data_page)
    tools.pack(anchor='w', pady=8)
    migrate = ttk.Button(tools, text='迁移数据', command=choose_storage)
    trim_button = ttk.Button(tools, text='清理主库', command=lambda: choose_storage(True))
    for button in (migrate, trim_button):
        button.pack(side='left', padx=(0, 8))
    ttk.Label(data_page, justify='left', text=(
        '主库达到上限时点「清理主库」即可，程序会在当前数据目录内自动完成清理，位置不变。\n'
        '已投递普通问答清除正文，保留编号和会话关联；附件和未完成任务保留。'
    )).pack(anchor='w')

    about = ttk.Frame(tabs, padding=(20, 8))
    tabs.add(about, text='关于')
    page_frames['about'] = about
    about_head = ttk.Frame(about)
    about_head.pack(fill='x', pady=(0,6))
    ttk.Label(about_head, text='关于', font=(face,15,'bold'), foreground=INK).pack(side='left')
    ttk.Label(about_head, text='版本与更新记录', foreground=MUTED, font=small).pack(side='left', padx=(12,0))
    log_panel = tk.Frame(about, bg=CARD, highlightbackground=BORDER, highlightthickness=1, padx=18, pady=10)
    log_panel.pack(fill='x')
    try:
        releases = changelog_releases()
    except OSError:
        releases = []
        record('面板','关于页更新日志读取失败','WARN')
    if releases:
        current_release = releases[0]
        row = tk.Frame(log_panel, bg=CARD)
        row.pack(fill='x', pady=(0,8))
        tk.Label(row, text=current_release['version'], bg=CARD, fg=INK,
                 font=(face,15,'bold')).pack(side='left')
        if current_release.get('date'):
            tk.Label(row, text=current_release['date'], bg=CARD, fg=MUTED,
                     font=small).pack(side='left', padx=(10,0))
        tk.Label(row, text='当前版本', bg=ACCENT_SOFT, fg=ACCENT,
                 font=(face,9,'bold'), padx=8, pady=3).pack(side='right')
        from tkinter.scrolledtext import ScrolledText
        about_row = tk.Frame(log_panel, bg=CARD)
        about_row.pack(fill='x')
        about_log = tk.Text(about_row, wrap='char', width=80, height=8, padx=0, pady=0,
                           spacing3=0, font=(face,10), background=CARD, foreground='#475569',
                           relief='flat', highlightthickness=0, bd=0)
        about_scroll = SlimScrollbar(about_row, command=about_log.yview, bg=CARD, width=10)
        about_log.configure(yscrollcommand=about_scroll.set)
        about_log.pack(side='left', fill='both', expand=True)
        about_scroll.pack(side='right', fill='y', padx=(4,0), pady=2)
        attach_smooth_wheel(about_log)
        about_log.tag_configure('subheading', font=(face,10,'bold'), foreground=ACCENT, spacing1=6, spacing3=2)
        about_log.tag_configure('item', spacing3=3, lmargin1=8, lmargin2=20)
        for group in current_release['groups']:
            if about_log.index('end-1c') != '1.0':
                about_log.insert('end', '\n', 'item')
            about_log.insert('end', '● ' + markdown_plain(group['title']), 'subheading')
            for item in group['items']:
                about_log.insert('end', '\n•  ' + markdown_plain(item), 'item')
        about_log.configure(state='disabled')
        about_log.log_view = 'about_changelog'
    else:
        tk.Label(log_panel, text='无法读取 CHANGELOG.md，请检查安装目录。', bg=CARD, fg=MUTED, font=normal).pack(anchor='w')
    log_footer = ttk.Frame(about)
    log_footer.pack(fill='x', pady=(6,0))
    ttk.Label(log_footer, text='显示当前版本更新内容', foreground=MUTED, font=small).pack(side='left')
    more_logs = ttk.Button(log_footer, text='更多往期版本', style='Link.TButton', command=changelog)
    more_logs.pack(side='right')
    if len(releases) <= 1:
        more_logs.state(['disabled'])

    def form():
        c = {k: x.get().strip() for k, x in v.items() if k in fields}
        c['autostart_keep'] = defaults.get('autostart_keep', '')
        if 'data_dir' in defaults or home == profile_folder() / 'data':
            c['data_dir'] = str(home)
        c['opencode_path'] = c.get('opencode_path','').strip(chr(34))
        if not c.get('opencode_path'):
            c.pop('opencode_path', None)
        interval=c['poll_seconds']
        if not interval.isdecimal() or len(interval)>3:
            raise ValueError('收信间隔：请填写 10–900 之间的整数（秒）')
        c['poll_seconds']=int(interval)
        limit=c['mail_limit_mb']
        if not limit.isdecimal() or len(limit)>3:
            raise ValueError('附件上限：请填写 1–200 之间的整数（MB）')
        c['mail_limit_mb']=int(limit)
        rpm=c['rate_limit_pm']
        if not rpm.isdecimal() or len(rpm)>3:
            raise ValueError('发件人限流：请填写 1–120 之间的整数（封/分钟）')
        c['rate_limit_pm']=int(rpm)
        for k in ("imap_port", "smtp_port"):
            if not c[k].isdecimal():
                raise ValueError(k + " 请填写数字")
            c[k] = int(c[k])
        return p.validate(
            dict(
                c,
                allow=[x.strip() for x in users.get("1.0", "end-1c").splitlines() if x.strip()],
            )
        )

    results = Queue()
    console_requests = Queue()

    def console_worker():
        # F5 reads the live database. Stop serving the old root before moving it.
        with ExitStack() as resources:
            viewer = None
            while console_requests.get() == 'open':
                try:
                    if viewer is None:
                        viewer = resources.enter_context(audit.KeyViewer(home))
                    open_console(viewer)
                    record('控制台','已请求浏览器打开本机控制台')
                    results.put('控制台已打开 · 按 F5 查看最新数据。')
                except Exception as exc:
                    reason = '控制台打开失败 · ' + p.reason(exc)
                    record('控制台', reason, 'ERROR')
                    results.put(reason)
                finally:
                    results.put(('console',))

    busy = False
    diag_window = None
    jobs = {}
    job_seq = 0
    diag_lock = None
    lane_of = {
        '检查连接': 'conn',
        '连接检查': 'conn',
        '自发自收测试': 'mail',
        '通信测试': 'mail',
        '校验回复': 'mail',
        '全链路测试': 'full',
    }

    def lane_jobs(lane):
        return [job for job in jobs.values() if job['lane'] == lane]

    def release_diag_lock():
        nonlocal diag_lock, busy
        if not jobs:
            if diag_lock is not None:
                lock_close(diag_lock)
                diag_lock = None
            busy = False

    detail_until = 0.0

    def check(job_id, c, pw, mode, targets, cancelled):
        started = previous = time.monotonic()
        step_number = 0
        errors = []
        pending = []

        def emit(area, text, level):
            nonlocal previous, step_number
            now = time.monotonic()
            step_number += 1
            if level != 'INFO' or now < detail_until:
                if level == 'INFO' and area in ('IMAP', 'SMTP', 'OpenCode', '回环', '设置', '全链路'):
                    # Controlled step names and results (no addresses or mail bodies).
                    safe_text, marked = text, True
                else:
                    safe_text, marked = diagnostic_summary(area, text, level), False
                if now < detail_until:
                    safe_text += (f' · 步骤 {step_number} · 间隔 {round((now-previous)*1000)} ms'
                                  f' · 累计 {round((now-started)*1000)} ms · 目标数 {len(targets)}')
                detail_text = f'诊断 #{job_id} · {mode} · {safe_text}'
                record(area, audit.Detail(detail_text) if marked else detail_text, level)
            previous = now
            if level == 'ERROR':
                errors.append(area + '：' + text)
            elif level == 'WARN':
                pending.append(area + '：' + text)
            results.put((job_id, 'log', area + ' · ' + text))

        try:
            emit('设置', '配置校验与凭据读取通过', 'INFO')
            if mode == '自发自收测试':
                checks.loopback(c, pw, emit)
            elif mode in ('通信测试', '校验回复', '全链路测试'):
                import diagnostics
                if mode == '校验回复':
                    diagnostics.verify(c, pw, targets, emit, cancelled, home / 'diagnostics.db')
                else:
                    diagnostics.run(c, pw, targets, mode == '全链路测试', service, emit,
                                    cancelled, store=home / 'diagnostics.db')
            else:
                with service(c, emit) as api:
                    checks.run(c, pw, api, emit)
        except Exception as e:
            emit('诊断', p.reason(e), 'ERROR')
        finally:
            if errors:
                result = '失败 · ' + errors[0]
            elif cancelled.is_set():
                result = '已请求取消，请核对已发邮件'
            elif pending:
                result = '请核实 · ' + pending[-1]
            elif mode in ('通信测试', '校验回复', '全链路测试'):
                result = '诊断结束，请核对各项结果'
            else:
                result = '检查结束 · 全部通过'
            results.put((job_id, 'log', result))
            record('诊断',f'#{job_id} {mode} · '+('失败' if errors else '已取消' if cancelled.is_set() else '待核实' if pending else '结束'), 'ERROR' if errors else 'INFO')
            results.put((job_id, 'done', result, bool(errors), cancelled.is_set()))

    def begin_check(c, pw, mode, targets=()):
        nonlocal busy, job_seq, diag_lock
        if storage_action or closing_app or lane_jobs(lane_of[mode]):
            return None
        if not jobs:
            handle = lock_open()
            if handle is None:
                raise p.ChannelError('后台正在运行，请先停止再诊断')
            diag_lock = handle
        job_id = job_seq = job_seq + 1
        cancelled = Event()
        jobs[job_id] = {'mode': mode, 'lane': lane_of[mode], 'cancel': cancelled}
        busy = True
        sync()
        msg.set('诊断中 · ' + mode)
        update_log()
        try:
            Thread(target=check, args=(job_id, c, pw, mode, targets, cancelled), daemon=False).start()
        except Exception:
            jobs.pop(job_id, None)
            if not jobs:
                release_diag_lock()
            sync()
            raise
        return job_id

    def open_diagnostics(c):
        nonlocal diag_window
        if diag_window is not None and diag_window.winfo_exists():
            diag_window.lift()
            return
        win = diag_window = tk.Toplevel(root)
        win.title('CodePost 飞笺 · 诊断中心')
        win.transient(root)
        pane = ttk.Frame(win, padding=16)
        pane.pack(fill='both', expand=True)
        ttk.Label(pane, text='诊断中心', font=(face, normal[1] + 3, 'bold')).pack(anchor='w')
        ttk.Label(pane, text='通道邮箱：' + c['account'], foreground='#315674').pack(anchor='w', pady=(4, 8))
        lane_status = {}

        def section(title, tip):
            ttk.Label(pane, text=title, font=(face, normal[1] + 1, 'bold'),
                      foreground='#086e82').pack(anchor='w', pady=(10, 2))
            ttk.Label(pane, text=tip, foreground='#315674', wraplength=720,
                      justify='left').pack(anchor='w')

        def status_chip(parent, lane):
            var = lane_status[lane] = tk.StringVar(value='待命')
            ttk.Label(parent, textvariable=var, foreground='#426079').pack(side='right', padx=(8, 0))

        section('① 连接检查 · 独立进行，不发信、不调用模型',
                '只验证 IMAP、SMTP 和 OpenCode 程序/接口是否可用。可与下方测试同时运行。')
        tools = ttk.Frame(pane)
        tools.pack(fill='x', pady=(6, 2))

        section('② 邮箱通信测试 · 独立进行，只发测试信，不调用模型',
                '先选中地址，再点「通信测试」；其他邮箱发完即返回，7 天内可点「校验回复」。')
        box = ttk.Frame(pane)
        box.pack(fill='x', pady=(6, 0))
        recipients = tk.Listbox(box, selectmode='multiple', exportselection=False,
            height=min(6, max(2, len(c['allow']))), font=normal,
            foreground='#14324b', background='white', selectbackground='#086e82',
            selectforeground='white', relief='flat')
        for address in c['allow']:
            recipients.insert('end', address + ('   （通道自身，自动验证）' if address == c['account'] else ''))
        scroll = ttk.Scrollbar(box, command=recipients.yview)
        scroll.pack(side='right', fill='y')
        recipients.configure(yscrollcommand=scroll.set)
        recipients.pack(fill='x', expand=True)
        row = ttk.Frame(pane)
        row.pack(fill='x', pady=(6, 2))

        section('③ 全链路测试 · 独立进行，向自己发信并调用真实模型',
                '仅向通道邮箱自己发信，走完整收信、模型问答和回信；需在允许名单中。')
        fullrow = ttk.Frame(pane)
        fullrow.pack(fill='x', pady=(6, 2))
        allowed = c['account'] in c['allow']

        outbar = ttk.Frame(pane)
        outbar.pack(fill='x', pady=(8, 2))
        ttk.Label(outbar, text='诊断输出（只清显示，不影响日志文件）').pack(side='left')
        detail_timer = None
        def stop_detail():
            nonlocal detail_until, detail_timer
            detail_until = 0.0
            if detail_timer is not None:
                win.after_cancel(detail_timer)
                detail_timer = None
                detail_button.configure(text='详细诊断（10 分钟）')
                record('诊断', '已停止详细诊断')

        def toggle_detail():
            nonlocal detail_until, detail_timer
            if detail_timer is not None:
                stop_detail()
                return
            detail_until = time.monotonic() + DETAIL_MS / 1000
            detail_timer = win.after(DETAIL_MS, stop_detail)
            detail_button.configure(text='停止详细诊断')
            record('诊断', '开启详细诊断 · 仅记录步骤、耗时和数量')

        detail_button = ttk.Button(outbar, text='详细诊断（10 分钟）', command=toggle_detail)
        detail_button.pack(side='right', padx=6)
        clear_button = ttk.Button(outbar, text='清屏')
        clear_button.pack(side='right')
        output = ScrolledText(pane, width=72, height=8, font=normal, wrap='word',
                              state='disabled', foreground='#203b52')
        output.pack(fill='both', expand=True)

        def display(text):
            output.configure(state='normal')
            output.insert('end', text + '\n')
            output.see('end')
            output.configure(state='disabled')

        def clear_output():
            record('诊断','清屏')
            output.configure(state='normal')
            output.delete('1.0', 'end')
            output.configure(state='disabled')
        clear_button.configure(command=clear_output)
        win.display = display
        win.lane_status = lane_status

        foot = ttk.Frame(pane)
        foot.pack(fill='x', pady=(10, 0))
        commands = {}
        aborts = {}

        def dismiss():
            nonlocal diag_window
            record('诊断','请求关闭' if not jobs else '关闭被阻止 · 诊断未结束')
            if jobs:
                display('诊断进行中，请等待结束或取消等待。')
                return
            stop_detail()
            win.grab_release()
            win.destroy()
            diag_window = None

        def stop_lane(lane, message):
            record('诊断', message)
            for job in lane_jobs(lane):
                job['cancel'].set()
            display(message)
            enable()

        pending = set()

        def enable():
            import diagnostics
            pending.clear()
            try:
                pending.update(diagnostics.pending_targets(c, home / 'diagnostics.db'))
            except Exception as exc:
                record('诊断','待校验记录读取失败 · '+p.reason(exc),'ERROR')
                display('无法读取待校验记录，请检查 data 目录权限和数据库。')
            selected = recipients.curselection()
            recipients.configure(state='normal')
            recipients.delete(0, 'end')
            for address in c['allow']:
                suffix = '   （通道自身，自动验证）' if address == c['account'] else '   （待校验）' if address in pending else ''
                recipients.insert('end', address + suffix)
            for i in selected:
                recipients.selection_set(i)
            for name, btn in list(commands.items()):
                disabled = (bool(lane_jobs(lane_of[name]))
                            or (name == '校验回复' and not pending)
                            or (name == '全链路测试' and not allowed))
                btn.state(['disabled'] if disabled else ['!disabled'])
            recipients.configure(state='disabled' if lane_jobs('mail') else 'normal')
            for lane, btn in aborts.items():
                active = any(not job['cancel'].is_set() for job in lane_jobs(lane))
                btn.state(['!disabled'] if active else ['disabled'])
            close.state(['disabled'] if jobs else ['!disabled'])

        recipients.bind('<<ListboxSelect>>',lambda e:record('诊断',f'选择收件人 · 共 {len(recipients.curselection())} 个'))
        def launch(mode):
            record('诊断', '请求 · '+mode)
            lane = lane_of[mode]
            if closing_app or lane_jobs(lane):
                return
            selected = (tuple(c['allow'][i] for i in recipients.curselection())
                        if mode in ('通信测试', '校验回复') else (c['account'],))
            if mode == '校验回复':
                selected = tuple(t for t in selected if t in pending)
                if not selected:
                    record('诊断', '未选择待校验邮箱', 'WARN')
                    display('请选中标有「待校验」的邮箱。')
                    return
            if not selected:
                record('诊断','未选择授权地址','WARN')
                display('请先选中至少一个授权地址。')
                return
            if mode == '全链路测试' and not allowed:
                return
            if mode not in ('检查连接', '校验回复'):
                note = ('将发送测试邮件并调用当前工程配置的真实模型，可能消耗模型额度及调用时间。请求发出后不能立即取消；关闭窗口也会等待当前请求结束。仅在已获授权且确认可用时继续。'
                        if mode == '全链路测试' else '将向以下地址分别发送测试邮件，不调用模型。')
                if mode == '通信测试' and pending.intersection(selected):
                    note += '\n同一地址仅校验最近一次成功提交的测试信，重发将替换旧编号。'
                if not messagebox.askyesno(mode, note + '\n\n' + '\n'.join(selected) + '\n\n确认执行？', default='no', parent=win):
                    record('诊断','取消确认 · '+mode)
                    return
            try:
                if load(cfg) != c or form() != c or v['password'].get():
                    record('诊断','未启动 · 配置已变化','WARN')
                    display('设置已变化，请关闭后重新保存。')
                    return
                pw = credential(c['account'])
                display('开始 · ' + mode)
                begin_check(c, pw, mode, selected)
                lane_status[lane].set('执行中 · ' + mode + '…')
                enable()
            except Exception as exc:
                lane_status[lane].set('未开始')
                enable()
                record('诊断',mode+' 无法开始 · '+p.reason(exc),'ERROR')
                display('无法开始 · ' + p.reason(exc))

        conn_btn = ttk.Button(tools, text='连接检查', command=lambda: launch('连接检查'))
        conn_btn.pack(side='left', padx=(0, 6))
        commands['连接检查'] = conn_btn
        status_chip(tools, 'conn')

        for mode in ('通信测试', '校验回复', '自发自收测试'):
            btn = ttk.Button(row, text=mode, command=lambda name=mode: launch(name))
            btn.pack(side='left', padx=(0, 6))
            commands[mode] = btn
        mail_abort = ttk.Button(row, text='取消等待（邮箱）',
                                command=lambda: stop_lane('mail', '邮箱测试 · 已请求取消，不撤回已发邮件；等待当前操作结束。'))
        mail_abort.pack(side='left', padx=(0, 6))
        aborts['mail'] = mail_abort
        status_chip(row, 'mail')

        full_btn = ttk.Button(fullrow, text='全链路测试', command=lambda: launch('全链路测试'))
        full_btn.pack(side='left', padx=(0, 6))
        commands['全链路测试'] = full_btn
        full_abort = ttk.Button(fullrow, text='取消等待（全链路）',
                                command=lambda: stop_lane('full', '全链路 · 已请求取消，不撤回已发邮件；等待当前操作结束。'))
        full_abort.pack(side='left', padx=(0, 6))
        aborts['full'] = full_abort
        status_chip(fullrow, 'full')

        close = ttk.Button(foot, text='关闭', command=dismiss)
        close.pack(side='right')
        win.enable = enable
        enable()
        win.protocol('WM_DELETE_WINDOW', dismiss)
        win.bind('<Escape>', lambda e: dismiss())
        win.update_idletasks()
        win.geometry('+%d+%d' % (
            max(0, root.winfo_rootx() + (root.winfo_width() - win.winfo_reqwidth()) // 2),
            max(0, root.winfo_rooty() + (root.winfo_height() - win.winfo_reqheight()) // 2)))
        win.grab_set()


    def from_history():
        initial = Path(audit.ROOT).resolve().parent
        folder = filedialog.askdirectory(
            title=r"选择旧版安装目录（含 CodePost.pyw 和 data\settings.json）或含 settings.json 的用户配置目录",
            initialdir=str(initial), parent=root, mustexist=True
        )
        if not folder:
            record('设置','取消加载历史配置')
            return
        try:
            c = load(history_settings(folder))
        except Exception as exc:
            record("设置", "从历史版本加载失败 · "+p.reason(exc), "WARN")
            messagebox.showwarning(
                "从历史版本加载", "未找到可用配置。查找路径：\n" +
                "\n".join(map(str, history_candidates(folder))) +
                "\n请尝试选择上一层或下一层目录；文件存在时请检查内容和读取权限。", parent=root
            )
            return
        fill(c)
        record("设置", "从历史版本加载配置（不含密码）")
        msg.set("已从历史版本加载配置：只填表、不含密码，不导入历史记录。请核对后点「保存设置」。")

    def save_settings(zip_key="", clear_key=False):
        c = form()
        summary = f"{c['account']} · 授权 {len(c['allow'])} 个地址"
        with lock() as free:
            if not free:
                raise ValueError("请先停止后台，再保存")
            try:
                old = load(cfg) if cfg.exists() else {}
            except (ValueError, TypeError, KeyError):
                old = {}
            before = {address.strip() for address in old.get('allow', []) if address.strip()}
            after = set(c['allow'])
            if before != after:
                if not confirm_authorization_change(root, sorted(after - before), sorted(before - after), private):
                    record('设置', '取消授权邮箱变更，未保存')
                    msg.set('未保存 · 请返回修改授权邮箱名单。')
                    return False
            if zip_key and clear_key:
                raise ValueError('请勿同时填写新口令和勾选清除')
            credential(c["account"], v["password"].get())
            if zip_key or clear_key:
                credential('zip/default/' + c['account'], None if clear_key else zip_key)
                record('设置', '邮件默认口令已清除' if clear_key else '邮件默认口令已更新', 'INFO')
            registry_old = old.get('autostart', '否')
            new_autostart = c.get('autostart', '否')
            registry_changed = False
            needs_registry = (new_autostart == '是' or registry_old != new_autostart
                              or (os.name == 'nt' and autostart_info()[0] in ('active', 'stale')))
            if os.name == 'nt' and needs_registry:
                try:
                    set_autostart(new_autostart == '是')
                    registry_changed = True
                except (OSError, ImportError, ValueError) as exc:
                    record('设置', '更新开机启动项失败 · ' + p.reason(exc), 'WARN')
                    raise ValueError('无法更新 Windows 开机启动项，请核对当前用户权限') from exc
            try:
                save(cfg, c)
                defaults.update(c)
                audit.settings(
                    home,
                    old,
                    c,
                    bool(v["password"].get()),
                    False,
                )
                try:
                    save_profile(c)
                except OSError:
                    record("设置", "上次配置保存失败，请检查用户配置目录权限", "WARN")
            except Exception:
                if registry_changed:
                    try:
                        set_autostart(registry_old == '是')
                    except (OSError, ImportError, ValueError):
                        pass
                raise
        saved()
        refresh_autostart_state()
        msg.set("已保存 · " + summary)
        return True

    security_window = None
    def open_security():
        nonlocal security_window
        if security_window is not None and security_window.winfo_exists():
            security_window.lift()
            return
        with lock() as free:
            readonly = not free or busy or closing_app or (child is not None and child.poll() is None)
        if readonly:
            record('安全中心','查看已保存策略 · 只读')
        win = security_window = tk.Toplevel(root)
        win.withdraw()
        win.title('CodePost 飞笺 · 安全中心' + ('（只读）' if readonly else ''))
        win.transient(root)
        frame = ttk.Frame(win, padding=18)
        frame.pack(fill='both', expand=True)
        ttk.Label(frame, text='安全中心', font=(face, 15, 'bold'), foreground='#086e82').pack(anchor='w')
        ttk.Label(frame, text='当前为只读模式。停止后台后重新打开安全中心即可修改设置。' if readonly else '硬拦截规则由 CodePost 强制启用，邮件任务无法修改。',
                  wraplength=680, justify='left').pack(anchor='w', pady=(2, 8))

        sections = ttk.Notebook(frame)
        sections.pack(fill='both', expand=True, pady=6)
        policy = ttk.LabelFrame(sections, text='① 安全策略（本机强制拦截，不可关闭）', padding=10)
        sections.add(policy, text='安全策略')
        import outbound
        outgoing = ttk.Frame(sections, padding=10)
        sections.add(outgoing, text='外发检查（固定）')
        ttk.Label(outgoing, text='固定外发双层检查 · 默认启用、不可关闭', font=(face, 11, 'bold')).pack(anchor='w', pady=(0, 10))
        from tkinter.scrolledtext import ScrolledText
        fixed_policy = ScrolledText(outgoing, width=76, height=14, wrap='char', font=normal)
        fixed_policy.pack(fill='both', expand=True)
        fixed_policy.insert('1.0', outbound.POLICY_TEXT)
        fixed_policy.configure(state='disabled')
        fixed_policy.policy_view = 'outbound'
        for code, label in guard.POLICY_LABELS:
            ttk.Label(policy, text=f'{code}  {label}', wraplength=660, justify='left').pack(anchor='w')
        ttk.Label(policy, text='附加屏蔽词：命中即拒绝，留空不额外拦截。每行一个，最多 200 行、每行 64 字，不用正则。').pack(anchor='w', pady=(8, 2))
        words = tk.Text(policy, width=76, height=5, font=normal, relief='flat', padx=5, pady=3,
                        highlightthickness=1, highlightbackground='#c8d6e4', background='white', foreground='#14324b')
        words.pack(fill='x')
        words.insert('1.0', v['guard_words'].get())

        prompt_box = ttk.LabelFrame(sections, text='② 智能体提示词防护（软约束，可编辑）', padding=10)
        sections.add(prompt_box, text='提示词防护')
        ttk.Label(prompt_box, text='追加到提交给 OpenCode 的任务文本末尾；硬拦截仍然生效。留空表示本段提示不加入。').pack(anchor='w')
        prompt_text = tk.Text(prompt_box, width=76, height=12, font=normal, wrap='word', relief='flat', padx=5, pady=3,
                              highlightthickness=1, highlightbackground='#c8d6e4', background='white', foreground='#14324b')
        prompt_text.pack(fill='both', expand=True, pady=4)
        prompt_text.insert('1.0', v['guard_prompt'].get())
        prompt_row = ttk.Frame(prompt_box)
        prompt_row.pack(fill='x')
        count = ttk.Label(prompt_row, text='')

        def refresh_count(*_):
            count.config(text=f'{len(prompt_text.get("1.0", "end-1c"))} / {p.GUARD_PROMPT_MAX} 字')
        prompt_text.bind('<KeyRelease>', refresh_count)

        def reset_prompt():
            record('安全中心','恢复默认提示词 · 草稿')
            prompt_text.delete('1.0', 'end')
            prompt_text.insert('1.0', guard.DEFAULT_PROMPT)
            refresh_count()

        ttk.Button(prompt_row, text='恢复默认', command=reset_prompt).pack(side='left')
        count.pack(side='right')
        refresh_count()

        limit_box = ttk.LabelFrame(sections, text='③ 发件人限流', padding=10)
        sections.add(limit_box, text='发件人限流')
        draft_rate = tk.StringVar(win,value=v['rate_limit_pm'].get())
        row = ttk.Frame(limit_box)
        row.pack(anchor='w')
        ttk.Label(row, text='同一发件人每分钟最多').pack(side='left')
        rate_entry = ttk.Entry(row, textvariable=draft_rate, width=6)
        rate_entry.pack(side='left', padx=6)
        ttk.Label(row, text='封（1–120）；超出时同一窗口只回一封提醒。').pack(side='left')

        ttk.Label(limit_box, text='按发件地址分别统计最近 60 秒的来信，默认 6 封。超限邮件不执行，窗口滑过后请重新发送。',
                  wraplength=610, justify='left').pack(anchor='w', pady=10)
        crypto = ttk.LabelFrame(sections, text='④ 邮件加密', padding=12)
        sections.add(crypto, text='邮件加密')
        import sealed
        account = v['account'].get().strip()
        key_error = False
        if readonly:
            try:
                saved_key = credential('zip/default/' + account) if account else ''
            except (OSError, AttributeError, UnicodeError) as exc:
                key_error = True
                saved_key = '读取失败，请检查 Windows 凭据'
                record('安全中心','默认 ZIP 口令读取失败 · '+p.reason(exc),'WARN')
            except ValueError:
                saved_key = ''
            else:
                if saved_key:
                    record('安全中心','默认 ZIP 口令读取成功 · 只读')
        else:
            saved_key = sealed.default_key(account) if account else ''
        draft_key = tk.StringVar(win, value=saved_key or ('未设置' if readonly else ''))
        clear_key = tk.BooleanVar(win)
        key_row = ttk.Frame(crypto)
        key_row.pack(anchor='w', pady=5)
        ttk.Label(key_row, text='默认 ZIP 口令').pack(side='left')
        can_show = not readonly or (bool(saved_key) and not key_error)
        key_entry = ttk.Entry(key_row, textvariable=draft_key, width=30, exportselection=False,
                              show='*' if can_show else '')
        key_entry.pack(side='left', padx=8)
        timer = None
        def conceal(event=None):
            nonlocal timer
            if timer is not None:
                win.after_cancel(timer)
                timer = None
            if can_show and key_entry.winfo_exists():
                key_entry.configure(show='*')
                reveal.configure(text='显示口令')
                key_entry.selection_clear()

        def toggle_key():
            nonlocal timer
            if not key_entry.cget('show'):
                conceal()
                record('安全中心', '隐藏默认 ZIP 口令')
            elif can_show and not private:
                key_entry.configure(show='')
                reveal.configure(text='隐藏口令')
                timer = win.after(KEY_VISIBLE_MS, conceal)
                record('安全中心', '临时显示默认 ZIP 口令')

        reveal = ttk.Button(key_row, text='显示口令', command=toggle_key)
        reveal.pack(side='left', padx=(0, 6))
        if not can_show:
            reveal.state(['disabled'])
        sections.bind('<<NotebookTabChanged>>', conceal, add='+')
        key_entry.bind('<Unmap>', conceal, add='+')
        win.bind('<Destroy>', lambda e: conceal() if e.widget is win else None, add='+')
        clear_key.trace_add('write', lambda *_: conceal())
        ttk.Checkbutton(key_row, text='清除已存口令', variable=clear_key,
                        command=lambda: key_entry.configure(state='disabled' if clear_key.get() else 'normal')).pack(side='left')
        ttk.Label(crypto, text='口令显示 30 秒，切页自动隐藏。' + ('' if readonly else '留空沿用原值；清除默认口令不会删除历史记录。'),
                  wraplength=610, foreground='#944500').pack(anchor='w')
        current_mode = v['encrypt_reply'].get()
        enabled = tk.BooleanVar(win, value=current_mode != '否')
        draft_mode = tk.StringVar(win, value='仅附件' if current_mode == '仅附件' else '是')
        def update_modes():
            for option in options:
                option.state(['!disabled' if enabled.get() else 'disabled'])
        ttk.Checkbutton(crypto, text='普通来信也默认加密回信', variable=enabled,
                        command=update_modes).pack(anchor='w', pady=(12, 4))
        options = []
        for value, label, desc in [('仅附件', '仅附件加密', '正文直接显示；没有附件时不生成压缩包。'),
                                   ('是', '附件和正文均加密', '打开加密 ZIP 中的带日期时间前缀的 reply.txt 阅读答复。')]:
            row = ttk.Frame(crypto)
            row.pack(anchor='w', padx=18, pady=3)
            choice = ttk.Radiobutton(row, text=label, variable=draft_mode, value=value)
            choice.pack(side='left')
            # Defence in depth: the switch-off state must reject clicks even if a
            # platform theme keeps the radio interactive.
            choice.bind('<Button-1>', lambda e: None if enabled.get() else 'break')
            options.append(choice)
            ttk.Label(row, text=desc, foreground='#426079', wraplength=395).pack(side='left', padx=8)
        update_modes()
        enabled.trace_add('write', lambda *_: update_modes())
        # While the switch is off, a radio must not change the draft mode even
        # when triggered programmatically; restore the previous choice.
        last_mode, flipping = [draft_mode.get()], [False]
        def mode_trace(*_):
            if flipping[0]:
                return
            if enabled.get():
                last_mode[0] = draft_mode.get()
            elif draft_mode.get() != last_mode[0]:
                flipping[0] = True
                try:
                    draft_mode.set(last_mode[0])
                finally:
                    flipping[0] = False
        draft_mode.trace_add('write', mode_trace)
        try:
            import pyzipper
            provider = '加密组件可用'
        except (ImportError, OSError):
            provider = '加密组件不可用：请确认使用 x64 Python 并完整解压正式发布包。'
        for hint in (provider, '超时、终止等异常仅发送固定明文提示，不含业务结果或附件。业务回信加密失败时不发送明文。', '启用后请先设置默认口令，否则会先提示补口令。收到加密 ZIP 或临时口令时，默认保护正文和附件。',
                     '单独写「回信加密：是」可指定全部加密，「回信加密：否」指定明文。「口令：临时口令」仅用于本次。'):
            ttk.Label(crypto, text=hint, wraplength=610, justify='left').pack(anchor='w', pady=(6, 0))

        sharing = ttk.LabelFrame(sections, text='⑤ 跨邮箱续接', padding=12)
        sections.add(sharing, text='跨邮箱续接')
        draft_cross = tk.StringVar(win, value=v['cross_mail'].get())
        ttk.Checkbutton(sharing, text='允许白名单内的邮箱跨邮箱续接同一任务（默认关闭）',
                        variable=draft_cross, onvalue='是', offvalue='否').pack(anchor='w', pady=6)
        for title, hint in (
            ('关闭时', '请用发起任务的邮箱回复自己收到的飞笺答复。换邮箱追问会收到限制说明，任务不执行。'),
            ('开启时', '例如 A 发起后，直接回复飞笺答复，把发件地址切换为 B。两者都须在白名单内，收件人只填通道邮箱。'),
            ('另起任务', '在新增正文首行单独写“新建会话”，下一行写完整要求。只使用本轮正文和附件，不继承原会话。'),
            ('识别会话', '保留主题标记和原邮件回复关系。仅有相同主题不能续接；不要转发或复制标题代替回复。'),
            ('回信对象', '只回本轮发件邮箱，不抄送其他参与者。补口令仍须用收到口令提示的邮箱回复。'),
            ('隐私风险', '所有白名单邮箱都可能通过有效回复获取历史上下文。只在这些邮箱彼此可信时开启。关闭不会撤回已发内容。'),
        ):
            ttk.Label(sharing, text=title+'　'+hint, justify='left', wraplength=610,
                      foreground='#944500' if title=='隐私风险' else '#264962').pack(anchor='w', pady=6)

        foot = ttk.Frame(frame)
        foot.pack(fill='x', pady=(10, 0))
        status = ttk.Label(foot, text='', foreground='#426079')
        status.pack(side='left')

        for widget, label in ((words,'附加屏蔽词'),(prompt_text,'提示词'),(rate_entry,'限流'),(key_entry,'默认 ZIP 口令')):
            if not readonly:
                observe_edit(widget, label)
        def note_choice(label,variable):
            def note(*_):
                if label == '加密范围' and not enabled.get():
                    return
                record('安全中心',f'{label} · 草稿：{variable.get()}')
            variable.trace_add('write',note)
        for label, variable in [('清除已存口令',clear_key),('普通回信加密',enabled),('加密范围',draft_mode),('跨邮箱续接',draft_cross)]:
            note_choice(label,variable)
        def do_cancel():
            record('安全中心','关闭只读视图' if readonly else '取消编辑并关闭')
            win.destroy()

        def do_save():
            nonlocal saved_key
            if readonly:
                return
            prior = {k:v[k].get() for k in ('guard_words','guard_prompt','rate_limit_pm','encrypt_reply','cross_mail')}
            v['cross_mail'].set(draft_cross.get())
            v['encrypt_reply'].set(draft_mode.get() if enabled.get() else '否')
            v['rate_limit_pm'].set(draft_rate.get())
            v['guard_words'].set(words.get('1.0', 'end-1c').rstrip('\n'))
            v['guard_prompt'].set(prompt_text.get('1.0', 'end-1c'))
            try:
                if account != v['account'].get().strip():
                    raise ValueError('邮箱已变更，请重新打开安全中心。')
                new_key = draft_key.get().strip()
                clear = clear_key.get()
                if not save_settings('' if clear or new_key == saved_key else new_key, clear):
                    for k, value in prior.items(): v[k].set(value)
                    status.config(text='未保存 · 已取消授权邮箱变更')
                    return
                saved_key = '' if clear else (new_key or saved_key)
                draft_key.set(saved_key)
                if clear:
                    clear_key.set(False)
                key_entry.configure(state='normal')
            except ValueError as e:
                for k,value in prior.items(): v[k].set(value)
                record('安全中心','校验未通过 · '+p.reason(e), 'WARN')
                status.config(text='未保存 · ' + str(e))
                messagebox.showwarning('安全中心', str(e), parent=win)
            except Exception as e:
                for k,value in prior.items(): v[k].set(value)
                record('安全中心','保存失败 · '+p.reason(e),'ERROR')
                status.config(text='保存失败 · ' + p.reason(e))
            else:
                record('安全中心','已保存')
                status.config(text='已保存 · ' + time.strftime('%H:%M:%S'))

        # Read-only windows have no Save callback to keep Tcl variables alive.
        win.security_vars = (draft_rate, draft_key, clear_key, enabled, draft_mode, draft_cross)
        if readonly:
            def freeze(parent):
                for w in parent.winfo_children():
                    if isinstance(w, ttk.Entry):
                        w.configure(state='readonly')
                    elif w is not reveal and isinstance(w, (tk.Text, ttk.Button, ttk.Checkbutton, ttk.Radiobutton)):
                        w.configure(state='disabled')
                    freeze(w)
            freeze(sections)
        ttk.Button(foot, text='关闭' if readonly else '取消', command=do_cancel).pack(side='right', padx=(6, 0))
        if not readonly:
            ttk.Button(foot, text='保存', style='Start.TButton', command=do_save).pack(side='right')
        win.protocol('WM_DELETE_WINDOW', do_cancel)
        win.bind('<Escape>', lambda e: do_cancel())
        win.update_idletasks()
        sw, sh = root.winfo_screenwidth(), root.winfo_screenheight()
        width, height = min(win.winfo_reqwidth(),sw-40), min(win.winfo_reqheight(),sh-90)
        x = root.winfo_rootx() + (root.winfo_width()-width)//2
        y = root.winfo_rooty() + (root.winfo_height()-height)//2
        win.geometry(f'{width}x{height}+{max(0,min(x,sw-width-12))}+{max(0,min(y,sh-height-65))}')
        win.deiconify()
        win.grab_set()

    def start_worker():
        nonlocal child, launched, failure
        if not notice_accepted and not starting_auto:
            show_notice()
            return
        with lock() as free:
            if not free:
                raise ValueError("后台已运行")
            stop.unlink(missing_ok=True)
        record("后台", "请求启动 · 正在检查连接，不发测试信")
        windowless = Path(sys.executable).with_name('pythonw.exe')
        child = subprocess.Popen(
            [
                str(windowless if windowless.is_file() else sys.executable),
                "-B",
                str(Path(__file__).resolve()),
                "worker",
            ],
            creationflags=getattr(subprocess, 'CREATE_NO_WINDOW', 0),
        )
        launched = time.monotonic()
        failure = ""
        sync()

    def open_console_request():
        if private or closing_app:
            record('设置', '打开控制台 · 隐私模式或正在退出，未打开')
            return
        record('设置', '打开控制台')
        console_button.state(['disabled'])
        msg.set('正在打开本机控制台…')
        console_requests.put('open')

    def action(cmd):
        if not notice_accepted and not starting_auto:
            show_notice()
            return
        if storage_action:
            return
        if cmd != '保存' and cmd in ('启动', '停止', '历史', '管理平台', '安全中心', '诊断中心'):
            record('面板', '执行 · ' + cmd)
        if private or closing_app:
            return
        try:
            if cmd == '历史':
                from_history()
                return
            if cmd == '安全中心':
                open_security()
                return
            if cmd == '管理平台':
                open_console_request()
                return
            if cmd == "停止":
                record("后台", "请求停止")
                stop.touch()
                sync()
                msg.set("正在停止，等待当前操作结束")
                return
            if busy:
                raise ValueError("检查正在进行，请稍候")
            if child and child.poll() is None:
                raise ValueError("后台尚未停止，请勿重复操作")
            c = form()
            summary = f"{c['account']} · 授权 {len(c['allow'])} 个地址"
            if cmd == "保存":
                save_settings()
                return
            if (
                not cfg.exists()
                or load(cfg) != c
                or v["password"].get()
            ):
                raise ValueError("请先保存设置")
            if cmd == '诊断中心':
                open_diagnostics(c)
                return
            pw = credential(c['account'])
            if cmd != "启动":
                raise ValueError("未知操作")
            start_worker()
            msg.set("正在检查连接，首次收信成功后显示运行中。")
        except ValueError as e:
            record(
                "设置",
                cmd
                + " · "
                + ('主题标记校验失败' if '主题标记' in str(e) else p.reason(e)),
                "WARN",
            )
            msg.set("未完成 · " + str(e)[:180])
            focus_error(str(e))
        except Exception as e:
            record("设置", cmd + " · " + p.reason(e), "ERROR")
            msg.set("操作失败 · " + p.reason(e))

    launched = None
    failure = ''
    def focus_error(text):
        server = any(k in text.lower() for k in ('imap','smtp','opencode','目录','路径','端口','服务器','收信间隔','附件上限'))
        if '自启动' in text or '进度提醒' in text:
            show_page('general')
        else:
            show_page('srv' if server else 'mail')
        for key, label in [('poll_seconds','收信间隔'),('mail_limit_mb','附件上限'),('account','邮箱账号'),('password','密码'),('key','主题标记'),('workspace','目录'),('opencode_path','程序路径'),('imap_port','imap 端口'),('smtp_port','smtp 端口'),('imap','imap'),('smtp','smtp')]:
            if label in text.lower():
                for widget,_ in inputs:
                    if 'textvariable' in widget.keys() and str(widget.cget('textvariable'))==str(v[key]):
                        widget.focus_set()
                        return
        if '允许通信' in text:
            users.focus_set()

    style.configure('Link.TButton', padding=(5,2), width=0, borderwidth=0, background=BG, foreground=ACCENT, relief='flat')
    style.map('Link.TButton', background=[('active','#e6f2f6'),('pressed','#dcebef')], foreground=[('active',ACCENT_DARK),('disabled',MUTED)])
    console_button = buttons['控制台']
    for key,label in [('保存','保存设置'), ('历史','从历史版本加载')]:
        button = buttons[key] = ttk.Button(bar, text=label, width=0, command=lambda k=key: action(k),
                                          style='Link.TButton' if key=='历史' else 'TButton')
        button.pack(side='right' if key=='保存' else 'left', padx=5)
    buttons['停止'] = ttk.Button(controls, text='停止', width=6, command=lambda: action('停止'))
    buttons['停止'].pack(side='right')
    buttons['启动'] = ttk.Button(controls, text='启动', style='Start.TButton', width=6, command=lambda: action('启动'))
    buttons['启动'].pack(side='right', padx=(0,8))
    note=ttk.Label(base,textvariable=msg,justify='left',wraplength=780,foreground=MUTED,font=small)
    note.pack(fill='x',pady=(1,2))

    def confirm_retry(event=None):
        from contextlib import closing
        from tkinter import simpledialog
        if private or closing_app or busy or storage_action or root.grab_current() is not None:
            return
        if not notice_accepted:
            show_notice()
            return
        record('重投','打开重投确认')
        n = simpledialog.askinteger('确认重投', '请输入控制台「异常件」中可重投任务的任务编号（不含 #）',
                                    parent=root, minvalue=1, maxvalue=9223372036854775807)
        if not n:
            record('重投','取消输入')
            return
        try:
            config = load(cfg)
            uri = (home/'queue.db').resolve().as_uri()+'?mode=rw'
            with closing(sqlite3.connect(uri, uri=True, timeout=.5)) as db:
                blocked = (db.execute("SELECT 1 FROM sqlite_master WHERE type='table' AND name='outbound_blocks'").fetchone()
                           and db.execute('SELECT 1 FROM outbound_blocks WHERE job=?', (n,)).fetchone())
                if blocked:
                    raise ValueError('已触发外发安全拦截，不能重投原业务结果')
                sql = """SELECT j.owner,j.subject,a.received,j.mid FROM jobs j
                         LEFT JOIN archive a ON a.job=j.rowid WHERE j.rowid=? AND j.account=?
                         AND j.delivery='投递失败' AND j.result IS NOT NULL"""
                if db.execute("SELECT 1 FROM sqlite_master WHERE type='table' AND name='outbound_blocks'").fetchone():
                    sql += ' AND NOT EXISTS (SELECT 1 FROM outbound_blocks WHERE job=j.rowid)'
                args = (n,config['account'])
                row = db.execute(sql,args).fetchone()
                if not row or row[0] not in config['allow'] or config['key'] not in (row[1] or ''):
                    raise ValueError()
                owner,subject,stamp,_ = row
                if not messagebox.askyesno('确认重新投递',
                        f'任务 #{n} · 将原答复重新发给 {owner}？\n收件时间：{stamp}\n主题：{subject}\n不重新调用模型。',
                        parent=root, default='no'):
                    record('重投',f'#{n} 取消确认')
                    return
                db.execute('BEGIN IMMEDIATE')
                if load(cfg)!=config or db.execute(sql,args).fetchone()!=row or not p.retry(db,config,n):
                    raise ValueError()
            record('重投',f'#{n} 已排队')
            msg.set('已排队，后台运行时重新投递原答复。')
        except (OSError,sqlite3.Error,ValueError,OverflowError) as exc:
            record('重投',f'#{n} 未重投 · 核对编号、授权、状态与数据库 · '+p.reason(exc),'ERROR')
            messagebox.showerror('未重投','请核对任务编号、授权、投递状态与数据库；已触发外发安全拦截的任务不能重投业务结果。',parent=root)
    root.bind('<Control-Shift-R>',confirm_retry)
    from tkinter.scrolledtext import ScrolledText

    def show_notice():
        nonlocal notice_window
        if notice_accepted or notice_window is not None:
            return
        def accept():
            nonlocal notice_accepted, notice_window
            notice_accepted = True
            notice_window = None
            record('面板', '已阅读安全使用须知')
            root.after(150, autostart_review)
        def leave():
            accept()
            request_exit()  # Explicit exit retains normal stop-background semantics.
        notice_window = safety_notice(root, accept, leave)

    def restore(reading=True):
        root.deiconify()
        root.lift()
        root.focus_force()
        if not closing_app and reading:
            show_notice()

    def finish():
        nonlocal closing_app
        closing_app = True
        for job in list(jobs.values()):
            job['cancel'].set()
        try:
            with lock() as free:
                ready = exit_ready(stop, free, busy or (child is not None and child.poll() is None))
        except OSError:
            closing_app = False
            restore()
            msg.set('无法写入停止标记，请检查目录权限。')
            return
        if ready:
            root.after_idle(root.quit)
        else:
            restore()
            msg.set('正在退出，等待当前操作完成，请勿强制关机。')
            root.after(500,finish)

    def request_exit():
        if not notice_accepted and notice_window is not None:
            return
        record('面板','请求退出并停止后台')
        if storage_action:
            msg.set('正在'+storage_action+'，请完成后再退出。')
        elif not closing_app:
            finish()

    def hide():
        if not notice_accepted:
            show_notice()
            return
        record('面板','隐藏到托盘' if tray.available else '托盘不可用，询问是否退出')
        if help_win is not None and help_win.winfo_exists():
            help_win.destroy()
        if not closing_app:
            if tray.available:
                root.withdraw()
            else:
                if messagebox.askyesno('托盘不可用','是否停止后台并退出飞笺？',parent=root,default='no'):
                    request_exit()
    root.protocol('WM_DELETE_WINDOW',hide)
    menu = tk.Menu(root,tearoff=False,font=normal)
    menu.add_command(label='打开 CodePost 飞笺',command=restore)
    menu.add_command(label='打开控制台',command=open_console_request)
    menu.add_separator()
    menu.add_command(label='退出（停止后台）',command=request_exit)
    def events():
        while tray.events:
            command = tray.events.pop(0)
            if command == 'show':
                restore()
            elif command == 'menu':
                x,y = root.winfo_pointerxy()
                menu.tk_popup(x,y)
        root.after(150,events)
    events()
    usage=tk.StringVar()
    row=ttk.Frame(base);row.pack(fill='x',pady=(8,2))
    log_selector = ttk.Combobox(row, values=('任务日志','系统日志'), state='readonly', width=9)
    log_selector.current(0)
    log_selector.pack(side='left')
    ttk.Label(row,text='· 只读，可选中复制',foreground=MUTED,font=small).pack(side='left',padx=(6,0))
    ttk.Button(row,text='清屏',style='Link.TButton',command=lambda:clear_log()).pack(side='left',padx=(2,0))
    ttk.Label(row,textvariable=usage,foreground=MUTED,font=small).pack(side='right')
    history = ScrolledText(base,height=10,width=70,wrap='word',font=normal,state='disabled',
                           background=CARD,foreground=BODY,relief='flat',borderwidth=1,
                           highlightthickness=1,highlightbackground=BORDER,highlightcolor=ACCENT,
                           padx=12,pady=9)
    attach_smooth_wheel(history)
    history.log_view = 'history'
    history.pack(fill='both',expand=True,pady=(4,0))

    last_log = None
    log_kind = 'task'
    cleared = {}

    def switch_logs(event):
        nonlocal log_kind, last_log
        log_kind = 'system' if log_selector.current() else 'task'
        last_log = None
        update_log()

    log_selector.bind('<<ComboboxSelected>>', switch_logs)

    def clear_log():
        nonlocal last_log
        last_log = cleared[log_kind] = log_text(home, log_kind)
        history.configure(state='normal')
        history.delete('1.0', 'end')
        history.insert('end', '已清屏 · 新日志会继续显示；历史仍保存在 log/' + audit.log_path(home, log_kind).name)
        history.configure(state='disabled')

    def update_log():
        nonlocal last_log
        full = log_text(home, log_kind)
        if full == last_log or (not full and last_log):
            return
        text = after_clear(cleared.get(log_kind), full)
        follow = last_log is None or history.yview()[1] >= .995
        pos = history.yview()[0]
        history.configure(state='normal')
        try:
            history.delete('1.0','end')
            history.tag_config('ERROR',foreground='#ad2921',background='#fff1ee')
            history.tag_config('WARN',foreground='#95510b',background='#fff7db')
            for n,line in enumerate((text or '暂无运行记录').splitlines()):
                if n: history.insert('end','\n')
                history.insert('end',line,('ERROR' if ' ERROR ' in line else 'WARN' if ' WARN ' in line else 'INFO',))
            if follow:
                history.see('end')
            else:
                history.yview_moveto(pos)
            last_log = full
        finally:
            history.configure(state='disabled')

    def drain():
        nonlocal busy
        while not results.empty():
            x = results.get()
            if x == ('console',):
                console_button.state(['!disabled'])
                continue
            if isinstance(x, tuple) and len(x) >= 3 and isinstance(x[0], int):
                job_id, kind = x[0], x[1]
                if kind == 'log':
                    text = x[2]
                    if diag_window is not None and diag_window.winfo_exists():
                        diag_window.display(text)
                    update_log()
                    msg.set(text)
                elif kind == 'done':
                    result, failed, was_cancelled = x[2], x[3], x[4]
                    job = jobs.pop(job_id, None)
                    if job and diag_window is not None and diag_window.winfo_exists():
                        var = diag_window.lane_status.get(job['lane'])
                        if var is not None:
                            if failed:
                                var.set('失败 · 详见下方日志')
                            elif was_cancelled:
                                var.set('已取消')
                            elif '待确认' in result or '请核实' in result:
                                var.set('待确认 · 详见下方日志')
                            else:
                                var.set('已完成 · 详见下方日志')
                    if not jobs:
                        release_diag_lock()
                    if diag_window is not None and diag_window.winfo_exists():
                        diag_window.enable()
                    sync()
                continue
            update_log()
            msg.set(x)
        root.after(300, drain)

    drain()

    def sync():
        nonlocal launched, failure, child
        with lock() as free:
            active = not free and not busy
        raw = status.read_text(encoding='utf8') if status.exists() else ''
        starting = False
        if child is not None:
            code = child.poll()
            own = raw.startswith(f'PID {child.pid} · ')
            if code is None:
                starting = not own or not active
                if starting:
                    raw = '正在等待后台响应…' if time.monotonic()-launched < 15 else '后台尚未就绪，请查看日志或点击停止'
            else:
                if not own or (not stop.exists() and '失败' not in raw and '已停止' not in raw):
                    failure = f'后台异常退出 · 退出码 {code} · 请核对安装目录、依赖和文件权限'
                    record('后台',failure,'ERROR')
                child = None
                launched = None
                msg.set('可修改设置后重新启动。' if not stop.exists() else '后台已停止，可以修改设置。')
        if not active and failure:
            raw = failure
        stopping = stop.exists() and (starting or active)
        label = start_label(active,starting,stopping,raw)
        locked = active or starting or busy or closing_app or bool(storage_action)
        live = None
        if defaults.get('account') and (active or root.state() not in ('withdrawn','iconic') or last_log is None):
            import scheduler
            try:
                live = scheduler.status(home, defaults)
            except (sqlite3.Error, ValueError, KeyError, OSError):
                pass
        if storage_action:
            reason = '正在'+storage_action
        elif closing_app or busy:
            reason = '正在关闭' if closing_app else '正在诊断'
        elif stopping or label == '启动中':
            reason = '后台正在停止' if stopping else '后台正在启动'
        elif active and child is None:
            reason = '数据目录正被其他进程占用'
        elif active and live is None:
            reason = '暂时无法读取任务状态'
        elif active and live and live['running']:
            reason = '后台正在执行任务，完成后再试'
        else:
            reason = ''
        for button in (migrate, trim_button):
            button.state(['disabled'] if reason else ['!disabled'])
        update_storage_state(reason+'，不可迁移或清理' if reason else
                             '可迁移或清理，程序会自动停止并恢复后台' if active else '后台已停止，可迁移或清理')
        for widget,normal_state in inputs:
            target = 'disabled' if locked else normal_state
            if str(widget.cget('state')) != target:
                widget.configure(state=target)
        for key,button in buttons.items():
            if key in ('控制台','隐私模式'):
                continue
            enabled = ((active or starting) and not stopping and not closing_app) if key=='停止' else not locked
            if key=='安全中心':
                enabled = not closing_app and not busy
            button.state(['!disabled'] if enabled and not storage_action else ['disabled'])
        buttons['启动'].configure(text=label)
        bad = '失败' in raw or '暂停' in raw or '异常' in raw
        title = '正在检查' if busy else ('未运行' if label=='启动' else '启动失败' if label=='重新启动' else label)
        light.config(text=title,fg='#b91c1c' if bad else ACCENT,bg='#fee2e2' if bad else ACCENT_SOFT)
        if stopping:
            text='等待当前操作结束，不再接收新任务。'
        elif busy:
            text='正在诊断 · 不启动收信后台'
        elif active or starting or bad:
            text = raw or '等待后台报告状态'
        else:
            text = '已停止 · 不接收任务' if raw else '后台未启动 · 暂不收取任务邮件'
        state.set(text)
        paused = ('暂停收信' in raw or '容量阈值' in raw)
        if active and label=='运行中' and msg.get().startswith(('正在检查连接','收信异常')):
            msg.set('启动成功 · 可以发送新任务。修改配置前请先停止。')
        if paused and active and not stopping and not busy:
            guidance = []
            if '容量阈值' in raw:
                guidance.append('主库满：点「数据存储 → 清理主库」，不要删除 queue.db')
            if '可用空间' in raw:
                guidance.append('数据盘可用空间低于 256 MiB，请先腾出空间')
            if guidance:
                msg.set('收信已暂停 · ' + '；'.join(guidance))
        elif active and label=='运行中' and msg.get().startswith('收信已暂停'):
            msg.set('收信已恢复。')
        elif label=='重试中':
            msg.set('收信异常，后台会自动重试。可停止后修改设置。')
        note.configure(foreground='#b91c1c' if any(k in msg.get() for k in ('失败','未完成','异常','暂停')) else MUTED)

        return live

    def refresh():
        try:
            live = sync()
            if root.state() not in ('withdrawn','iconic') or last_log is None:
                update_log()
                size = (home/'queue.db').stat().st_size if (home/'queue.db').exists() else 0
                counts = f"运行 {live['running']}/{live['limit']} · 排队 {live['queued']} · " if live else ''
                usage.set(counts + f'队列与历史库 {size/1048576:.2f} / {audit.DB_LIMIT//1048576} MiB（满后暂停收信）')
        except OSError as exc:
            state.set('无法读取后台状态 · ' + checks.reason(exc))
        finally:
            root.after(650, refresh)

    root.update_idletasks()
    sw,sh=root.winfo_screenwidth(),root.winfo_screenheight()
    w,h=min(sw-24,root.winfo_reqwidth()),min(sh-70,root.winfo_reqheight()+18)
    root.minsize(min(w,750),min(h,530))
    root.geometry(f'{w}x{h}+{max(0,(sw-w)//2)}+{max(0,(sh-h)//2-12)}')
    sync_nav()
    refresh()
    bind_window_icon(root,icon)
    def autostart_session():
        nonlocal starting_auto
        record('面板','登录后自动启动')
        try:
            if not cfg.exists() or not defaults.get('account') or not defaults.get('allow'):
                raise ValueError('尚未保存可用设置')
            starting_auto = True
            try:
                action('启动')
            finally:
                starting_auto = False
        except Exception as exc:
            record('面板','登录后自动启动失败 · ' + p.reason(exc), 'WARN')
            msg.set('自动启动未完成 · 请核对设置后手动启动')
            restore(reading=False)
            return
        if child is not None and tray.available:
            root.withdraw()
            record('面板','登录后自动启动 · 后台运行并最小化到托盘')
        else:
            # Login launch itself must never wait for a reading dialog. The
            # window is visible without a tray; the notice opens on first use.
            restore(reading=False)
    if auto_launch:
        root.after(150, autostart_session)
    else:
        root.deiconify()
        show_notice()
    console_thread = Thread(target=console_worker, name='console-server', daemon=False)
    console_thread.start()
    try:
        root.mainloop()
    finally:
        console_requests.put('stop')
        console_thread.join()
        tray.close()
        record('面板','关闭窗口并退出')
        lock_close(desktop_lock)
        root.destroy()


if __name__ == "__main__":
    if sys.argv[1:] == ["worker"]:
        home = startup_home()
        worker(preflight=True)
    else:
        gui()
