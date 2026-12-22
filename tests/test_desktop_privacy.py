import sqlite3
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

import audit
import desk
from test_post import C


class DesktopPrivacy(unittest.TestCase):
    def setUp(self):
        self.home = Path(self.enterContext(tempfile.TemporaryDirectory()))
        self.enterContext(patch.object(desk, 'home', self.home))

    def test_specific_failure_hints_survive_redaction(self):
        for area, text, expected in [
            ('投递', '#5 回复失败 · 是否回复：否 · 原因：SMTPAuthenticationError · smtp_code=535 · token=SECRET', '认证失败'),
            ('IMAP', '收信中断 · 阶段：登录 · TimeoutError · errno=60', '超时'),
            ('OpenCode', '#4 处理异常 · 原因：HttpFailure · code=429', '请求过于频繁'),
            ('OpenCode', '#7 处理失败 · 原因：模型报告错误 · 将发送失败说明', '模型报告错误'),
            ('设置', '保存失败 · PermissionError · errno=13', '权限不足'),
        ]:
            with self.subTest(area=area):
                desk.record(area, text, 'ERROR')
                log = audit.log_path(self.home, audit.log_kind(area,text)).read_text(encoding='utf8')
                self.assertIn(expected, log)
                self.assertNotIn('SECRET', log)
        rows = audit.export_logs(self.home, {})
        self.assertIn('535', str(rows))
        self.assertIn('认证失败', str(rows))
        self.assertNotIn('SECRET', str(rows))

    def test_fallback(self):
        with patch.object(audit, 'log', side_effect=sqlite3.OperationalError('SECRET')):
            desk.record('投递', '#1 回复失败 · 是否回复：否 · 原因：TimeoutError · SECRET', 'ERROR')
            desk.record('后台', {'nested': [RuntimeError('SECRET')]}, 'WARN')
        for kind in ['system', 'task']:
            log = audit.log_path(self.home, kind).read_text(encoding='utf8')
            self.assertNotIn('SECRET', log)
            self.assertIn('日志库异常', log)
        self.assertIn('#1', audit.log_path(self.home, 'task').read_text(encoding='utf8'))

    def test_status_and_preflight(self):
        desk.save(self.home/'settings.json', C)
        def check(c, pw, api, observe):
            observe('OpenCode', '模型错误 · SECRET', 'ERROR')
        with patch('desk.credential', return_value='SECRET'), patch('checks.run', check), patch('desk.snapshot'):
            desk.worker(preflight=True)
            self.assertNotIn('SECRET', (self.home/'status.txt').read_text(encoding='utf8'))
            self.assertNotIn('SECRET', desk.log_text(self.home, 'system'))
        with patch('desk.credential', side_effect=ValueError('SECRET')), patch('desk.snapshot'):
            desk.worker()
            self.assertNotIn('SECRET', (self.home/'status.txt').read_text(encoding='utf8'))

    def test_adapter(self):
        events = []
        with desk.service(dict(C, workspace='SECRET'), lambda *event:events.append(event)) as channel:
            with patch('managed.locate', return_value='SECRET'), patch.object(channel, 'call', side_effect=[b'2.1.0+SECRET', b'{"data":[]}']):
                channel.check(events.append)
            channel.emit('OpenCode', '正在启动本机专用实例 · SECRET · cwd=SECRET', 'INFO')
        self.assertNotIn('SECRET', str(events))

    def test_log_legacy_inputs(self):
        desk.record('投递', '#7 回复成功 · 收件人 SECRET · 回复详情：SECRET')
        desk.record('OpenCode', '#7 收到回答 · 0.02s · 回复 4 字 · 回复详情：SECRET')
        desk.record('后台', '后台失败 · RuntimeError: SECRET', 'ERROR')
        desk.record('后台', {'nested': [RuntimeError('SECRET')]}, 'WARN')
        for kind in ['system','task']:
            self.assertNotIn('SECRET', desk.log_text(self.home, kind))
            self.assertNotIn('SECRET', audit.log_path(self.home, kind).read_text(encoding='utf8'))
        self.assertNotIn('SECRET', str(audit.export_logs(self.home, {})))

    def test_safe_failure_labels(self):
        for text, label in [
            ('连接 失败 · 未找到 OpenCode CLI，请在「服务器与 OpenCode」选择 SECRET', '未找到 OpenCode CLI'),
            ('连接 失败 · 所选程序文件不存在或不是绝对路径 · C:\\SECRET\\x.exe', 'OpenCode 程序路径无效'),
            ('连接 失败 · 已选桌面主程序，但未找到随附 CLI · C:\\SECRET', '桌面版缺少随附 CLI'),
            ('连接 失败 · 文件名或批处理路径不受支持 · SECRET', '不支持该程序文件'),
            ('连接 失败 · OpenCode 服务提前退出 · 退出码 1 · SECRET', 'OpenCode 服务提前退出'),
            ('连接 失败 · OpenCode · 健康检查未就绪 · SECRET', '健康检查未就绪'),
            ('迁移数据失败 · 目标目录不是空目录 · SECRET', '目标目录不是空目录'),
            ('迁移数据失败 · ValueError', 'ValueError'),
        ]:
            summary = desk.diagnostic_summary('OpenCode', text, 'ERROR')
            self.assertIn(label, summary)
            self.assertNotIn('SECRET', summary)
        summary = desk.diagnostic_summary('OpenCode', '模型错误 · SECRET', 'ERROR')
        self.assertIn('模型报告错误', summary)
        self.assertNotIn('SECRET', summary)
        generic = desk.diagnostic_summary('SMTP', 'SECRET', 'ERROR')
        self.assertIn('未提供', generic)
        self.assertNotIn('SECRET', generic)
