"""Authenticated console commands. Keep mailbox credentials on the desktop."""
from contextlib import closing
import json
import secrets
import re
import os
from threading import Event, Lock

import post
from diagnostics import is_diagnostic
import audit
import desk


class Console:
    def __init__(self, folder):
        self.folder = folder
        self.lock = Lock()
        self.reading = Lock()
        self.viewer = None
        self.closed = Event()
        self.tickets = {}

    def attachment(self, number):
        import scheduler
        if type(number) is not int or not 0 < number < 2**63:
            raise ValueError()
        with closing(scheduler.connect(self.folder)) as db:
            row = db.execute('SELECT stored FROM attachments WHERE id=?', (number,)).fetchone()
        if not row:
            raise ValueError()
        root = self.folder.resolve() / 'attachments'
        path = (root / row[0]).resolve()
        if root not in path.parents or not path.is_file():
            raise ValueError()
        return path

    def dispatch(self, action, data):
        if self.closed.is_set():
            raise RuntimeError()
        folder = self.folder
        if action in ('resolution', 'recover'):
            import scheduler
            iid = data.get('intake')
            if type(iid) is not int or not 0 < iid < 2**63:
                raise ValueError()
            with closing(scheduler.connect(folder)) as db, db:
                db.execute('BEGIN IMMEDIATE')
                if not db.execute('SELECT 1 FROM intake WHERE id=?', (iid,)).fetchone():
                    raise ValueError()
                if action == 'resolution':
                    return self.resolve(db, iid, data)
                return self.recover(db, iid, data)
        if action == 'facts':
            if data:
                raise ValueError()
            if not self.reading.acquire(blocking=False):
                return {'error': '正在读取流水，请稍后刷新。'}
            try:
                return audit._render(folder, audit.console_dir(folder), full=True, viewer=self.viewer, live=True)
            finally:
                self.reading.release()
        if action in ('scan', 'enqueue'):
            if not self.lock.acquire(blocking=False):
                raise ValueError()
            try:
                return self.mail(action, data)
            finally:
                self.lock.release()
        if action in ('folder', 'log'):
            if action == 'folder':
                path = self.attachment(data.get('id')).parent
            else:
                kind = data.get('kind')
                if kind not in ('task','system'):
                    raise ValueError()
                path = audit.log_path(folder,kind)
                if path.is_symlink() or not path.is_file():
                    raise ValueError()
            os.startfile(path.resolve())
            return {'ok':True}
        if action == 'export':
            return audit.export_logs(folder, data)
        if action == 'cancel':
            import scheduler
            if data.get('confirmed') is not True or not str(data.get('id')).isdecimal():
                raise ValueError()
            return {'ok': bool(scheduler.cancel(folder, int(data['id'])))}
        if action == 'status':
            import scheduler
            c = desk.load(folder / 'settings.json') if (folder / 'settings.json').exists() else {}
            return scheduler.status(folder, c)
        raise ValueError()

    def recover(self, db, iid, data):
        action = data.get('action')
        if data.get('confirmed') is not True or action not in ('resend', 'fresh', 'retry'):
            raise ValueError()
        row = db.execute("""SELECT i.disposition,i.reply,i.job,j.state,j.delivery,j.owner,j.account,
            j.subject,j.sid,j.parent,j.result IS NOT NULL AS ready
            FROM intake i LEFT JOIN jobs j ON j.rowid=i.job AND j.account=i.account
            AND j.mid=i.mid AND j.owner=i.owner WHERE i.id=?""", (iid,)).fetchone()
        state, delivery, job = row['state'], row['delivery'], row['job']
        if delivery == '投递未知' or row['reply'] == '未知':
            return {'error': '投递未知，请先核对 SMTP 记录及收件人反馈，不自动重发。'}
        if state == '处理未知':
            return {'error': '执行结果未知，请先核对会话和产物，避免重复操作。'}
        if state == '安全拦截' or row['disposition'] != '已建任务':
            return {'error': '安全拦截或未建任务，不允许从控制台重新执行或投递。'}
        if (action != 'resend' or delivery != '投递失败' or not row['ready'] or
                state not in ('已有答复', '处理失败', '等待口令', '未提交')):
            # The archive is not the original MIME message: no trustworthy
            # References, complete attachments or one-time password to re-admit.
            if state == '等待口令':
                return {'error': '请用原邮箱回复最新补口令提示；不要在控制台输入口令。'}
            if state == '处理失败':
                return {'error': '先核对会话和产物，确认无重复风险后由原邮箱重新发信。'}
            if state == '未提交' or (state == '已有答复' and not row['sid']):
                return {'error': '归档无法还原原始引用、附件及单次口令。请核对提示，使用原邮箱新建邮件，保留主题标记并补全正文和原附件。'}
            return {'error': '只支持明确投递失败且保留结果的任务，请核对当前状态，不重复执行。'}

        if state == '等待口令' and not db.execute(
                'SELECT 1 FROM envelopes WHERE job=? AND waiting=1 AND consumed=0', (job,)).fetchone():
            return {'error': '补口令提示已响应或记录不完整，请核对最新流水。'}
        c = desk.load(self.folder / 'settings.json')
        post.validate(c)
        if (row['account'] != c['account'] or row['owner'] not in c['allow'] or
                c['key'] not in (row['subject'] or '')):
            return {'error': '当前账号、发件人授权或主题标记不匹配，未重投。'}
        if state == '已有答复' and row['sid'] and row['parent']:
            sid, _, _ = post.resolve_parent(db, c, row['owner'], row['parent'], row['subject'])
            if sid != row['sid']:
                return {'error': '会话关联或跨邮箱授权已变化，未重投。'}
        if db.execute('SELECT 1 FROM claims WHERE job=?', (job,)).fetchone():
            return {'error': '任务仍被占用，请稍后核对投递状态。'}
        # post.retry commits the existing IMMEDIATE transaction. Its guarded
        # transition and the audit entry must become visible together.
        db.execute('INSERT INTO intake_events(intake,stamp,stage,detail) VALUES(?,?,?,?)',
                   (iid, post.stamp_now(), '人工恢复', f'任务 #{job} · 请求重投已有结果'))
        if not post.retry(db, c, job):
            return {'error': '状态或授权已变化，未重投。'}
        return {'ok': True}

    @staticmethod
    def resolve(db, iid, data):
        statuses = {'resolved': '已处理', 'deferred': '暂不处理', 'open': '恢复待处理'}
        status, note = data.get('status'), data.get('note')
        if (not isinstance(status, str) or status not in statuses or not isinstance(note, str)
                or len(note) > 1000 or re.search(r'[\x00-\x08\x0b\x0c\x0e-\x1f\ud800-\udfff]', note)
                or re.search(r'(?i)(?:密码|口令|授权码|令牌|password|token|secret|api[_-]?key)\s*(?:[:：=]|为|是)|Bearer\s+\S+', note)):
            raise ValueError()
        db.execute('CREATE TABLE IF NOT EXISTS resolutions(intake INTEGER PRIMARY KEY,status TEXT,note TEXT)')
        updated = db.execute('''INSERT INTO resolutions VALUES(?,?,?) ON CONFLICT(intake) DO UPDATE
            SET status=excluded.status,note=excluded.note
            WHERE status<>excluded.status OR note<>excluded.note''', (iid, status, note))
        if updated.rowcount:
            post.intake_note(db, iid, '人工处置', statuses[status] + (' · 有备注' if note else ''))
        return {'ok': True}

    def emit(self, area, text, level='INFO'):
        audit.log(self.folder, area, text, level)

    def mail(self, action, data):
        if action == 'enqueue':
            ids = data.get('selected')
            if (not isinstance(ids, list) or not 1 <= len(ids) <= 30 or
                    any(not isinstance(i, str) or i not in self.tickets for i in ids) or len(set(ids)) != len(ids)):
                raise ValueError()
            selected = sorted(self.tickets[i] for i in ids)
            if audit.capacity(self.folder):
                raise RuntimeError()
        c = desk.load(self.folder / 'settings.json')
        pw = desk.credential(c['account'])
        if not pw:
            raise ValueError()
        self.emit('IMAP', '手动扫描收件箱' if action == 'scan' else f'手动收取所选 {len(ids)} 封')
        import scheduler
        with closing(scheduler.connect(self.folder)) as db, post.inbox(c, pw) as box:
            # Fresh desktop installs can have an empty DB. open_db also performs
            # crash recovery, so never run it on a live worker's connection.
            if not db.execute("SELECT 1 FROM sqlite_master WHERE name='claims'").fetchone():
                lock = desk.lock_open(self.folder)
                if lock is None:
                    raise RuntimeError()
                try:
                    with closing(post.open_db(self.folder / 'queue.db')):
                        pass
                finally:
                    desk.lock_close(lock)
            validity, _ = post.mailbox_ids(box, defer_search=True)
            key = json.dumps([c['account'], c['imap'], validity])
            if action == 'scan':
                return self.scan(db, c, box, key, data.get('before', 4294967296))
            if any(saved != key for _, saved, _ in selected):
                raise ValueError()
            accepted = 0
            for uid, _, expected in selected:
                if self.closed.is_set():
                    raise RuntimeError()
                iid = post.receive_uid(db, c, pw, box, key, str(uid).encode(), self.emit,
                                       lambda text: self.emit('IMAP', text), expected)
                accepted += int(bool(iid))
            self.emit('IMAP', f'手动收取完成 · 新增流水 {accepted} 条')
            return {'accepted': accepted}

    def scan(self, db, c, box, key, before):
        if type(before) is not int or not 0 < before <= 4294967296:
            raise ValueError()
        status, rows = box.uid('SEARCH', None, 'ALL')
        if status != 'OK':
            raise RuntimeError()
        uids = sorted((int(u) for u in rows[0].split() if 0 < int(u) < before), reverse=True)
        items, tickets, seen = [], {}, set()
        for uid in uids[:30]:
            if self.closed.is_set():
                raise RuntimeError()
            header = post.fetch_headers(box, str(uid).encode())
            if not header or is_diagnostic(header):
                continue
            owner = post.admit(header, c)
            mid = post._message_id(header)
            if not owner or db.execute('SELECT 1 FROM intake WHERE account=? AND owner=? AND mid=?',
                                       (c['account'], owner, mid)).fetchone():
                continue
            if db.execute('SELECT 1 FROM jobs WHERE account=? AND (rid=? OR (owner=? AND mid=?))',
                          (c['account'], mid, owner, mid)).fetchone():
                continue
            if (owner, mid) in seen:
                continue
            if owner == c['account']:
                parent, _ = post._reply_reference(db, owner, owner, header, str(header['Subject']), lambda *args: None)
                if parent and not db.execute('SELECT 1 FROM jobs WHERE account=? AND rid=?', (owner, parent)).fetchone():
                    continue
            seen.add((owner, mid))
            ticket = secrets.token_urlsafe(24)
            tickets[ticket] = uid, key, (owner, mid)
            items.append(dict(uid=uid, ticket=ticket, sender=owner, subject=post.brief(header['Subject'], 140)))
        self.tickets = tickets
        self.emit('IMAP', f'手动扫描完成 · 可选 {len(items)} 封')
        return {'items': items, 'before': uids[29] if len(uids) > 30 else None}
