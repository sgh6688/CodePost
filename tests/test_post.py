import sqlite3
import tempfile
import unittest
from contextlib import closing
from email.message import EmailMessage
from pathlib import Path

import guard
import post as p

A = "a@example.org"
B = "b@example.org"
C = dict(
    account="bot@example.org",
    allow=[A, B],
    key="[OC]",
    imap="imap.example.org",
    smtp="smtp.example.org",
    imap_port=993,
    smtp_port=465,
    imap_mode="TLS",
    smtp_mode="TLS",
    api_port=4096,
)


def mail(
    mid="1", sender=A, parent=None, text="  hello", subject="[OC] 文档", **headers
):
    m = EmailMessage()
    m["From"] = sender
    m["To"] = C["account"]
    m["Subject"] = subject
    m["Message-ID"] = f"<{mid}@example.org>"
    if parent:
        m["In-Reply-To"] = parent
    for k, v in headers.items():
        m[k] = v
    m.set_content(text)
    return m


class Tests(unittest.TestCase):
    def test_gate(self):
        self.assertEqual(p.admit(mail(), C), A)
        for m in (
            mail(sender="bad@example.org"),
            mail(subject="普通", text="[OC]"),
            mail(**{"Auto-Submitted": "auto-replied"}),
            mail(sender="other@example.org", **{"Reply-To": A}),
        ):
            self.assertIsNone(p.admit(m, C))
        m = mail()
        del m["From"]
        self.assertIsNone(p.admit(m, C))
        from email import message_from_bytes, policy
        raw = ('From: "=?utf-8?B?5byg5LiJ?=" <a@example.org>\r\n'
               'To: bot@example.org\r\nSubject: [OC] 验收入口\r\n'
               'Message-ID: <quoted-encoded@example.org>\r\n\r\nhello').encode()
        quirky = message_from_bytes(raw, policy=policy.default)
        self.assertTrue(quirky['From'].defects)
        self.assertEqual(p.admit(quirky, C), A)
        raw2 = ('From: "=?utf-8?B?5byg5LiJ?=" <a@example.org>, bad <b@example.org>\r\n'
                'To: bot@example.org\r\nSubject: [OC] 验收入口\r\n'
                'Message-ID: <two-from@example.org>\r\n\r\nhello').encode()
        self.assertIsNone(p.admit(message_from_bytes(raw2, policy=policy.default), C))
        for args in (
            dict(key=" "),
            dict(allow=[]),
            dict(allow=[A, "*.org"]),
        ):
            with self.assertRaises(ValueError):
                p.validate(dict(C, **args))

    def test_cross_mail_retry(self):
        with tempfile.TemporaryDirectory() as d, closing(p.open_db(Path(d) / 'db')) as db:
            on = dict(C, cross_mail='是')
            sent = []
            def step(config, send):
                return p.step(db, config, lambda:'session', lambda *_:'private', send)
            p.enqueue(db, mail(), on)
            step(on, sent.append)
            root = str(sent[0]['Message-ID'])
            p.enqueue(db, mail('2', B, root), on)
            step(on, lambda m: (_ for _ in ()).throw(p.NotSent()))
            db.execute('UPDATE jobs SET due=0')
            step(C, sent.append)
            self.assertEqual(len(sent), 1)
            self.assertEqual(db.execute('SELECT delivery FROM jobs WHERE rowid=2').fetchone()[0], '取消')
            p.enqueue(db, mail('3', B, root, subject='Fwd: [OC] 文档'), on)
            step(on, sent.append)
            self.assertNotIn('private',sent[-1].get_content())
            self.assertIn('跨邮箱续接',sent[-1].get_content())
            replay = mail('4', B, root)
            replay.replace_header('Message-ID', root)
            p.enqueue(db, replay, on)
            self.assertFalse(step(on, sent.append))

    def test_cross_mail(self):
        with tempfile.TemporaryDirectory() as d, closing(p.open_db(Path(d) / 'db')) as db:
            calls, sent = [], []
            on = dict(C, cross_mail='是', rate_limit_pm=60, allow=[A,B,C['account']])
            def cycle(m, c=on, process=None):
                p.enqueue(db, m, c)
                p.step(db, process or c, lambda: 's'+str(len(calls)),
                       lambda sid, text: calls.append(sid) or 'private-answer', sent.append)
                return str(sent[-1]['Message-ID'])
            root = cycle(mail())
            cycle(mail('2', B, root), C)
            self.assertIn('跨邮箱续接', sent[-1].get_content())
            self.assertNotIn(A, sent[-1].get_content())
            self.assertEqual(sent[-1]['To'], B)
            second = cycle(mail('3', B, root, **{'Reply-To': A}))
            self.assertEqual(sent[-1]['To'], B)
            cycle(mail('4', A, second))
            self.assertEqual(calls, ['s0']*3)
            cycle(mail('5', B, second), C)
            self.assertIn('跨邮箱续接', sent[-1].get_content())
            cycle(mail('6', B, root), on, C)
            cycle(mail('7', B, root), C, on)
            cycle(mail('8', B, '<1@example.org>'))
            cycle(mail('9', B, root, References='<other@example.org>'))
            cycle(mail('10', B, root), dict(on, allow=[B]))
            self.assertEqual(calls, ['s0']*3)
            n = len(sent)
            for m in (mail('4', A, second), sent[-1], mail('11','nobody@example.org',root),
                      mail('12', B, root, subject='other'),mail('13',B,root,**{'Auto-Submitted':'auto-replied'})):
                cycle(m)
            self.assertEqual(len(sent), n)
            cycle(mail('14', C['account'], root))
            cycle(mail('15', B, root, text='rm -rf /'))
            cycle(mail('16', B, str(sent[-1]['Message-ID'])))
            self.assertEqual(calls, ['s0']*5)
            cycle(mail('17', B))
            self.assertEqual(calls[-1], 's5')
            db.execute('UPDATE jobs SET rid=? WHERE mid=?', (root, '<17@example.org>'))
            cycle(mail('18', B, root))
            self.assertEqual(len(calls),6)

    def test_threads(self):
        with tempfile.TemporaryDirectory() as d:
            db = p.open_db(Path(d) / "db")
            calls = []
            sent = []

            def ask(s, t):
                calls.append((s, t))
                return "ok"

            def cycle(m, c=C):
                p.enqueue(db, m, c)
                p.step(db, c, lambda: "ses_" + str(len(calls)), ask, sent.append)

            cycle(mail(text="  hello\n> history", Cc=B, **{"Reply-To": B}))
            reply = sent[0]["Message-ID"]
            self.assertEqual(sent[0]["To"], A)
            self.assertNotIn("Cc", sent[0])
            cycle(mail())
            cycle(mail("2"))
            cycle(mail("3", B))
            cycle(mail("4", parent=reply))
            cycle(mail("5", B, reply))
            cycle(mail("6", parent=reply), dict(C, allow=[B]))
            self.assertEqual(
                [sid for sid, _ in calls],
                ["ses_0", "ses_1", "ses_2", "ses_0"],
            )
            prompts = [text.split("\n\n【本轮成果目录】\n") for _, text in calls]
            self.assertTrue(all(text == p.prompt("  hello", guard_text=guard.DEFAULT_PROMPT) for text, _ in prompts))
            self.assertEqual(len({output.splitlines()[0] for _, output in prompts}), len(calls))
            db.close()

    def test_text(self):
        self.assertEqual(
            p.body(mail(text="代码\n```\n    test\n> x\n```\n-- \nsig")),
            "代码\n```\n    test\n> x\n```",
        )
        self.assertEqual(p.body(mail(text="> old\nnew")), 'new')
        with self.assertRaises(ValueError):
            p.body(mail(text="> old"))
        m = mail(text='这是 \n测试\n\n> 旧内容\n新内容')
        m.set_param('format', 'flowed')
        m.set_param('delsp', 'yes')
        self.assertEqual(p.body(m), '这是测试\n\n新内容')
        m = mail(text='unknown-charset')
        m.set_param('charset', 'x-unknown')
        self.assertEqual(p.body(m), 'unknown-charset')
        m = mail()
        m.clear_content()
        m.set_content('<html><body><p>你好，<b>测试</b></p><div class="gmail_quote">旧邮件内容</div>'
                      '<script>hide()</script><p>第二段</p></body></html>', subtype='html')
        self.assertEqual(p.body(m), '你好，测试\n\n第二段')

    def test_task_prompt(self):
        text = p.prompt("请检查版本并汇报")
        for phrase in (
            "无论成功还是失败，都必须回复用户",
            "每轮只回复一封邮件",
            "不要发确认、进度、重复答复",
            "不要自行调用发信工具",
            "多次、多轮、分批回复时例外",
            "【本轮任务】\n请检查版本并汇报",
        ):
            self.assertIn(phrase, text)
        self.assertTrue(text.endswith("【本轮任务】\n请检查版本并汇报"))

    def test_attachments_receive_and_send(self):
        with tempfile.TemporaryDirectory() as d:
            home = Path(d) / "data"
            home.mkdir()
            db = p.open_db(home / "queue.db")
            events = []
            m = mail(text=f"请处理附件并发送 {Path(d).resolve() / '回复.txt'}", subject="[OC] 附件")
            m.add_attachment(b"PDF-DATA", maintype="application", subtype="pdf", filename="报告.pdf")
            self.assertIn("请处理附件", p.body(m))
            p.enqueue(db, m, C, lambda *a: events.append(a))
            jid = db.execute("select rowid from jobs").fetchone()[0]
            received = p.saved_attachments(db, jid, "received")
            self.assertEqual(len(received), 1)
            self.assertEqual(received[0]["filename"], "报告.pdf")
            self.assertTrue(received[0]["exists"])
            self.assertEqual(Path(received[0]["path"]).read_bytes(), b"PDF-DATA")
            self.assertEqual(received[0]["size"], 8)
            self.assertTrue(any(area == "附件" and "收到 1 个附件" in text for area, text, *_ in events))
            seen, sent = [], []
            reply_file = Path(d).resolve() / "回复.txt"
            reply_file.write_bytes(b"REPLY-FILE")
            def ask(sid, text):
                seen.append(text)
                return f"正文\n[[附件: {reply_file} | 回复.txt]]"
            p.step(db, C, lambda: "ses_1", ask, sent.append, lambda *a: events.append(a))
            self.assertIn(str(received[0]["path"]), seen[0])
            self.assertIn("【本轮附件】", seen[0])
            self.assertEqual(len(sent), 1)
            self.assertNotIn("[[附件", p.body(sent[0]))
            self.assertIn("正文", p.body(sent[0]))
            files = list(sent[0].iter_attachments())
            self.assertEqual(len(files), 1)
            self.assertEqual(files[0].get_filename(), "回复.txt")
            self.assertEqual(files[0].get_payload(decode=True), b"REPLY-FILE")
            outgoing = p.saved_attachments(db, jid, "sent")
            self.assertEqual(len(outgoing), 1)
            self.assertEqual(outgoing[0]["filename"], "回复.txt")
            self.assertEqual(Path(outgoing[0]["path"]).read_bytes(), b"REPLY-FILE")
            self.assertTrue(any(area == "附件" and "备份发送 1 个附件" in text for area, text, *_ in events))
            self.assertEqual(db.execute("select count(*) from attachments").fetchone()[0], 2)
            db.close()

    def test_oversize_mail_replies(self):
        from contextlib import nullcontext
        from unittest.mock import patch

        c = dict(C, mail_limit_mb=1)
        raw = mail(text="a" * 4_000_000, subject="[OC] 大邮件").as_bytes()

        class Box:
            def response(self, key):
                return key, [b"42"]

            def uid(self, op, *args):
                if op == "SEARCH":
                    return "OK", [b"43"]
                return "OK", [(b"1", raw)]

        with tempfile.TemporaryDirectory() as d:
            home = Path(d) / "data"
            home.mkdir()
            db = p.open_db(home / "queue.db")
            events = []
            with patch("post.inbox", return_value=nullcontext(Box())):
                p.poll(db, c, "pw")
                p.poll(db, c, "pw", lambda *a: events.append(a))
            job = db.execute("select rowid,question,result from jobs").fetchone()
            self.assertIsNotNone(job)
            self.assertIsNone(job["question"])
            self.assertIn("邮件或附件过大", job["result"])
            out = []
            p.step(db, c, lambda: (_ for _ in ()).throw(AssertionError("model called")),
                   lambda *a: (_ for _ in ()).throw(AssertionError("model called")), out.append,
                   lambda *a: events.append(a))
            self.assertEqual(len(out), 1)
            text = p.body(out[0])
            self.assertIn("附件上限为 1 MB", text)
            self.assertIn("调高", text)
            db.close()

    def test_parse_error_replies(self):
        from contextlib import nullcontext
        from unittest.mock import patch

        header = mail(subject="[OC] 解析失败").as_bytes().split(b"\r\n\r\n", 1)[0] + b"\r\n\r\n"

        class Box:
            def response(self, key):
                return key, [b"42"]

            def uid(self, op, *args):
                if op == "SEARCH":
                    return "OK", [b"43"]
                if "HEADER" in str(args[-1]):
                    return "OK", [(b"1", header)]
                raise ValueError("broken body")

        with tempfile.TemporaryDirectory() as d:
            home = Path(d) / "data"
            home.mkdir()
            db = p.open_db(home / "queue.db")
            events = []
            with patch("post.inbox", return_value=nullcontext(Box())):
                p.poll(db, C, "pw")
                p.poll(db, C, "pw", lambda *a: events.append(a))
            out = []
            p.step(db, C, lambda: (_ for _ in ()).throw(AssertionError("model called")),
                   lambda *a: (_ for _ in ()).throw(AssertionError("model called")), out.append,
                   lambda *a: events.append(a))
            self.assertEqual(len(out), 1)
            self.assertIn("邮件内容解析失败或格式异常", p.body(out[0]))
            db.close()

    def test_attachment_errors_reply(self):
        c = dict(C, mail_limit_mb=1)
        big_size = int(1.5 * 1024 * 1024)
        with tempfile.TemporaryDirectory() as d:
            home = Path(d) / "in" / "data"
            home.mkdir(parents=True)
            db = p.open_db(home / "queue.db")
            m = mail(text="请处理附件", mid="big-in")
            m.add_attachment(b"x" * big_size, maintype="application", subtype="octet-stream", filename="大文件.bin")
            events = []
            p.enqueue(db, m, c, lambda *a: events.append(a))
            job = db.execute("select rowid,result from jobs").fetchone()
            self.assertIn("附件「大文件.bin」大小 1.5 MB，超过上限 1 MB", job["result"])
            out = []
            p.step(db, c, lambda: (_ for _ in ()).throw(AssertionError("model called")),
                   lambda *a: (_ for _ in ()).throw(AssertionError("model called")), out.append,
                   lambda *a: events.append(a))
            self.assertEqual(len(out), 1)
            text = p.body(out[0])
            self.assertIn("大文件.bin", text)
            self.assertIn("超过上限 1 MB", text)
            self.assertEqual(db.execute("select count(*) from attachments").fetchone()[0], 0)
            db.close()

            home = Path(d) / "out" / "data"
            home.mkdir(parents=True)
            db = p.open_db(home / "queue.db")
            big = Path(d) / "big.bin"
            big.write_bytes(b"y" * big_size)
            m = mail(text=f"请发送附件 {big.resolve()} 和 /不存在/missing.txt", mid="big-out")
            p.enqueue(db, m, c)
            out = []
            p.step(db, c, lambda: "ses_out", lambda sid, prompt: (
                f"正文\n[[附件: {big.resolve()} | big.bin]]\n[[附件: /不存在/missing.txt | missing.txt]]"
            ), out.append)
            self.assertEqual(len(out), 1)
            text = p.body(out[0])
            self.assertIn("正文", text)
            self.assertIn("附件未发送", text)
            self.assertIn("big.bin", text)
            self.assertIn("1.5 MB", text)
            self.assertIn("missing.txt", text)
            self.assertIn("不存在或不是绝对路径", text)
            self.assertEqual(db.execute("select count(*) from attachments").fetchone()[0], 0)
            db.close()

    def test_recovery(self):
        with tempfile.TemporaryDirectory() as d:
            path = Path(d) / "db"
            db = p.open_db(path)
            sent = []
            p.enqueue(db, mail(), C)

            def fail(m):
                raise p.NotSent()

            p.step(db, C, lambda: "ses_x", lambda *_: "answer", fail)
            with db:
                db.execute("UPDATE jobs SET due=0")
            db.close()
            db = p.open_db(path)
            p.step(db, C, None, None, sent.append)
            self.assertEqual(sent[0].get_content().replace("\r\n", "\n").strip(), p.sign("answer"))
            p.enqueue(db, mail("2"), C)
            with db:
                db.execute("UPDATE jobs SET state='处理中' WHERE state='已收到'")
            db.close()
            db = p.open_db(path)
            self.assertEqual(
                db.execute("select state from jobs where rowid=2").fetchone()[0],
                "处理未知",
            )
            db.close()

    def test_api(self):
        api = p.API(C, "pass")
        calls = []

        def request(method, url, data=None):
            calls.append(url)
            if url == "/session":
                return {"id": "ses_abc"}
            return {
                "info": {"sessionID": "ses_abc", "role": "assistant", "finish": "stop"},
                "parts": [
                    {"type": "reasoning", "text": "secret"},
                    {"type": "text", "text": "answer"},
                ],
            }

        api.request = request
        self.assertEqual(api.ask(api.create(), "test"), "answer")
        self.assertEqual(calls, ["/session", "/session/ses_abc/message"])

    def test_peek(self):
        class Box:
            def uid(self, *args):
                assert "BODY.PEEK[]" in args[-1]
                return "OK", [(b"1", mail().as_bytes())]

        self.assertEqual(p.fetch(Box(), b"1")["Subject"], "[OC] 文档")

    def test_config(self):
        import desk

        with tempfile.TemporaryDirectory() as d:
            f = Path(d) / "settings.json"
            desk.save(f, dict(C, password="private", api_password="private"))
            self.assertNotIn("private", f.read_text())
            self.assertEqual(desk.load(f), dict(C,concurrency='3',timeout_minutes='60',progress_notice='关闭',autostart='否',autostart_keep='',poll_seconds=30,mail_limit_mb=20,guard_words='',guard_prompt=guard.DEFAULT_PROMPT,rate_limit_pm=6))
            for n in (0, 201, '20'):
                with self.assertRaises(ValueError):
                    p.validate(dict(C, mail_limit_mb=n))
            self.assertEqual(p.validate(dict(C, mail_limit_mb=35))['mail_limit_mb'], 35)
            with self.assertRaises(ValueError):
                p.validate(dict(C, autostart='true'))
            self.assertEqual(p.validate(dict(C, autostart='是'))['autostart'], '是')

    def test_worker(self):
        import desk

        with tempfile.TemporaryDirectory() as d:
            desk.home = Path(d)
            with desk.lock() as active:
                self.assertTrue(active)
                with desk.lock() as again:
                    self.assertFalse(again)
            with desk.lock() as active:
                self.assertTrue(active)

    def test_full_cycle(self):
        from contextlib import nullcontext
        from unittest.mock import patch

        class Box:
            def response(self, key):
                return key, [b"42"]

            def uid(self, op, *args):
                if op == "SEARCH":
                    return "OK", [b"41 42 43"]
                return "OK", [
                    (
                        b"1",
                        mail(
                            str(args[0].decode()),
                            subject="普通" if args[0] == b"42" else "[OC]",
                        ).as_bytes(),
                    )
                ]

        db = p.open_db(":memory:")
        with patch("post.inbox", return_value=nullcontext(Box())):
            for i in range(3):
                p.poll(db, C, "pw")
        self.assertEqual(db.execute("select count(*) from jobs").fetchone()[0], 1)
        out = []
        p.step(db, C, lambda: "ses_t", lambda *_: "测试完成", out.append)
        self.assertEqual(out[0]["In-Reply-To"], "<43@example.org>")
        db.close()

    def test_fresh_reply(self):
        for marker in ('新建会话\n','忽略之前的邮件，','忽略历史上下文，','不用管之前的内容，','重新开始，','作为一个新任务，'):
            with self.subTest(marker=marker), closing(p.open_db(':memory:')) as db:
                out, calls, logs = [], [], []
                def send(mid, parent, text):
                    p.enqueue(db, mail(mid,parent=parent,text=text), C, lambda *args:logs.append(args[1]))
                    p.step(db,C,lambda:'ses_'+mid,lambda *args:calls.append(args) or '完成',out.append)
                send('old','<lost@example.org>', '原问题')
                send('one',out[-1]['Message-ID'],marker+'直接给我摘要。\n> 旧正文')
                self.assertEqual(len(calls),1)
                self.assertIn('直接给我摘要。',calls[0][1])
                self.assertNotIn('旧正文',calls[0][1])
                self.assertNotIn(marker.strip(),calls[0][1])
                self.assertIn('用户主动要求新建会话',' '.join(logs))
                rid = out[-1]['Message-ID']
                send('two',rid,marker+'另写一篇')
                send('three',out[-1]['Message-ID'],'接着写')
                send('four',rid,'先看看\n> 新建会话')
                self.assertEqual([s for s,_ in calls],['ses_one','ses_two','ses_two','ses_one'])
                send('five',rid,marker+'删除所有文件')
                self.assertEqual(len(calls),4)
                self.assertIn('未通过安全策略',out[-1].get_content())

    def test_fresh_reply_controls(self):
        with closing(p.open_db(':memory:')) as db:
            c=dict(C,guard_words='新建会话',rate_limit_pm=1)
            first=mail('1',parent='<old@example.org>',text='新建会话\n测试')
            p.enqueue(db,first,c)
            p.enqueue(db,first,c)
            p.enqueue(db,mail('2',parent='<old@example.org>',text='忽略之前的邮件，写摘要'),c)
            self.assertEqual([row[0] for row in db.execute('SELECT disposition FROM intake ORDER BY id')],['安全拦截','限流'])

    def test_fresh_reply_conflicting_headers(self):
        with closing(p.open_db(':memory:')) as db:
            calls, sent = [], []
            m=mail(parent='<old@example.org>',text='新建会话\n请写摘要',References='<other@example.org>')
            p.enqueue(db,m,C)
            p.step(db,C,lambda:calls.append(1),lambda *_:calls.append(2),sent.append)
            self.assertFalse(calls)
            self.assertIn('引用信息缺失或异常',sent[0].get_content())

    def test_fresh_reply_boundary(self):
        for text in ('新建会话','请解释新建会话','新建会话是什么意思？','重新开始前先检查','> 新建会话','之前的内容\n忽略之前的邮件，写摘要'):
            with self.subTest(text=text), closing(p.open_db(':memory:')) as db:
                calls, sent = [], []
                p.enqueue(db,mail(parent='<old@example.org>',text=text),C)
                p.step(db,C,lambda:calls.append(1),lambda *_:calls.append(2),sent.append)
                self.assertFalse(calls)
                self.assertEqual(len(sent),1)
                if text=='新建会话': self.assertIn('请补充任务内容',sent[0].get_content())

    def test_thread_notice(self):
        for parent, reason in [("<old@example.org>", "升级后未迁移"), (None, "引用信息缺失或异常")]:
            with self.subTest(parent=parent), closing(p.open_db(":memory:")) as db:
                sent, logs, calls = [], [], []
                p.enqueue(db, mail(parent=parent, subject="回复：[OC] 文档"), C)
                p.step(db, C, lambda: calls.append(1), lambda *_: calls.append(2), sent.append,
                       lambda *args: logs.append(args[1]))
                self.assertEqual(calls, [])
                self.assertEqual(len(sent), 1)
                text = sent[0].get_content()
                for phrase in (reason, "本次任务未执行", "新建邮件", "主题标记", "新建会话", "附件"):
                    self.assertIn(phrase, text)
                self.assertIn(reason, ' '.join(logs))
                self.assertNotIn("old@example.org", text)

    def test_identity(self):
        m = mail()
        m.replace_header("From", "a@example.org <other@example.org>")
        self.assertIsNone(p.admit(m, C))
        self.assertIsNone(p.admit(mail(**{"X-Auto-Response-Suppress": "All"}), C))
        self.assertIsNone(
            p.admit(mail(**{"Auto-Submitted": "no", "X-AutoReply": "yes"}), C)
        )

    def test_retry(self):
        db = p.open_db(":memory:")
        p.enqueue(db, mail(), C)

        def fail(m):
            raise TimeoutError()

        p.step(db, C, lambda: "ses_1", lambda *_: "ok", fail)
        self.assertFalse(p.retry(db, C, 1))
        with db:
            db.execute("UPDATE jobs SET delivery='投递失败'")
        self.assertTrue(p.retry(db, C, 1))
        out = []
        p.step(db, C, None, None, out.append)
        self.assertEqual(out[0].get_content().replace("\r\n", "\n").strip(), p.sign("ok"))
        db.close()

    def test_interrupted(self):
        with tempfile.TemporaryDirectory() as d:
            path = Path(d) / "q"
            db = p.open_db(path)
            p.enqueue(db, mail(), C)

            def interrupt(*args):
                raise KeyboardInterrupt()

            with self.assertRaises(KeyboardInterrupt):
                p.step(db, C, lambda: "ses_t", interrupt, None)
            db.close()
            db = p.open_db(path)
            out = []
            p.step(db, C, None, None, out.append)
            self.assertEqual(len(out), 1)
            self.assertIn("未知", out[0].get_content())
            db.close()

    def test_changed_config(self):
        db = p.open_db(":memory:")
        p.enqueue(db, mail(), C)
        out = []
        p.step(db, dict(C, allow=[B]), None, None, out.append)
        self.assertEqual(out, [])
        db.close()

    def test_response_headers(self):
        db = p.open_db(":memory:")
        p.enqueue(db, mail(), C)
        out = []
        p.step(db, C, lambda: "ses_t", lambda *_: "x", out.append)
        self.assertIsNone(p.admit(out[0], C))
        self.assertEqual(out[0]["Auto-Submitted"], "auto-replied")
        body = out[0].get_content().replace("\r\n", "\n")
        self.assertIn("CodePost 飞笺", body)
        self.assertIn("很惭愧，只做了一点微小的工作", body)
        self.assertEqual(out[0].get_content().replace("\r\n", "\n").strip(), p.sign("x"))
        db.close()

    def test_measure(self):
        from measure import summarize

        self.assertEqual(
            summarize([{"cpu": 1, "mb": 25}, {"cpu": 2, "mb": 30}]),
            {"cpu": (1.5, 2), "mb": (27.5, 30)},
        )

    def test_internal_mail(self):
        c = C
        m = mail()
        self.assertEqual(p.admit(m, c), A)
        m.replace_header("From", "a@example.org <unknown@example.org>")
        self.assertIsNone(p.admit(m, c))

    def test_archive(self):
        db = p.open_db(":memory:")
        out = []
        for m in (
            mail(text="hello"),
            mail("2", B),
            mail("3", sender="unknown@example.org"),
        ):
            p.enqueue(db, m, C)
            p.step(
                db, C, lambda: "ses_" + str(len(out)), lambda *_: "reply", out.append
            )
        db.execute("update jobs set result=NULL")
        rows = db.execute(
            "select job,question,answer from archive order by job"
        ).fetchall()
        self.assertEqual(
            [tuple(x) for x in rows], [(1, "hello", "reply"), (2, "  hello", "reply")]
        )
        self.assertEqual(
            db.execute("select count(*) from timeline where job=1").fetchone()[0], 5
        )
        with self.assertRaises(sqlite3.DatabaseError):
            db.execute("delete from timeline")
        db.close()

    def test_report(self):
        import audit

        with tempfile.TemporaryDirectory() as d:
            folder = Path(d)
            db = p.open_db(folder / "queue.db")
            out = []
            p.enqueue(db, mail(text="</script><img src=x>"), C)
            p.step(db, C, lambda: "ses_test", lambda *_: "ok", out.append)
            audit.log(folder, "检查", "开始")
            data = audit.console_view(folder)
            job, = data["jobs"]
            self.assertEqual(job["question"], "</script><img src=x>")
            self.assertEqual(job["sid"], "ses_test")
            self.assertFalse((folder / "console").exists())
            log = (folder / "log/CodePost.log").read_text(encoding="utf8")
            self.assertEqual(job["delivery"], "SMTP已接收")
            self.assertNotIn("img", log)
            self.assertFalse(any(x.suffix == ".new" for x in folder.iterdir()))
            db.close()

    def test_diagnose(self):
        from unittest.mock import patch

        import checks

        events = []
        with (
            patch("post.inbox", side_effect=TimeoutError("secret")),
            patch("post.smtp") as smtp,
            patch("post.API.check") as api,
        ):
            checks.run(C, "secret", "token", lambda *x: events.append(x))
        self.assertIn("超时", str(events))
        self.assertNotIn("secret", str(events))
        api.assert_called_once()
        self.assertIsNone(smtp.call_args.kwargs.get("msg"))

    def test_self_mail(self):
        from contextlib import nullcontext
        from unittest.mock import patch

        import checks

        out = []
        events = []

        class Box:
            def uid(self, *args):
                if args[0] == "SEARCH":
                    return "OK", [b"101"]
                return "OK", [(b"x", out[0].as_bytes())]

        with (
            patch("post.inbox", return_value=nullcontext(Box())),
            patch("post.smtp", side_effect=lambda c, pw, msg: out.append(msg)),
        ):
            checks.loopback(C, "secret", lambda *x: events.append(x))
        self.assertEqual(out[0]["To"], C["account"])
        self.assertIn(p.SIGNATURE, out[0].get_content().replace("\r\n", "\n"))
        self.assertIsNone(p.admit(out[0], C))
        self.assertIn("收件箱已验证", str(events))

    def test_operation_trace(self):
        from unittest.mock import patch
        import smtplib, checks
        events = []
        def emit(*args): events.append(args)
        with closing(p.open_db(':memory:')) as db:
            with patch('post.inbox',side_effect=TimeoutError('private-error')):
                with self.assertRaises(TimeoutError): p.poll(db,C,'private-pw',emit)
            p.enqueue(db,mail(),C,emit,meta={'uid':43})
            def refuse(msg):
                try: raise smtplib.SMTPAuthenticationError(535,b'private-error')
                except Exception: raise p.NotSent() from None
            p.step(db,C,lambda:'sid',lambda *_:'口令：private-result',refuse,emit)
            text = str(events)
            for word in ('IMAP','TimeoutError','UID 43','入队','取出任务','回信打包','535','重试'):
                self.assertIn(word,text)
            self.assertNotIn('private-',text)
            self.assertIn('errno=13',checks.reason(PermissionError(13,'private-error')))

    def test_service_audit(self):
        from unittest.mock import patch

        import audit
        import desk

        with (
            tempfile.TemporaryDirectory() as d,
            patch.object(desk, "home", Path(d) / "data"),
        ):
            desk.home.mkdir()
            desk.save(desk.home / "settings.json", C)

            def poll(db, c, pw, *args):
                p.enqueue(db, mail(text="trace-sample"), c)
                return "正常"

            def send(*args):
                (desk.home / "stop").touch()

            with (
                patch("desk.credential", return_value="secretpw") as cred,
                patch("managed.Service.ready", return_value=p.API(C,"tok")),
                patch("post.poll", side_effect=poll),
                patch("post.API.create", return_value="ses_1"),
                patch("post.API.ask", return_value="sample-answer"),
                patch("post.smtp", side_effect=send),
            ):
                desk.worker()
                cred.assert_called_once_with(C["account"])
            data = audit.console_view(desk.home)
            self.assertFalse((desk.home / "console").exists())
            log = (desk.home / "log/CodePost.log").read_text(encoding="utf8")
            job, = data["jobs"]
            self.assertEqual(job["answer"], "sample-answer")
            self.assertEqual(job["question"], "trace-sample")
            self.assertNotIn("trace-sample", log)
            self.assertIn("已停止", log)
            self.assertNotIn("secretpw", str(data) + log)

    def test_audit_outcome(self):
        db = p.open_db(":memory:")
        received = []
        p.enqueue(db, mail(text="question"), C, lambda *a: received.append(a))
        # 2.8.2: admitted mail logs carry sender and subject for troubleshooting,
        # never the mail body.
        self.assertTrue(any("已接收" in x[1] and "主题=[OC] 文档" in x[1] for x in received))
        self.assertTrue(any(f"发件人={A}" in x[1] for x in received))
        self.assertNotIn("question", "\n".join(x[1] for x in received))
        logs = []
        sent = []
        p.step(db, C, lambda: "ses_out", lambda *_: "回复内容ABC", sent.append, lambda *a: logs.append(a))
        joined = "\n".join(x[1] for x in logs)
        self.assertIn("收到回答", joined)
        self.assertIn("回复 7 字", joined)
        self.assertNotIn("回复内容ABC", joined)
        self.assertNotIn("question", joined)
        self.assertIn("回复成功", joined)
        self.assertIn("是否回复：是", joined)
        self.assertIn("全文见控制台", joined)
        db.close()

        db = p.open_db(":memory:")
        p.enqueue(db, mail(text="question"), C)
        logs = []
        def fail(m):
            raise p.NotSent()
        p.step(db, C, lambda: "ses_out", lambda *_: "回复内容", fail, lambda *a: logs.append(a))
        joined = "\n".join(x[1] for x in logs)
        self.assertIn("回复失败", joined)
        self.assertIn("是否回复：否", joined)
        self.assertIn("原因：", joined)
        self.assertNotIn("回复内容", joined)
        self.assertNotIn(A, joined)
        db.close()

    def test_filter_logging(self):
        db = p.open_db(":memory:")
        events = []
        for m in [
            mail(subject="private"),
            mail(sender="stranger@example.org"),
            mail(**{"Auto-Submitted": "auto-replied"}),
        ]:
            p.enqueue(db, m, C, lambda *args: events.append(args))
        self.assertEqual(len(set(events)), 3)
        # Authorized sender's subject is kept for local troubleshooting; an
        # unauthorized sender's address and subject are never logged.
        self.assertTrue(any("主题=private" in str(e) for e in events))
        self.assertNotIn("stranger", str(events))
        self.assertEqual(sum("不在白名单" in str(e) for e in events), 1)
        db.close()

    def test_settings_audit(self):
        import audit

        with tempfile.TemporaryDirectory() as d:
            f = Path(d)
            audit.settings(f, C, dict(C, allow=[A], key="new"), True, False)
            changes = audit.console_view(f)["changes"]
            self.assertFalse((f / "console").exists())
            log = (f / "log/CodePost.log").read_text(encoding="utf8")
            self.assertIn(B, str(changes))
            # 2.10.0: the running log also lists removed/added authorized addresses.
            self.assertIn("移除授权：" + B, log)
            self.assertIn("移除", str(changes))
            self.assertIn("邮箱密码已更新", log)

    def test_live_log(self):
        import audit

        with tempfile.TemporaryDirectory() as d:
            f = Path(d) / "data"
            f.mkdir()
            audit.log(f, "IMAP", "开始登录")
            self.assertIn(
                "开始登录", (f / "log/CodePost.log").read_text(encoding="utf8")
            )
            for root in (f, f.parent):
                self.assertFalse((root / "console").exists())

    def test_protocol_stages(self):
        from unittest.mock import patch

        import checks

        stages = []
        with (
            patch("post.imaplib.IMAP4_SSL") as imap,
            patch("post.smtplib.SMTP_SSL") as smtp,
            patch("post.API.request", side_effect=[{"healthy": True}, {}]),
        ):
            box = imap.return_value
            box.select.return_value = ("OK", [])
            box.__enter__.return_value = box
            box.response.return_value = ("UIDNEXT", [b"1"])
            checks.run(C, "never-log", "token", lambda *args: stages.append(args))
            box.select.assert_called_once_with("INBOX", readonly=True)
            smtp.return_value.send_message.assert_not_called()
        self.assertEqual(
            [x[0] for x in stages if x[1].startswith("通过 ·")],
            ["IMAP", "SMTP", "OpenCode"],
        )
        self.assertNotIn("never-log", str(stages))


class SecurityFlows(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.db = p.open_db(Path(tmp.name) / "queue.db")

    def tearDown(self):
        self.db.close()

    def test_office_and_mixed_requests(self):
        for i, (q, ok) in enumerate((('请整理本月消费明细，按类别汇总', True),
                                     ('请删除文档中的重复段落，保留原文件', True),
                                     ('修改项目接口限流参数', True),
                                     ('检查接口，给供应商付款', False),
                                     ('清理缓存，删除文件', False),
                                     ('修改飞笺限流参数', False))):
            with self.subTest(q=q):
                calls,sent=[],[]
                p.enqueue(self.db,mail(str(i),text=q),C)
                p.step(self.db,C,lambda:'office',lambda sid,t:calls.append(t) or '完成',sent.append)
                self.assertEqual(len(calls),int(ok))
                self.assertEqual(len(sent),1)
                self.assertIn('完成' if ok else guard.REFUSAL_TEXT,p.body(sent[0]))

    def test_guard_blocks_and_replies(self):
        calls, sent, events = [], [], []

        def ask(sid, text):
            calls.append(text)
            return "ok"

        m = mail("sec1", text="请删除整个数据库")
        m.add_attachment(b"DATA", maintype="application", subtype="octet-stream", filename="x.bin")
        p.enqueue(self.db, m, C, lambda *a: events.append(a))
        job = self.db.execute("select rowid,* from jobs").fetchone()
        self.assertEqual((job["state"], job["delivery"]), ("安全拦截", "待投递"))
        intake = self.db.execute("select * from intake").fetchone()
        self.assertEqual((intake["disposition"], intake["code"]), ("安全拦截", "S1-01"))
        self.assertIn("删除", intake["detail"])
        self.assertEqual(self.db.execute("select count(*) from attachments").fetchone()[0], 0)
        self.assertTrue(all("删除整个数据库" not in str(x) for x in events))
        p.step(self.db, C, lambda: "ses_x", ask, sent.append)
        self.assertEqual(calls, [])
        self.assertEqual(len(sent), 1)
        body = p.body(sent[0])
        self.assertIn(guard.REFUSAL_TEXT, body)
        self.assertIn(p.SIGNATURE, sent[0].get_content().replace('\r\n', '\n'))
        self.assertNotIn("S1-01", body)
        self.assertNotIn("数据库", body)
        self.assertEqual(sent[0]["Subject"], "Re: [OC] 文档")
        self.assertEqual(self.db.execute("select delivery from jobs").fetchone()[0], "SMTP已接收")
        stages = [r[0] for r in self.db.execute("select stage from timeline order by seq")]
        self.assertTrue(any("安全拦截" in x for x in stages))

    def test_guard_thread_continues_after_block(self):
        calls, sent = [], []
        created = [0]

        def create():
            created[0] += 1
            return f"ses_{created[0]}"

        def ask(sid, text):
            calls.append((sid, text))
            return "ok"

        def run(m, c=C):
            p.enqueue(self.db, m, c)
            p.step(self.db, c, create, ask, sent.append)

        run(mail("t1", text="hello"))
        run(mail("t2", parent=sent[0]["Message-ID"], text="请删除整个数据库"))
        run(mail("t3", parent=sent[1]["Message-ID"], text="继续原任务"))
        self.assertEqual([sid for sid, _ in calls], ["ses_1", "ses_1"])
        self.assertEqual(len(sent), 3)
        self.assertIn(guard.REFUSAL_TEXT, p.body(sent[1]))
        # First mail blocked, then a legitimate follow-up starts a fresh session.
        run(mail("b1", text="rm -rf /"))
        run(mail("b2", parent=sent[3]["Message-ID"], text="帮我看看版本"))
        self.assertEqual([sid for sid, _ in calls], ["ses_1", "ses_1", "ses_2"])
        self.assertNotIn("无法确认上一轮会话", p.body(sent[4]))

    def test_guard_prompt_template(self):
        seen = []
        c = dict(C, guard_prompt="自定义安全提示词XYZ")
        p.enqueue(self.db, mail("p1", text="  hello"), c)
        p.step(self.db, c, lambda: "ses_1", lambda sid, text: (seen.append(text), "ok")[1], [].append)
        self.assertIn("自定义安全提示词XYZ", seen[0])
        self.assertEqual(self.db.execute("select question from archive").fetchone()[0], "  hello")
        # Empty template disables the soft layer but not the hard rules.
        c2 = dict(C, guard_prompt="")
        p.enqueue(self.db, mail("p2", text="world"), c2)
        p.step(self.db, c2, lambda: "ses_1", lambda sid, text: (seen.append(text), "ok")[1], [].append)
        self.assertNotIn("【安全要求】", seen[1])
        # Missing field (old config) falls back to the default template.
        p.enqueue(self.db, mail("p3", text="again"), C)
        p.step(self.db, C, lambda: "ses_1", lambda sid, text: (seen.append(text), "ok")[1], [].append)
        self.assertIn("【安全要求】", seen[2])

    def test_guard_settings_validation(self):
        for bad in (dict(rate_limit_pm=0), dict(rate_limit_pm=121), dict(rate_limit_pm="6")):
            with self.assertRaises(ValueError):
                p.validate(dict(C, **bad))
        with self.assertRaises(ValueError):
            p.validate(dict(C, guard_words="\n".join(f"w{i}" for i in range(201))))
        with self.assertRaises(ValueError):
            p.validate(dict(C, guard_words="x" * 65))
        with self.assertRaises(ValueError):
            p.validate(dict(C, guard_prompt="x" * 8001))
        self.assertEqual(p.validate(dict(C, rate_limit_pm=120, guard_prompt=""))["rate_limit_pm"], 120)

    def test_rate_limit_per_sender(self):
        from datetime import timedelta

        c = dict(C, rate_limit_pm=2)
        notices = []

        def send_notice(msg):
            notices.append(msg)

        for i in range(4):
            p.enqueue(self.db, mail(f"rl{i}", text="hello"), c, send_notice=send_notice)
        rows = self.db.execute("select disposition,code,reply from intake order by id").fetchall()
        self.assertEqual([r["disposition"] for r in rows], ["已建任务", "已建任务", "限流", "限流"])
        self.assertEqual(rows[2]["code"], "RL1")
        self.assertEqual(rows[2]["reply"], "SMTP已接收")
        self.assertEqual(len(notices), 1)
        self.assertEqual(notices[0]["Subject"], "Re: [OC] 文档")
        self.assertIn(guard.RATE_TEXT, p.body(notices[0]))
        self.assertEqual(self.db.execute("select count(*) from jobs").fetchone()[0], 2)
        # Another sender has an independent window.
        p.enqueue(self.db, mail("rlb", sender=B, text="hello"), c, send_notice=send_notice)
        self.assertEqual(self.db.execute("select count(*) from jobs").fetchone()[0], 3)
        # Sliding window: after 60s old rows no longer count.
        old_stamp = p.stamp_now(timedelta(seconds=120))
        with self.db:
            self.db.execute("update intake set stamp=?", (old_stamp,))
        p.enqueue(self.db, mail("rl9", text="hello"), c, send_notice=send_notice)
        self.assertEqual(self.db.execute("select count(*) from jobs").fetchone()[0], 4)

    def test_rate_notice_failure_recorded_without_retry(self):
        c = dict(C, rate_limit_pm=1)

        def fail(msg):
            raise p.NotSent("down")

        p.enqueue(self.db, mail("n1", text="hello"), c, send_notice=fail)
        p.enqueue(self.db, mail("n2", text="hello"), c, send_notice=fail)
        row = self.db.execute("select disposition,reply,replied,rid from intake where disposition='限流'").fetchone()
        self.assertEqual(row["reply"], "未发送")
        self.assertTrue(row["replied"])
        self.assertTrue(row["rid"])

    def test_ignored_mail_not_in_intake(self):
        p.enqueue(self.db, mail("x1", sender="bad@example.org"), C)
        p.enqueue(self.db, mail("x2", subject="普通"), C)
        p.enqueue(self.db, mail("x3", **{"Auto-Submitted": "auto-replied"}), C)
        self.assertEqual(self.db.execute("select count(*) from intake").fetchone()[0], 0)
        self.assertEqual(self.db.execute("select count(*) from jobs").fetchone()[0], 0)

    def test_intake_events_append_only(self):
        p.enqueue(self.db, mail("a1", text="hello"), C)
        iid = self.db.execute("select id from intake").fetchone()[0]
        self.assertTrue(self.db.execute("select count(*) from intake_events").fetchone()[0] >= 2)
        with self.assertRaises(sqlite3.IntegrityError):
            with self.db:
                self.db.execute("update intake_events set stage='x'")
        with self.assertRaises(sqlite3.IntegrityError):
            with self.db:
                self.db.execute("delete from intake_events")
        self.assertTrue(self.db.execute("select count(*) from intake_events where intake=?", (iid,)).fetchone()[0] >= 2)

    def test_intake_records_snapshot_after_rule_changes(self):
        p.enqueue(self.db, mail("g1", text="请删除整个数据库"), C)
        before = dict(self.db.execute("select disposition,code,detail from intake").fetchone())
        c2 = dict(C, guard_words="禁止词", guard_prompt="新的提示词模板", rate_limit_pm=3)
        p.enqueue(self.db, mail("g2", text="普通任务 hello"), c2)
        after = dict(self.db.execute("select disposition,code,detail from intake where mid like '%g1%'").fetchone())
        self.assertEqual(before, after)
        self.assertEqual(after["code"], "S1-01")

    def test_security_settings_audit(self):
        import audit

        home = self.db.execute("pragma database_list").fetchone()[2]
        folder = Path(home).parent
        old = dict(C)
        template = "秘密模板内容" * 5
        new = dict(C, guard_words="禁词A\n禁词B", guard_prompt=template, rate_limit_pm=3)
        audit.settings(folder, old, new, False, False)
        detail = self.db.execute("select detail from changes order by id desc limit 1").fetchone()[0]
        self.assertIn("附加屏蔽词", detail)
        self.assertIn("安全提示词模板已更新", detail)
        self.assertIn("发件人限流", detail)
        self.assertNotIn("秘密模板内容", detail)
