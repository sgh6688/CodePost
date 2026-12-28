"""Console 3.0.1 request contracts (isolated temporary database only)."""
import unittest
from unittest.mock import patch

import audit
import test_manual


class ConsoleRequests(unittest.TestCase):
    setUp = test_manual.Manual.setUp
    request = test_manual.Manual.request
    api = test_manual.Manual.api

    def test_search_no_longer_accepts_sender_filters(self):
        for payload in ({'owner': 'other@example.org'}, {'owner': ''}, {'ownersOnly': True}):
            with self.subTest(payload=payload):
                self.assertEqual(self.request(self.base + 'search', payload)[0], 403)

    def test_search_does_not_match_sender_but_preserves_identity(self):
        with self.db:
            self.db.execute("""INSERT INTO jobs(account,owner,mid,subject,question,sid,state,delivery)
                VALUES('local','archived-owner@example.org','search-301','历史主题','历史正文',
                       'legacy-session','已收到','待投递')""")
        self.assertEqual(self.api('search', {'q': 'archived-owner@example.org'})['items'], [])
        found = self.api('search', {'q': '历史正文'})['items']
        self.assertEqual(len(found), 1)
        self.assertEqual(found[0]['owner'], 'archived-owner@example.org')
        self.assertEqual(self.api('round', {'id': found[0]['id']})['job']['owner'],
                         'archived-owner@example.org')

    def test_facts_uses_revision_aware_reader(self):
        result = {'full': True, 'revision': 'sample-version'}
        with patch.object(audit, 'live_facts', create=True, return_value=result) as read:
            self.assertEqual(self.api('facts'), result)
            read.assert_called_once_with(self.home, viewer=self.viewer, revision=None)

    def test_facts_passes_revision_and_rejects_other_fields(self):
        result = {'unchanged': True, 'revision': 'sample-version'}
        with patch.object(audit, 'live_facts', create=True, return_value=result) as read:
            self.assertEqual(self.api('facts', {'revision': 'sample-version'}), result)
            read.assert_called_once_with(self.home, viewer=self.viewer, revision='sample-version')
        for payload in ({'revision': 3}, {'revision': ''}, {'revision': 'x' * 257},
                        {'revision': 'x', 'extra': True}, {'owner': 'elsewhere@example.org'}):
            with self.subTest(payload=payload):
                self.assertEqual(self.request(self.base + 'facts', payload)[0], 403)


if __name__ == '__main__':
    unittest.main()
