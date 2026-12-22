"""Authenticated console commands. Keep mailbox credentials on the desktop."""
from contextlib import closing
import json
import secrets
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
