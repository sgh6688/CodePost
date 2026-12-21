import sqlite3
import tempfile
import unittest
from email.message import EmailMessage
from pathlib import Path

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
        for args in (
            dict(key=" "),
            dict(allow=[]),
            dict(allow=[A, "*.org"]),
        ):
            with self.assertRaises(ValueError):
                p.validate(dict(C, **args))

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
            self.assertTrue(all(text == p.prompt("  hello") for _, text in calls))
            db.close()

    def test_text(self):
        self.assertEqual(
            p.body(mail(text="代码\n```\n    test\n> x\n```\n-- \nsig")),
            "代码\n```\n    test\n> x\n```",
        )
        with self.assertRaises(ValueError):
            p.body(mail(text="> old\nnew"))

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
            m = mail(text="请处理附件", subject="[OC] 附件")
            m.add_attachment(b"PDF-DATA", maintype="application", subtype="pdf", filename="报告.pdf")
            self.assertEqual(p.body(m), "请处理附件")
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
            reply_file = Path(d) / "回复.txt"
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
            m = mail(text="请发送附件", mid="big-out")
            p.enqueue(db, m, c)
            out = []
            p.step(db, c, lambda: "ses_out", lambda sid, prompt: (
                f"正文\n[[附件: {big} | big.bin]]\n[[附件: /不存在/missing.txt | missing.txt]]"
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
            self.assertEqual(desk.load(f), dict(C,poll_seconds=30,mail_limit_mb=20))
            for n in (0, 201, '20'):
                with self.assertRaises(ValueError):
                    p.validate(dict(C, mail_limit_mb=n))
            self.assertEqual(p.validate(dict(C, mail_limit_mb=35))['mail_limit_mb'], 35)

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
            audit.publish(folder)
            self.assertNotIn(
                "</script><img", (folder / "console/dashboard.html").read_text(encoding="utf8")
            )
            self.assertIn(
                "ses_test", (folder / "console/dashboard.html").read_text(encoding="utf8")
            )
            log = (folder / "log/CodePost.log").read_text(encoding="utf8")
            self.assertIn("SMTP已接收", (folder / "console/dashboard.html").read_text(encoding="utf8"))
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

    def test_service_audit(self):
        from unittest.mock import patch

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
            page = (Path(d) / "console/dashboard.html").read_text(encoding="utf8")
            log = (Path(d) / "log/CodePost.log").read_text(encoding="utf8")
            self.assertIn("sample-answer", page)
            self.assertIn("trace-sample", page)
            self.assertNotIn("trace-sample", log)
            self.assertIn("已停止", log)
            self.assertNotIn("secretpw", page + log)

    def test_audit_outcome(self):
        db = p.open_db(":memory:")
        received = []
        p.enqueue(db, mail(text="question"), C, lambda *a: received.append(a))
        self.assertTrue(any("已接收" in x[1] and "主题" in x[1] for x in received))
        logs = []
        sent = []
        p.step(db, C, lambda: "ses_out", lambda *_: "回复内容ABC", sent.append, lambda *a: logs.append(a))
        joined = "\n".join(x[1] for x in logs)
        self.assertIn("收到回答", joined)
        self.assertIn("回复详情：回复内容ABC", joined)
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
        self.assertIn("回复详情：回复内容", joined)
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
        self.assertNotIn("private", str(events))
        self.assertNotIn("stranger", str(events))
        db.close()

    def test_settings_audit(self):
        import audit

        with tempfile.TemporaryDirectory() as d:
            f = Path(d)
            audit.settings(f, C, dict(C, allow=[A], key="new"), True, False)
            audit.publish(f)
            page = (f / "console/dashboard.html").read_text(encoding="utf8")
            log = (f / "log/CodePost.log").read_text(encoding="utf8")
            self.assertIn(B, page)
            self.assertNotIn(B, log)
            self.assertIn("移除", page)
            self.assertIn("邮箱密码已更新", log)

    def test_live_log(self):
        import audit

        with tempfile.TemporaryDirectory() as d:
            f = Path(d) / "data"
            f.mkdir()
            audit.log(f, "IMAP", "开始登录")
            self.assertIn(
                "开始登录", (f.parent / "log/CodePost.log").read_text(encoding="utf8")
            )
            self.assertFalse((f.parent / "console/dashboard.html").exists())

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