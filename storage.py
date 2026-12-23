"""Offline data copies. Callers hold the source worker lock until publication."""
import hashlib
import json
import re
import stat
from datetime import datetime
import os
import sqlite3
import shutil
import tempfile
from contextlib import closing, contextmanager
from pathlib import Path

import audit


def checked(path, *, source=None, create=False):
    if not isinstance(path, (str, Path)):
        raise ValueError('数据目录格式不正确')
    path = Path(path)
    if not path.is_absolute() or str(path).startswith(('\\\\', '//')):
        raise ValueError('请选择本机绝对路径，不支持网络目录')
    path = path.resolve()
    program = audit.ROOT.resolve()
    if path == program or program in path.parents or path in program.parents:
        raise ValueError('数据目录必须在程序目录之外')
    if source:
        for root in (source.resolve(), audit.log_path(source).parent.resolve(), audit.console_dir(source).resolve()):
            if path == root or root in path.parents or path in root.parents:
                raise ValueError('数据目录不能与原目录、日志或控制台重叠')
    if os.name == 'nt':
        import ctypes
        if path.drive.startswith('\\\\') or ctypes.windll.kernel32.GetDriveTypeW(path.anchor) not in (2, 3, 6):
            raise ValueError('请选择可用的本机磁盘')
    if create:
        path.mkdir(exist_ok=True)
    if not path.is_dir():
        raise ValueError('数据目录不可用，请恢复原目录后重试')
    with tempfile.NamedTemporaryFile(dir=path) as probe:
        probe.write(b'1')
        probe.flush()
    return path


def _digest(path, output=None):
    digest = hashlib.sha256()
    with path.open('rb') as stream:
        while chunk := stream.read(1024 * 1024):
            digest.update(chunk)
            if output is not None:
                output.write(chunk)
    return digest.hexdigest()


def _copy(source, target):
    if source.is_symlink() or getattr(source.lstat(), 'st_file_attributes', 0) & 0x400:
        raise ValueError('数据中含链接或重解析点，请先核对')
    if source.is_dir():
        target.mkdir()
        for item in source.iterdir():
            _copy(item, target / item.name)
    elif source.is_file():
        with target.open('xb') as out:
            expected = _digest(source, out)
            out.flush()
            os.fsync(out.fileno())
        if _digest(target) != expected:
            raise ValueError('文件复制校验失败')
    else:
        raise ValueError('数据中含非常规文件')


@contextmanager
def staged_copy(source, target):
    if any(target.iterdir()) or any(os.path.lexists(p) for p in (audit.log_path(target).parent, audit.console_dir(target))):
        raise ValueError('请选择空目录，不覆盖或合并已有数据')
    # Never publish partially verified files. Roll back only entries we installed.
    installed = []
    try:
        with tempfile.TemporaryDirectory(dir=target) as temp:
            stage = Path(temp) / 'payload'
            stage.mkdir()
            _copy_data(source, stage)

            for item in stage.iterdir():
                dest = audit.log_path(target).parent if item.name == 'log' else target / item.name
                if os.path.lexists(dest):
                    raise ValueError('目标已有数据或日志，请选择其他空目录')
                item.rename(dest)
                installed.append(dest)
        # Finish all fallible staging cleanup before committing the profile.
        yield
    except BaseException:
        for path in reversed(installed):
            if path.is_dir():
                shutil.rmtree(path)
            else:
                path.unlink()
        raise


def _copy_data(source, target):
    external = audit.log_path(source).parent
    for item in source.iterdir() if source.is_dir() else ():
        if item.name in {'worker.lock', 'admission.lock', 'stop', 'status.txt', 'console'} or item.name.endswith('.db-shm'):
            continue
        if item == external or item.name.casefold() == '.codepost':
            continue
        _copy(item, target / item.name)
    if external.exists():
        _copy(external, audit.log_path(target).parent)
    if not (target / 'queue.db').exists():
        with closing(sqlite3.connect(target / 'queue.db')):
            pass
    for path in target.glob('*.db'):
        with closing(sqlite3.connect(path)) as db:
            if db.execute('PRAGMA integrity_check').fetchone() != ('ok',):
                raise ValueError('数据库完整性校验失败')
            if path.name == 'queue.db':
                _verify_attachments(db, target / 'attachments')
    # Upgrade and recover the staged copy only. Never point the profile to an
    # incompatible schema or let an interrupted delivery become eligible again.
    import post
    with closing(post.open_db(target / 'queue.db')) as db:
        if db.execute('PRAGMA integrity_check').fetchone()[0] != 'ok':
            raise ValueError('升级后的数据库完整性校验失败')


def _trim_copy(stage):
    """Compact a disposable, offline copy only. Never VACUUM the live file."""
    path = stage / 'queue.db'
    before = path.stat().st_size
    with closing(sqlite3.connect(path)) as db:
        # An implicit jobs.rowid is a foreign key throughout the application.
        identity = 'SELECT rowid AS id, account, owner, mid, rid, sid FROM jobs'
        db.execute('CREATE TEMP TABLE identities AS ' + identity)
        db.execute('CREATE TEMP TABLE positions AS SELECT * FROM cursor')
        with db:
            db.execute("""CREATE TEMP TABLE finished AS SELECT j.rowid AS id FROM jobs j
                JOIN archive a ON a.job=j.rowid
                WHERE j.state='已有答复' AND j.delivery='SMTP已接收'
                AND j.question IS NULL AND j.result IS NULL
                AND NOT EXISTS (SELECT 1 FROM claims WHERE job=j.rowid)
                AND NOT EXISTS (SELECT 1 FROM attachment_issues WHERE job=j.rowid)
                AND NOT EXISTS (SELECT 1 FROM exceptions WHERE job=j.rowid)
                AND NOT EXISTS (SELECT 1 FROM envelopes WHERE job=j.rowid AND waiting=1)""")
            db.execute("UPDATE archive SET question=?,answer=? WHERE job IN (SELECT id FROM finished)",
                       ('[正文已清理]', '[正文已清理]'))
            db.execute("UPDATE intake SET question=?,email_text=? WHERE job IN (SELECT id FROM finished)",
                       ('[正文已清理]', '[正文已清理]'))
        db.execute('VACUUM')
        for left, right in ((identity, 'SELECT * FROM identities'),
                            ('SELECT * FROM cursor', 'SELECT * FROM positions')):
            if any(db.execute(a + ' EXCEPT ' + b + ' LIMIT 1').fetchone()
                   for a,b in ((left,right),(right,left))):
                raise ValueError('任务编号或收信进度有变化，未切换')
        if db.execute('PRAGMA integrity_check').fetchall() != [('ok',)]:
            raise ValueError('数据库完整性校验失败')
    if audit.capacity(stage):
        raise ValueError('清理后主库仍达上限或目标盘空间不足，未切换。请核对数据量和目标盘余量。')
    if path.stat().st_size >= before:
        raise ValueError('没有可释放的主库空间，未切换。请核对是否有已成功投递的问答。')


def _verify_attachments(db, root):
    columns = {row[1] for row in db.execute('PRAGMA table_info(attachments)')}
    if not {'stored', 'size', 'sha256'} <= columns:
        return  # Earlier versions have no attachment manifest.
    for stored, size, sha in db.execute('SELECT DISTINCT stored, size, sha256 FROM attachments'):
        relative = Path(stored)
        if relative.anchor or '..' in relative.parts or not relative.name:
            raise ValueError('附件路径无效，请核对原目录')
        folder = root
        _safe(folder, directory=True)
        for part in relative.parts[:-1]:
            folder /= part
            _safe(folder, directory=True)
        path = folder / relative.name
        if not _safe(path) or path.stat().st_size != size or _digest(path) != sha:
            raise ValueError('附件缺失或校验失败，请核对原目录')


# Cleanup runs offline under the caller's worker.lock. Never accept a path
# supplied by state.json: all locations derive from a validated generation.
_GENERATION = re.compile(r'[0-9]{8}-[0-9]{6}-[0-9]{6}')
_SIDECARS = ('-journal', '-wal', '-shm')


def _safe(path, directory=False):
    try:
        info = path.lstat()
    except FileNotFoundError:
        return False
    if (getattr(info, 'st_file_attributes', 0) & 0x400 or
            not (stat.S_ISDIR(info.st_mode) if directory else
                 stat.S_ISREG(info.st_mode) and info.st_nlink == 1)):
        raise ValueError('清理路径含链接或非常规文件，请先核对')
    return True


def _check_files(path):
    for suffix in _SIDECARS:
        _safe(path.with_name(path.name + suffix))
    return _safe(path)


def _record(meta, generation, phase):
    out = tempfile.NamedTemporaryFile('w', encoding='utf8', dir=meta, delete=False)
    temp = Path(out.name)
    try:
        with out:
            json.dump(dict(generation=generation, phase=phase), out)
            out.flush()
            os.fsync(out.fileno())
        os.replace(temp, meta / 'state.json')
    finally:
        temp.unlink(missing_ok=True)


def _hide(meta):
    if os.name == 'nt':
        import ctypes
        kernel = ctypes.windll.kernel32
        flags = kernel.GetFileAttributesW(str(meta))
        if flags == -1 or not kernel.SetFileAttributesW(str(meta), flags | 2):
            raise ctypes.WinError()


def _discard(folder, name):
    if _safe(folder, directory=True):
        for suffix in ('', *_SIDECARS):
            path = folder / (name + suffix)
            if _safe(path):
                path.unlink()
        folder.rmdir()


def _finish(meta, generation, phase, *, restored=False):
    staging = meta / 'staging'
    if _safe(staging, directory=True):
        _discard(staging / generation, 'queue.db')
        if not any(staging.iterdir()):
            staging.rmdir()
    history = meta / 'generations'
    if _safe(history, directory=True):
        if phase == 'failed' and not restored:
            _discard(history / generation, 'before.db')
        else:
            older = sorted(p for p in history.iterdir()
                           if _GENERATION.fullmatch(p.name) and p.name != generation)
            for folder in older[:-1]:
                _discard(folder, 'before.db')
    _record(meta, generation, phase)


def _intact(path, *, snapshot=False):
    # A zero-length file also passes integrity_check. Never mistake it for a
    # queue, or a busy/unreadable database for a corrupt one.
    if not _check_files(path) or not path.stat().st_size:
        return False
    try:
        # A closed backup is self-contained. Even a read-only connection to a
        # WAL database would otherwise create fresh -wal/-shm files here.
        options = '?mode=ro&immutable=1' if snapshot else '?mode=ro'
        with closing(sqlite3.connect(path.as_uri() + options, uri=True)) as db:
            return (db.execute('PRAGMA integrity_check').fetchall() == [('ok',)] and
                    bool(db.execute('PRAGMA table_info(jobs)').fetchall()))
    except sqlite3.DatabaseError as exc:
        if getattr(exc, 'sqlite_errorcode', 0) & 255 in (sqlite3.SQLITE_CORRUPT, sqlite3.SQLITE_NOTADB):
            return False
        raise


def _restore(meta, generation, live):
    history, staging = meta / 'generations', meta / 'staging'
    before = history / generation / 'before.db'
    if (not _safe(history, directory=True) or not _safe(before.parent, directory=True)
            or any(os.path.lexists(str(before) + s) for s in _SIDECARS)
            or not _intact(before, snapshot=True)):
        raise ValueError('清理前的主库副本缺失或损坏，请先核对')
    if not _safe(staging, directory=True):
        staging.mkdir()
    stage = staging / generation
    _discard(stage, 'queue.db')
    stage.mkdir()
    candidate = stage / 'queue.db'
    _copy(before, candidate)
    for suffix in _SIDECARS:
        live.with_name(live.name + suffix).unlink(missing_ok=True)
    os.replace(candidate, live)


def cleanup_state(root):
    meta = root / '.codepost'
    if not _safe(meta, directory=True) or not _safe(meta / 'state.json'):
        return None
    data = json.loads((meta / 'state.json').read_text(encoding='utf8'))
    if (not isinstance(data, dict) or not isinstance(data.get('generation'), str)
            or not _GENERATION.fullmatch(data['generation'])):
        raise ValueError('主库清理记录无效，请先核对')
    if data.get('phase') not in ('staging', 'swapping', 'done', 'failed'):
        raise ValueError('主库清理阶段不明，请先核对')
    return data


def recover_cleanup(root):
    data = cleanup_state(root)
    if data is None:
        return
    meta = root / '.codepost'
    generation, phase = data['generation'], data['phase']
    if phase == 'staging':
        _finish(meta, generation, 'failed')
    elif phase == 'swapping':
        live = root / 'queue.db'
        if _intact(live):
            _finish(meta, generation, 'done')
        else:
            _restore(meta, generation, live)
            _finish(meta, generation, 'failed', restored=True)


def cleanup_in_place(root):
    recover_cleanup(root)
    live, meta = root / 'queue.db', root / '.codepost'
    if not _check_files(live):
        raise ValueError('原目录缺少主库，请先核对')
    meta.mkdir(mode=0o700, exist_ok=True)
    _hide(meta)
    history, staging = meta / 'generations', meta / 'staging'
    for folder in (history, staging):
        if not _safe(folder, directory=True):
            folder.mkdir()
    generation = datetime.now().strftime('%Y%m%d-%H%M%S-%f')
    stage = staging / generation
    before = history / generation / 'before.db'
    if os.path.lexists(stage) or os.path.lexists(before.parent):
        raise ValueError('清理代次已存在，请重试')
    _record(meta, generation, 'staging')
    try:
        stage.mkdir()
        before.parent.mkdir()
        # sqlite3.backup retries BUSY indefinitely, even past connect timeout.
        def stop_if_busy(status, remaining, total):
            if status in (sqlite3.SQLITE_BUSY, sqlite3.SQLITE_LOCKED):
                raise ValueError('主库正在使用，请稍后重试')

        with (closing(sqlite3.connect(live.as_uri() + '?mode=ro', uri=True, timeout=0)) as source,
              closing(sqlite3.connect(before)) as backup):
            source.backup(backup, progress=stop_if_busy)
            if backup.execute('PRAGMA integrity_check').fetchall() != [('ok',)]:
                raise ValueError('数据库完整性校验失败')
        candidate = stage / 'queue.db'
        _copy(before, candidate)
        _trim_copy(stage)
        with closing(sqlite3.connect(candidate)) as db:
            _verify_attachments(db, root / 'attachments')
        # A stale WAL must never be replayed onto the compacted database.
        # Let SQLite checkpoint and remove sidecars; refuse a busy database.
        with closing(sqlite3.connect(live.as_uri() + '?mode=rw', uri=True)) as db:
            if db.execute('PRAGMA wal_checkpoint(TRUNCATE)').fetchone()[0]:
                raise ValueError('主库正在使用，请稍后重试')
        if any(os.path.lexists(str(path) + suffix) for path in (live, candidate) for suffix in _SIDECARS):
            raise ValueError('主库仍有未合并的日志，请稍后重试')
        _record(meta, generation, 'swapping')
        os.replace(candidate, live)
    except Exception:
        _finish(meta, generation, 'failed')
        raise
    _finish(meta, generation, 'done')
