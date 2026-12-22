"""Offline data copies. Callers hold the source worker lock until publication."""
import hashlib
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
def staged_copy(source, target, *, trim=False):
    if any(target.iterdir()) or any(os.path.lexists(p) for p in (audit.log_path(target).parent, audit.console_dir(target))):
        raise ValueError('请选择空目录，不覆盖或合并已有数据')
    # Never publish partially verified files. Roll back only entries we installed.
    installed = []
    try:
        with tempfile.TemporaryDirectory(dir=target) as temp:
            stage = Path(temp) / 'payload'
            stage.mkdir()
            _copy_data(source, stage)
            if trim:
                _trim_copy(stage)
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
        if item == external:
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
        path = (root / stored).resolve()
        if (root not in path.parents or not path.is_file() or path.stat().st_size != size
                or _digest(path) != sha):
            raise ValueError('附件缺失或校验失败，请核对原目录')
