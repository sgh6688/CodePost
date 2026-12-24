import tempfile
import unittest
from contextlib import closing
from pathlib import Path
from unittest.mock import patch

import audit
import desk
import post
from test_post import A, C, mail

SELF = C["account"]


class IntakeDetail(unittest.TestCase):
    def setUp(self):
        self.tmp = Path(self.enterContext(tempfile.TemporaryDirectory()))
        self.db = self.enterContext(closing(post.open_db(self.tmp / "queue.db")))
        self.c = dict(C, allow=[A, SELF])

    def test_forwarded_self_mail_with_foreign_reference_is_new_task(self):
        logs = []
        m = mail("fwd1", sender=SELF, parent="<ext-1@other.example.org>",
                 References="<ext-0@other.example.org> <ext-1@other.example.org>",
                 subject="[OC] Fw: 会议邀请", text="帮我看下这个材料，是否涉及我们团队")
        post.enqueue(self.db, m, self.c, lambda *a: logs.append(a[1]))
        row = self.db.execute("SELECT rowid, parent, state FROM jobs").fetchone()
        self.assertEqual((row["parent"], row["state"]), ("", "已收到"))
        joined = "\n".join(logs)
        self.assertIn("发件人=" + SELF, joined)
        self.assertIn("主题=[OC] Fw: 会议邀请", joined)
        self.assertIn("按新任务处理", joined)
        self.assertNotIn("帮我看下这个材料", joined)
        self.assertEqual(self.db.execute("SELECT disposition FROM intake").fetchone()[0], "已建任务")
        calls = []
        post.step(self.db, self.c, lambda: "sid-new",
                  lambda sid, text: calls.append((sid, text)) or "answer", lambda m: None)
        self.assertEqual(calls[0][0], "sid-new")
        self.assertIn("帮我看下这个材料，是否涉及我们团队", calls[0][1])

    def test_self_reply_to_original_is_blocked_with_notice(self):
        other = dict(self.c)
        post.enqueue(self.db, mail("orig", sender=SELF, text="第一封"), other)
        mid = self.db.execute("SELECT mid FROM jobs").fetchone()[0]
        logs, sent = [], []
        post.enqueue(self.db, mail("loop2", sender=SELF, parent=mid, text="想接着问"),
                     other, lambda *a: logs.append(a[1]), send_notice=sent.append)
        self.assertEqual(self.db.execute("SELECT count(*) FROM jobs").fetchone()[0], 1)
        self.assertEqual(len(sent), 1)
        body = post.body(sent[0])
        self.assertIn("本次任务未执行", body)
        self.assertIn("单邮箱模式", body)
        self.assertNotIn("防回环", body)
        row = self.db.execute(
            "SELECT disposition, code, detail, reply FROM intake WHERE code='LOOP1'").fetchone()
        self.assertEqual(row["disposition"], "已忽略")
        self.assertEqual(row["reply"], "SMTP已接收")
        self.assertIn("本机任务 #1", row["detail"])
        joined = "\n".join(logs)
        self.assertIn("单邮箱防回环", joined)
        self.assertIn("主题=[OC] 文档", joined)
        self.assertIn("本机任务 #1", joined)
        self.assertIn("将发送处理提示", joined)
        # The notice itself must never come back as a new task.
        back = []
        post.enqueue(self.db, sent[0], other, lambda *a: back.append(a[1]))
        self.assertEqual(self.db.execute("SELECT count(*) FROM jobs").fetchone()[0], 1)
        self.assertTrue(any("系统邮件或自动回复" in line for line in back))

    def test_key_prompt_conflict_sends_fixed_notice(self):
        rid, other = "<prompt@example.org>", "<other@example.org>"
        with self.db as db:
            db.executemany(
                "INSERT INTO jobs(account,owner,mid,rid,subject,question,state,delivery) "
                "VALUES(?,?,?,?,'主题','任务','已有答复','SMTP已接收')",
                [(C["account"], A, str(n), r) for n, r in enumerate((rid, other))])
            db.execute("INSERT INTO envelopes(job,encrypted,waiting) VALUES(1,1,1)")
        sent, logs = [], []
        for n, (parent, tail) in enumerate(((rid, other), (other, rid)), 1):
            m = mail(str(n), parent=parent, References=tail, text="bare-never-show")
            post.enqueue(self.db, m, C, lambda *a: logs.append(a[1]), send_notice=sent.append)
        self.assertEqual(len(sent), 2)
        for msg in sent:
            self.assertIn("本次任务未执行", post.body(msg))
        self.assertNotIn("bare-never-show", "\n".join(logs))
        self.assertNotIn("bare-never-show", "\n".join(" ".join(map(str, a)) for a in self.db.iterdump()))
        self.assertEqual(tuple(self.db.execute("SELECT waiting,consumed FROM envelopes").fetchone()), (1, 0))
        self.assertEqual(self.db.execute("SELECT count(*) FROM jobs").fetchone()[0], 2)
        self.assertTrue(any("引用提示冲突" in line for line in logs))

    def test_settings_change_details(self):
        old = dict(C, data_dir="D:\\old data", workspace="D:\\old work", concurrency=2)
        new = dict(C, data_dir="D:\\new data", workspace="D:\\new work", concurrency=4,
                   guard_words="旧词\n新词")
        audit.settings(self.tmp, old, new, True, False)
        text = audit.log_path(self.tmp, "system").read_text(encoding="utf8")
        self.assertIn("数据目录「D:\\old data」→「D:\\new data」", text)
        self.assertIn("工程目录「D:\\old work」→「D:\\new work」", text)
        self.assertIn("并发上限「2」→「4」", text)
        self.assertIn("邮箱密码已更新", text)
        self.assertIn("新增屏蔽词：新词", text)
        changes = self.db.execute("SELECT detail FROM changes ORDER BY id DESC LIMIT 1").fetchone()[0]
        self.assertIn("数据目录「D:\\old data」→「D:\\new data」", changes)

    def test_detail_marked_log_keeps_business_fields(self):
        with patch.object(desk, "home", self.tmp):
            desk.record("收件", audit.Detail(
                "流水 #1 · 发件人=a@example.org · 主题=[OC] 会议 · 未回复 · 规则：单邮箱防回环"), "WARN")
            desk.record("收件", "流水 #2 · 发件人=a@example.org · 主题=SECRET 回复详情：SECRET", "WARN")
            text = desk.log_text(self.tmp, "task")
        self.assertIn("发件人=a@example.org", text)
        self.assertIn("主题=[OC] 会议", text)
        self.assertNotIn("SECRET", text)
        # 2.8.3: export keeps the same detail as the local panel, still without
        # anything the writer sanitized (legacy SECRET line becomes 警告).
        exported = str(audit.export_logs(self.tmp, {}))
        self.assertIn("发件人=a@example.org", exported)
        self.assertIn("主题=[OC] 会议", exported)
        self.assertNotIn("SECRET", exported)
