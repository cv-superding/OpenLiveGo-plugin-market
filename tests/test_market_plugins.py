"""Market-only regression tests; all OS/process/config fixtures are isolated."""
import importlib.util
import json
from pathlib import Path
import sys
import unittest
from unittest.mock import patch

ROOT = Path(__file__).resolve().parents[1]


def load(name, path):
    spec = importlib.util.spec_from_file_location(name, path)
    module = importlib.util.module_from_spec(spec)
    sys.modules[name] = module
    spec.loader.exec_module(module)
    return module


class FakeContext:
    def __init__(self, *results):
        self.results = list(results)
        self.offers = []

    def offer(self, text, **kwargs):
        self.offers.append((text, kwargs))
        result = self.results.pop(0) if self.results else True
        if isinstance(result, Exception):
            raise result
        return result


class KeywordTests(unittest.TestCase):
    def setUp(self):
        self.plugin = load('market_keyword_test', ROOT / 'plugins/general/keyword-checkin/plugin.py')
        self.now = 100.0
        self.clock = patch('time.monotonic', side_effect=lambda: self.now)
        self.clock.start()
        self.addCleanup(self.clock.stop)

    def send(self, ctx, uid='1', name='Alice', mid=None, text='打卡'):
        self.plugin.on_danmaku({'uid': uid, 'name': name, 'id': mid, 'text': text}, ctx)

    def test_uid_cooldown_survives_name_change_and_expires_at_boundary(self):
        ctx = FakeContext()
        self.send(ctx, mid='a')
        self.now = 159.99
        self.send(ctx, name='renamed', mid='b')
        self.assertEqual(len(ctx.offers), 1)
        self.now = 160.0
        self.send(ctx, mid='c')
        self.assertEqual(len(ctx.offers), 2)

    def test_missing_uid_uses_name_and_separates_users(self):
        ctx = FakeContext()
        self.send(ctx, uid='', mid='a')
        self.send(ctx, uid=None, mid='b')
        self.send(ctx, uid='', name='Bob', mid='c')
        self.assertEqual(len(ctx.offers), 2)

    def test_wall_clock_changes_do_not_advance_cooldown(self):
        ctx = FakeContext()
        with patch('time.time', return_value=10000):
            self.send(ctx, mid='a')
        with patch('time.time', return_value=-10000):
            self.now = 130
            self.send(ctx, mid='b')
        self.assertEqual(len(ctx.offers), 1)
        self.now = 160
        self.send(ctx, mid='c')
        self.assertEqual(len(ctx.offers), 2)

    def test_message_id_dedup_outlives_cooldown_but_expires(self):
        ctx = FakeContext()
        self.send(ctx, mid='same')
        self.now = 161
        self.send(ctx, mid='same')
        self.assertEqual(len(ctx.offers), 1)
        self.now = 400
        self.send(ctx, mid='same')
        self.assertEqual(len(ctx.offers), 2)

    def test_rejected_offer_does_not_consume_cooldown_or_message(self):
        ctx = FakeContext(False, True)
        self.send(ctx, mid='retry')
        self.send(ctx, mid='retry')
        self.assertEqual(len(ctx.offers), 2)
        self.send(ctx, mid='other')
        self.assertEqual(len(ctx.offers), 2)

    def test_raising_offer_does_not_consume_cooldown(self):
        ctx = FakeContext(RuntimeError('queue unavailable'), True)
        with self.assertRaises(RuntimeError):
            self.send(ctx, mid='retry')
        self.send(ctx, mid='retry')
        self.send(ctx, mid='other')
        self.assertEqual(len(ctx.offers), 2)

    def test_no_id_can_check_in_again_with_distinct_scheduler_key(self):
        ctx = FakeContext()
        self.send(ctx)
        self.now = 160
        self.send(ctx)
        self.assertEqual(len(ctx.offers), 2)
        self.assertNotEqual(ctx.offers[0][1]['key'], ctx.offers[1][1]['key'])

    def test_non_keyword_and_reply_fields(self):
        ctx = FakeContext()
        self.send(ctx, text='hello')
        self.assertFalse(ctx.offers)
        self.send(ctx, text='来了' + 'x' * 250)
        reply = ctx.offers[0][1]
        self.assertEqual((reply['reply_uid'], reply['reply_names']), ('1', ('Alice',)))
        self.assertEqual(len(reply['reply_text']), 200)

    def test_user_and_message_caches_are_bounded(self):
        ctx = FakeContext()
        with patch.object(self.plugin, 'MAX_USERS', 3, create=True), patch.object(self.plugin, 'MAX_MESSAGE_IDS', 3, create=True):
            for i in range(10):
                self.send(ctx, uid=str(i), mid=str(i))
            self.assertLessEqual(len(getattr(self.plugin, '_users', {})), 3)
            self.assertLessEqual(len(getattr(self.plugin, '_messages', {})), 3)
            self.send(ctx, uid='9', mid='new')
            self.assertEqual(len(ctx.offers), 10)
            self.send(ctx, uid='0', mid='0')
            self.assertEqual(len(ctx.offers), 11)


class MarketLicenseTests(unittest.TestCase):
    def test_all_packages_declare_mit_and_ship_license(self):
        root = Path(__file__).resolve().parents[1]
        self.assertEqual((root / 'LICENSE').read_bytes()[:11], b'MIT License')
        for path in sorted((root / 'plugins').glob('*/*/plugin.json')):
            manifest = json.loads(path.read_text(encoding='utf-8'))
            with self.subTest(plugin=manifest['id']):
                self.assertEqual(manifest.get('license'), 'MIT')
                license_file = path.parent / 'LICENSE'
                self.assertTrue(license_file.is_file())
                self.assertEqual(license_file.read_bytes()[:11], b'MIT License')


if __name__ == '__main__':
    unittest.main()
