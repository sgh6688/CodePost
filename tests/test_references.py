import unittest
from pathlib import Path
from tempfile import TemporaryDirectory
from contextlib import closing
from email import message_from_bytes, policy

import post
from test_post import A, B, C, SELF, mail


class References(unittest.TestCase):
    def setUp(self):
        self.db = self.enterContext(closing(post.open_db(':memory:')))
        self.calls = []
        self.logs = []

    def send(self, message, config=C):
        sent = []
        post.enqueue(self.db, message, config, lambda _, text, level: self.logs.append(text))
        post.step(self.db, config, lambda: f's{len(self.calls)}',
                  lambda sid, text: self.calls.append((sid, text)) or 'answer', sent.append)
        return str(sent[0]['Message-ID']) if sent else None

    def test_last_valid_message_id_used_for_dedup_and_reply(self):
        raw = (b'From: bot@example.org\r\nTo: bot@example.org\r\nSubject: [OC] QQ\r\n'
               b'Message-ID: <old@mail.example.org>\r\nMessage-ID:\r\n\t<last@mail.example.org>  \r\n'
               b'Message-ID: broken\r\n\r\nhello')
        msg = message_from_bytes(raw, policy=policy.default)
        self.assertTrue(self.send(msg))
        self.assertEqual(self.db.execute('SELECT mid FROM jobs').fetchone()[0], '<last@mail.example.org>')
        self.assertIsNone(self.send(msg))
        self.assertIsNone(self.send(message_from_bytes(raw.replace(b'<last@mail.example.org>', b'bad').replace(
            b'<old@mail.example.org>', b''), policy=policy.default)))
    def test_qq_folded_duplicate_and_empty_headers(self):
        rid = self.send(mail())
        raw = (f'From: {SELF}\r\nTo: {C["account"]}\r\nSubject: Re: [OC] QQ\r\n'
               f'Message-ID: <2@mail.example.org>\r\nIn-Reply-To: {rid}\r\nIn-Reply-To:\r\n\t{rid}\r\n'
               f'References: <ancestor@mail.example.org>\r\n\t{rid}\r\nReferences: \r\n\r\ncontinue')
        self.send(message_from_bytes(raw.encode(), policy=policy.default))
        self.assertEqual([sid for sid, _ in self.calls], ['s0', 's0'])
        summary = [line for line in self.logs if 'In-Reply-To' in line and 'References' in line]
        self.assertTrue(summary)
        joined = ''.join(summary)
        # Sender/subject detail is allowed (2.8.2); raw message identifiers are not.
        self.assertNotIn('mail.example.org', joined)
        self.assertNotIn('<', joined)
        self.send(mail('3', subject='Re: [OC] QQ', References=''))
        self.send(mail('4', subject='Re: [OC] QQ'))
        self.assertEqual(len(self.calls), 2)

    def test_duplicate_with_only_one_valid_reference(self):
        rid = self.send(mail())
        raw = (f'From: {SELF}\r\nTo: {C["account"]}\r\nSubject: Re: [OC] QQ\r\n'
               f'Message-ID: <2@mail.example.org>\r\nIn-Reply-To: malformed\r\nIn-Reply-To: {rid}\r\n\r\ncontinue')
        self.send(message_from_bytes(raw.encode(),policy=policy.default))
        self.assertEqual([sid for sid,_ in self.calls],['s0','s0'])

    def test_in_reply_to_disagrees_with_tail(self):
        rid = self.send(mail())
        self.send(mail('2', parent=rid, References='<1@example.org>'))
        self.send(mail('3', parent=rid, References='<external@mail.example.org>'))
        self.assertEqual([sid for sid, _ in self.calls], ['s0'] * 3)
        other = self.send(mail('4'))
        self.send(mail('5', parent=rid, References=other))
        self.send(mail('6', parent=other, References=rid))
        self.send(mail('7', parent='<unknown@mail.example.org>', References=rid))
        self.assertEqual(len(self.calls), 4)
    def test_malformed_notice_allows_only_explicit_new_body(self):
        # Single mailbox: an unknown reference is a new task, so build the
        # 未提交 notice from a malformed reference instead.
        notice = self.send(mail(parent='broken'))
        self.assertFalse(self.calls)
        self.send(mail('2', parent=notice, References='broken', text='新建会话\n写摘要\n> 内容'))
        self.assertEqual([sid for sid, _ in self.calls], ['s0'])
        self.assertEqual(self.db.execute('SELECT parent FROM jobs WHERE rowid=2').fetchone()[0], '')
        self.assertIn('写摘要', self.calls[0][1])
        self.assertNotIn('新建会话', self.calls[0][1])
        self.send(mail('3', parent='broken', References=notice, text='新建会话\n写报告'))
        self.assertEqual(self.calls[-1][0], 's1')
        self.assertIn('写报告', self.calls[-1][1])
        for i, text in enumerate(('> 新建会话\n写摘要', '继续\n新建会话',
                                  '继续\n-----原始邮件-----\n新建会话', '忽略历史上下文，写摘要'), 4):
            self.send(mail(str(i), parent=notice, References='broken', text=text))
        self.assertEqual(len(self.calls), 2)
    def test_stale_same_session_tail_and_conflicting_direct_ids(self):
        root = self.send(mail())
        latest = self.send(mail('2', parent=root))
        self.send(mail('3', parent=latest, References=root))
        self.assertEqual([sid for sid, _ in self.calls], ['s0'] * 3)
        self.send(mail('4', parent=f'{root} {latest}'))
        self.send(mail('5', B, latest, References=root), dict(C, cross_mail='是'))
        self.assertEqual(len(self.calls), 3)
    def test_self_mail_malformed_fresh_requires_outgoing_id(self):
        config = dict(C, allow=[C['account']])
        owner = C['account']
        root = self.send(mail('1', owner), config)
        self.send(mail('2', owner, root, text='新建会话\n新问题', References='bad'), config)
        self.send(mail('3', owner, '<1@example.org>', text='新建会话\n新问题', References='bad'), config)
        self.assertEqual([sid for sid, _ in self.calls], ['s0', 's1'])
    def test_detach_conflicting_reply_without_history_or_files(self):
        root = self.enterContext(TemporaryDirectory())
        self.db = self.enterContext(closing(post.open_db(Path(root) / 'db')))
        first = mail(text='旧问题')
        first.add_attachment(b'old', maintype='text', subtype='plain', filename='prior.txt')
        rid = self.send(first)
        self.assertIn('prior.txt', self.calls[0][1])
        other = self.send(mail('2'))
        self.send(mail('3', parent=rid, References=other, text='新建会话\n独立问题'))
        self.assertEqual(self.calls[-1][0], 's2')
        self.assertIn('独立问题', self.calls[-1][1])
        for old in ('旧问题', 'prior.txt'):
            self.assertNotIn(old, self.calls[-1][1])
        self.assertTrue(any('末项一致=否' in line for line in self.logs))
