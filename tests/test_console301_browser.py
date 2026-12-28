"""3.0.1 real loopback/browser regression; no desktop GUI or mailbox access."""
import os
import unittest
from unittest.mock import patch

import audit
import test_panel21
import test_console22


@unittest.skipUnless(os.getenv('CODEPOST_BROWSER_TEST'), 'requires Chromium')
class Browser301(unittest.TestCase):
    setUp = test_panel21.Panel21.setUp
    tearDown = test_panel21.Panel21.tearDown
    wait_until = test_console22.Browser.wait_until

    def test_single_account_filters_keep_historical_identity(self):
        p = self.page
        with self.db:
            self.db.execute("UPDATE jobs SET owner='legacy@example.invalid' WHERE rowid=1")
            self.db.execute("UPDATE intake SET owner='legacy@example.invalid' WHERE job=1")
        p.goto(self.viewer.url + '#tasks')
        self.wait_until('complete')
        self.assertEqual(p.locator('#sender,#f-sender').count(), 0)
        self.assertIn('legacy@example.invalid', p.inner_text('#detail'))
        self.assertNotIn('发件人', p.get_attribute('#q', 'placeholder'))
        self.assertNotIn('发件人', p.get_attribute('#inboxQuery', 'placeholder'))
        p.click('#t-stats')
        self.assertNotIn('Top 10', p.inner_text('#statsView'))
        self.assertNotIn('owner', p.evaluate('roundParams()'))
        p.click('#t-flow')
        p.fill('#q', 'legacy@example.invalid')
        self.expect(p.locator('#list .item')).to_have_count(0)

    def test_revision_contract_preserves_full_history_without_repainting(self):
        p = self.page
        sent = []
        # Real KeyViewer supplies the full payload; route only models the new wire
        # contract while backend implementation proceeds independently.
        def facts(route):
            body = route.request.post_data_json
            sent.append(body)
            if body.get('revision') == 'stable-token':
                route.fulfill(json={'unchanged': True, 'revision': 'stable-token'})
            else:
                data = audit.live_facts(self.home)
                data['revision'] = 'stable-token'
                route.fulfill(json=data)
        p.route('**/facts', facts)
        p.goto(self.viewer.url + '#flow')
        self.wait_until('complete')
        self.assertEqual(sent[0], {})
        self.assertEqual(p.evaluate('jobs.length'), 2)
        p.locator('#list .item').last.focus()
        p.evaluate("window.savedRow=document.querySelector('#list .item:last-child');window.savedStringify=JSON.stringify;window.fullStringifies=0;JSON.stringify=function(v,...args){if(Array.isArray(v)&&Array.isArray(v[0]))window.fullStringifies++;return savedStringify(v,...args)}")
        p.evaluate('refreshFacts()')
        self.assertEqual(sent[-1], {'revision': 'stable-token'})
        self.assertEqual(p.evaluate('fullStringifies'), 0)
        self.assertTrue(p.evaluate('savedRow===document.activeElement && savedRow.isConnected'))
        self.assertEqual(p.evaluate('jobs.length'), 2)
        p.evaluate('refreshFacts()')
        self.assertEqual(sent[-1], {'revision': 'stable-token'})
        self.assertTrue(p.evaluate('!!factsTimer'))

    @patch.object(audit, 'LIVE_BODY_LIMIT', 1)
    def test_oversize_revision_retains_pagination_without_owner_completion(self):
        p = self.page
        requests = []
        p.on('request', lambda r: requests.append((r.url, r.post_data_json)) if r.method == 'POST' and r.url.rsplit('/', 1)[-1] in ('facts', 'search') else None)
        p.goto(self.viewer.url + '#tasks')
        self.expect(p.locator('#sync')).to_contain_text('历史数据')
        self.wait_until('factsPaged && !!factsTimer')
        # Opening the page writes its audit events asynchronously. Settle those
        # legitimate database changes before testing a no-change refresh.
        self.wait_until('!sending && !pending.length')
        p.evaluate('refreshFacts()')
        token = p.evaluate('factsToken')
        self.assertTrue(token)
        p.locator('#list .item').first.focus()
        p.evaluate('window.savedRow=document.activeElement')
        with p.expect_response(lambda response: response.url.endswith('/facts')) as response:
            p.evaluate('refreshFacts()')
        self.assertEqual(response.value.json(), {'unchanged': True, 'revision': token})
        self.assertEqual(requests[-1][1], {'revision': token})
        self.assertFalse(p.evaluate('live || complete'))
        self.assertTrue(p.evaluate('savedRow.isConnected && savedRow===document.activeElement'))
        self.expect(p.locator('#sync')).to_contain_text('历史数据')
        self.assertFalse(any('ownersOnly' in body or 'owner' in body for _, body in requests))

    def test_unchanged_health_ages_without_dom_replacement(self):
        p = self.page
        p.goto(self.viewer.url)
        self.wait_until('complete')
        token = p.evaluate('factsToken')
        p.route('**/facts', lambda route: route.fulfill(json={'unchanged': True, 'revision': token}))
        p.evaluate("health.imap={stamp:new Date().toLocaleString('sv-SE'),text:'正常'};render();window.savedHealth=document.querySelector('[data-health=imap]');window.savedNow=Date.now;Date.now=()=>savedNow()+301000")
        p.evaluate('refreshFacts()')
        self.expect(p.locator('[data-health=imap]')).to_contain_text('已过期')
        self.assertTrue(p.evaluate("savedHealth===document.querySelector('[data-health=imap]')"))
        p.evaluate('live=false;refreshHealth()')
        self.expect(p.locator('[data-health=imap]')).to_have_text('未知')

    def test_growth_to_budget_fallback_restores_paged_snapshot(self):
        p = self.page
        p.goto(self.viewer.url + '#flow')
        self.wait_until('complete && !sending && !pending.length')
        self.assertEqual(p.evaluate('jobs.length'), 2)
        with patch.object(audit, 'LIVE_BODY_LIMIT', 1):
            with self.db:
                self.db.execute("UPDATE archive SET answer='changed budget boundary' WHERE job=1")
            p.evaluate('refreshFacts()')
            self.expect(p.locator('#sync')).to_contain_text('历史数据')
            self.assertFalse(p.evaluate('complete || live'))
            self.assertEqual(p.evaluate('jobs.length'), 1)
            self.expect(p.locator('#scope a').filter(has_text='更早')).to_be_visible()
            p.evaluate('refreshFacts()')
            self.assertFalse(p.evaluate('complete || live'))

    def test_unchanged_reconnect_restores_actions(self):
        p = self.page
        p.goto(self.viewer.url + '#failed')
        self.wait_until('complete && !sending && !pending.length')
        p.evaluate('refreshFacts()')
        self.expect(p.get_by_text('标记已处理', exact=True)).to_be_visible()
        p.route('**/facts', lambda route: route.abort())
        p.evaluate('refreshFacts()')
        self.expect(p.locator('#detail')).to_contain_text('等待实时核对后可操作')
        p.unroute('**/facts')
        with p.expect_response(lambda response: response.url.endswith('/facts')) as response:
            p.evaluate('refreshFacts()')
        self.assertTrue(response.value.json().get('unchanged'))
        self.expect(p.get_by_text('标记已处理', exact=True)).to_be_visible()

    def test_real_backend_revision_roundtrip(self):
        p = self.page
        p.goto(self.viewer.url + '#flow')
        self.wait_until('complete')
        response = p.evaluate("consoleRequest('facts')")
        self.assertIsInstance(response.get('revision'), str)
        same = p.evaluate("r=>consoleRequest('facts',{revision:r})", response['revision'])
        self.assertEqual(same, {'unchanged': True, 'revision': response['revision']})
        with self.db:
            self.db.execute("UPDATE jobs SET subject='Changed revision' WHERE rowid=1")
        changed = p.evaluate("r=>consoleRequest('facts',{revision:r})", response['revision'])
        self.assertNotEqual(changed['revision'], response['revision'])
        self.assertTrue(changed['jobs'])
