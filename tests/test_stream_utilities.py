"""Fixed-clock plugin behavior; no live services, sleeps, commands or network.

Breaks caught: premature state commits, reused rejected scheduler keys, replayed
message counts, stale notification bursts, wall-clock jumps and shared sessions.
"""
from __future__ import annotations

import asyncio
import importlib.util
import json
import os
from pathlib import Path
import sys
from types import SimpleNamespace
import unittest
from unittest.mock import patch

ROOT = Path(__file__).resolve().parents[1]
IDS = ('stream-welcome', 'break-reminder', 'chat-milestones')


def load(path, name):
    spec = importlib.util.spec_from_file_location(name, path)
    module = importlib.util.module_from_spec(spec)
    sys.modules[name] = module
    spec.loader.exec_module(module)
    return module


class OfferSink:
    """Exercise the documented offer boundary, including false and exceptions."""
    def __init__(self, *results):
        self.results = list(results)
        self.offers = []

    def offer(self, text, *, kind, priority, key, ttl):
        self.offers.append((text, dict(kind=kind, priority=priority, key=key, ttl=ttl)))
        result = self.results.pop(0) if self.results else True
        if isinstance(result, Exception):
            raise result
        return result


class StreamUtilityTests(unittest.TestCase):
    def setUp(self):
        self.now = 0.0
        clock = patch('time.monotonic', side_effect=lambda: self.now)
        clock.start()
        self.addCleanup(clock.stop)

    def plugin(self, ident, *results):
        path = ROOT / 'plugins/general' / ident / 'plugin.py'
        self.assertTrue(path.is_file(), f'missing utility plugin: {ident}')
        module = load(path, 'round10_' + ident.replace('-', '_'))
        ctx = OfferSink(*results)
        return module, ctx, module.setup(ctx)

    def start(self, hooks, ctx, source='fixture'):
        hooks['on_stream_start'](source, ctx)

    def end(self, hooks, ctx):
        hooks['on_stream_end']('fixture', ctx)

    def tick(self, hooks, ctx, at, wall=None):
        self.now = at
        hooks['on_tick'](wall, ctx)

    def messages(self, hooks, ctx, start=0, count=25):
        for value in range(start, start + count):
            hooks['on_danmaku']({'kind': 'danmaku', 'id': str(value),
                                'uid': '1', 'name': 'fixture', 'text': 'hello'}, ctx)

    def ready(self, ident, ctx, hooks):
        self.start(hooks, ctx)
        if ident == 'chat-milestones':
            self.messages(hooks, ctx)
            return 0
        return 30 if ident == 'stream-welcome' else 2700

    def test_manifest_permissions_and_packaged_license(self):
        for ident in IDS:
            with self.subTest(plugin=ident):
                folder = ROOT / 'plugins/general' / ident
                self.assertTrue((folder / 'plugin.json').is_file(), ident)
                manifest = json.loads((folder / 'plugin.json').read_text(encoding='utf-8'))
                self.assertEqual(manifest['id'], ident)
                self.assertEqual(manifest['type'], 'python')
                self.assertEqual(manifest['apiVersion'], 1)
                self.assertEqual(manifest['permissions'], ['speak'])
                self.assertEqual(manifest['license'], 'MIT')
                self.assertTrue((folder / manifest['entry']).is_file())
                self.assertTrue((folder / manifest['readmeFile']).is_file())
                self.assertTrue((folder / 'LICENSE').is_file())

    def test_no_implicit_session_or_import_side_effects(self):
        for ident in IDS:
            with self.subTest(plugin=ident):
                _, ctx, hooks = self.plugin(ident)
                self.tick(hooks, ctx, 100000)
                if 'on_danmaku' in hooks:
                    self.messages(hooks, ctx)
                    self.tick(hooks, ctx, 100001)
                self.assertEqual(ctx.offers, [])

    def test_welcome_delays_once_and_does_not_reset_on_duplicate_start(self):
        _, ctx, hooks = self.plugin('stream-welcome')
        self.start(hooks, ctx)
        self.tick(hooks, ctx, 29.999)
        self.start(hooks, ctx, 'other-source')
        self.tick(hooks, ctx, 30)
        self.tick(hooks, ctx, 60)
        self.assertEqual(len(ctx.offers), 1)
        self.assertEqual(ctx.offers[0][1]['kind'], 'plugin')

    def test_welcome_expiry_is_not_extended_by_retry(self):
        _, ctx, hooks = self.plugin('stream-welcome', False, False)
        self.start(hooks, ctx)
        self.tick(hooks, ctx, 179)
        self.assertEqual(ctx.offers[0][1]['ttl'], 1)
        self.tick(hooks, ctx, 180)
        self.tick(hooks, ctx, 210)
        self.assertEqual(len(ctx.offers), 1)

    def test_welcome_late_first_tick_drops_stale_greeting(self):
        _, ctx, hooks = self.plugin('stream-welcome')
        self.start(hooks, ctx)
        self.tick(hooks, ctx, 181)
        self.assertEqual(ctx.offers, [])

    def test_welcome_cross_session_cooldown_and_keys(self):
        _, ctx, hooks = self.plugin('stream-welcome')
        self.start(hooks, ctx)
        self.tick(hooks, ctx, 30)
        self.end(hooks, ctx)
        self.now = 40
        self.start(hooks, ctx)
        self.tick(hooks, ctx, 70)
        self.assertEqual(len(ctx.offers), 1)
        self.tick(hooks, ctx, 220)
        self.end(hooks, ctx)
        self.now = 330
        self.start(hooks, ctx)
        self.tick(hooks, ctx, 360)
        self.assertEqual(len(ctx.offers), 2)
        self.assertNotEqual(ctx.offers[0][1]['key'], ctx.offers[1][1]['key'])

    def test_break_interval_boundary_and_duplicate_start(self):
        _, ctx, hooks = self.plugin('break-reminder')
        self.start(hooks, ctx)
        self.tick(hooks, ctx, 2699.999)
        self.start(hooks, ctx)
        self.tick(hooks, ctx, 2700)
        self.tick(hooks, ctx, 2730)
        self.tick(hooks, ctx, 5399.999)
        self.assertEqual(len(ctx.offers), 1)
        self.tick(hooks, ctx, 5400)
        self.assertEqual(len(ctx.offers), 2)

    def test_break_late_ticks_skip_backlog_and_keep_original_deadline(self):
        _, ctx, hooks = self.plugin('break-reminder', False)
        self.start(hooks, ctx)
        self.tick(hooks, ctx, 2879)
        self.assertEqual(ctx.offers[0][1]['ttl'], 1)
        self.tick(hooks, ctx, 2880)
        self.tick(hooks, ctx, 8100 + 181)
        self.assertEqual(len(ctx.offers), 1)
        self.tick(hooks, ctx, 10800)
        self.assertEqual(len(ctx.offers), 2)

    def test_break_coalesces_to_latest_due_slot_without_burst(self):
        _, ctx, hooks = self.plugin('break-reminder')
        self.start(hooks, ctx)
        self.tick(hooks, ctx, 8100)
        self.tick(hooks, ctx, 8100)
        self.assertEqual(len(ctx.offers), 1)
        self.assertEqual(ctx.offers[0][1]['ttl'], 60)

    def test_wall_clock_is_not_the_duration_clock(self):
        for ident in ('stream-welcome', 'break-reminder'):
            with self.subTest(plugin=ident):
                self.now = 0
                _, ctx, hooks = self.plugin(ident)
                due = self.ready(ident, ctx, hooks)
                self.tick(hooks, ctx, due - 1, '2099-01-01')
                self.assertEqual(ctx.offers, [])
                self.tick(hooks, ctx, due, '1900-01-01')
                self.assertEqual(len(ctx.offers), 1)

    def test_rejection_preserves_candidate_and_uses_throttled_fresh_key(self):
        for ident in IDS:
            with self.subTest(plugin=ident):
                self.now = 0
                _, ctx, hooks = self.plugin(ident, False, True)
                due = self.ready(ident, ctx, hooks)
                self.tick(hooks, ctx, due)
                for at in (due, due + 1, due + 29.999):
                    self.tick(hooks, ctx, at)
                self.assertEqual(len(ctx.offers), 1)
                self.tick(hooks, ctx, due + 30)
                self.tick(hooks, ctx, due + 60)
                self.assertEqual(len(ctx.offers), 2)
                first, second = [row[1] for row in ctx.offers]
                self.assertNotEqual(first['key'], second['key'])
                self.assertTrue(first['key'].startswith(ident + ':'))
                self.assertGreater(second['ttl'], 0)
                self.assertLessEqual(second['ttl'], 60)

    def test_exception_propagates_without_committing_candidate_or_cooldown(self):
        for ident in IDS:
            with self.subTest(plugin=ident):
                self.now = 0
                _, ctx, hooks = self.plugin(ident, RuntimeError('fixture'), True)
                due = self.ready(ident, ctx, hooks)
                with self.assertRaisesRegex(RuntimeError, 'fixture'):
                    self.tick(hooks, ctx, due)
                self.tick(hooks, ctx, due + 1)
                self.tick(hooks, ctx, due + 30)
                self.tick(hooks, ctx, due + 31)
                self.assertEqual(len(ctx.offers), 2)
                self.assertNotEqual(ctx.offers[0][1]['key'], ctx.offers[1][1]['key'])

    def test_end_clears_unoffered_or_rejected_candidates(self):
        for ident in IDS:
            with self.subTest(plugin=ident):
                self.now = 0
                _, ctx, hooks = self.plugin(ident, False)
                due = self.ready(ident, ctx, hooks)
                self.tick(hooks, ctx, due)
                self.end(hooks, ctx)
                self.tick(hooks, ctx, due + 30)
                self.assertEqual(len(ctx.offers), 1)

    def test_setup_instances_do_not_share_session_state(self):
        for ident in IDS:
            with self.subTest(plugin=ident):
                self.now = 0
                module, first_ctx, first = self.plugin(ident)
                second_ctx = OfferSink()
                second = module.setup(second_ctx)
                due = self.ready(ident, first_ctx, first)
                self.tick(second, second_ctx, due)
                self.assertEqual(second_ctx.offers, [])
                self.tick(first, first_ctx, due)
                self.assertEqual(len(first_ctx.offers), 1)

    def test_milestone_counts_ids_not_viewers_and_only_offers_on_tick(self):
        _, ctx, hooks = self.plugin('chat-milestones')
        self.start(hooks, ctx)
        self.messages(hooks, ctx, count=24)
        self.tick(hooks, ctx, 0)
        self.assertEqual(ctx.offers, [])
        self.messages(hooks, ctx, start=24, count=1)
        self.assertEqual(ctx.offers, [])
        self.tick(hooks, ctx, 0)
        self.assertEqual(len(ctx.offers), 1)
        self.assertIn('25', ctx.offers[0][0])
        self.assertNotIn('fixture', ctx.offers[0][0])

    def test_milestone_message_replay_does_not_count_again_after_rejection(self):
        _, ctx, hooks = self.plugin('chat-milestones', False, True)
        self.start(hooks, ctx)
        self.messages(hooks, ctx)
        self.tick(hooks, ctx, 0)
        for _ in range(5):
            self.messages(hooks, ctx)
        self.tick(hooks, ctx, 30)
        self.tick(hooks, ctx, 330)
        self.assertEqual(len(ctx.offers), 2)
        self.assertTrue(all('25' in text for text, _ in ctx.offers))

    def test_milestone_filters_missing_id_invalid_kind_and_malformed_input(self):
        _, ctx, hooks = self.plugin('chat-milestones')
        self.start(hooks, ctx)
        bad = [None, [], 'bad', {}, {'kind': 'gift', 'id': 'gift', 'text': 'hello'},
               {'kind': 'danmaku', 'id': None, 'text': 'hi'},
               {'kind': 'danmaku', 'id': True, 'text': 'hi'},
               {'kind': 'danmaku', 'id': [], 'text': 'hi'},
               {'kind': 'danmaku', 'id': ' ', 'text': 'hi'},
               {'kind': 'danmaku', 'id': 'x' * 257, 'text': 'hi'},
               {'kind': 'danmaku', 'id': 'blank', 'text': ' '},
               {'kind': 'danmaku', 'id': 'bad-text', 'text': {}}]
        for item in bad * 30:
            hooks['on_danmaku'](item, ctx)
        self.messages(hooks, ctx, start=1, count=24)
        self.tick(hooks, ctx, 0)
        self.assertEqual(ctx.offers, [])
        hooks['on_danmaku']({'kind': 'danmaku', 'id': 0, 'text': 'ok'}, ctx)
        self.tick(hooks, ctx, 0)
        self.assertEqual(len(ctx.offers), 1)

    def test_milestone_coalesces_burst_to_latest_threshold_and_caps_speech(self):
        _, ctx, hooks = self.plugin('chat-milestones')
        self.start(hooks, ctx)
        self.messages(hooks, ctx, count=1100)
        self.tick(hooks, ctx, 0)
        for at in range(30, 1000, 30):
            self.tick(hooks, ctx, at)
        self.assertEqual(len(ctx.offers), 1)
        self.assertIn('1000', ctx.offers[0][0])

    def test_milestone_notification_cooldown_preserves_fresh_pending(self):
        _, ctx, hooks = self.plugin('chat-milestones')
        self.start(hooks, ctx)
        self.messages(hooks, ctx)
        self.tick(hooks, ctx, 0)
        self.now = 299
        self.messages(hooks, ctx, start=25, count=75)
        self.tick(hooks, ctx, 299)
        self.assertEqual(len(ctx.offers), 1)
        self.tick(hooks, ctx, 300)
        self.assertEqual(len(ctx.offers), 2)
        self.assertIn('100', ctx.offers[1][0])

    def test_milestone_expired_pending_is_dropped_without_freezing_future_thresholds(self):
        _, ctx, hooks = self.plugin('chat-milestones', False, True)
        self.start(hooks, ctx)
        self.messages(hooks, ctx)
        self.tick(hooks, ctx, 119)
        self.assertEqual(ctx.offers[0][1]['ttl'], 1)
        self.tick(hooks, ctx, 120)
        self.tick(hooks, ctx, 200)
        self.assertEqual(len(ctx.offers), 1)
        self.messages(hooks, ctx, start=25, count=75)
        self.tick(hooks, ctx, 200)
        self.assertEqual(len(ctx.offers), 2)
        self.assertIn('100', ctx.offers[1][0])

    def test_milestone_dedup_ttl_boundary_and_non_refreshing_duplicates(self):
        _, ctx, hooks = self.plugin('chat-milestones')
        self.start(hooks, ctx)
        self.messages(hooks, ctx, count=24)
        self.now = 599.999
        self.messages(hooks, ctx, count=24)
        self.tick(hooks, ctx, 599.999)
        self.assertEqual(ctx.offers, [])
        self.now = 600
        self.messages(hooks, ctx, count=1)
        self.tick(hooks, ctx, 600)
        self.assertEqual(len(ctx.offers), 1)

    def test_milestone_full_dedup_cache_sheds_new_ids_not_existing_protection(self):
        module, ctx, hooks = self.plugin('chat-milestones')
        self.start(hooks, ctx)
        with patch.object(module, 'MAX_MESSAGE_IDS', 3):
            self.messages(hooks, ctx, count=100)
            self.messages(hooks, ctx, count=3)
        self.tick(hooks, ctx, 0)
        self.assertEqual(ctx.offers, [])
        self.now = 600
        self.messages(hooks, ctx, start=100, count=21)
        self.tick(hooks, ctx, 600)
        self.assertEqual(ctx.offers, [])
        self.messages(hooks, ctx, start=121, count=1)
        self.tick(hooks, ctx, 600)
        self.assertEqual(len(ctx.offers), 1)

    def test_milestone_new_session_resets_count_and_dedup_but_not_speech_cooldown(self):
        _, ctx, hooks = self.plugin('chat-milestones')
        self.start(hooks, ctx)
        self.messages(hooks, ctx)
        self.tick(hooks, ctx, 0)
        self.end(hooks, ctx)
        self.now = 301
        self.start(hooks, ctx)
        self.messages(hooks, ctx, count=24)
        self.tick(hooks, ctx, 301)
        self.assertEqual(len(ctx.offers), 1)
        self.messages(hooks, ctx, start=24, count=1)
        self.tick(hooks, ctx, 301)
        self.assertEqual(len(ctx.offers), 2)
        self.assertNotEqual(ctx.offers[0][1]['key'], ctx.offers[1][1]['key'])


HOST_ROOT = os.environ.get('DAFEIYU_HOST_ROOT')


@unittest.skipUnless(HOST_ROOT, 'set DAFEIYU_HOST_ROOT for real host scheduler/runtime tests')
class HostUtilityContractTests(unittest.TestCase):
    """Use real host classes; patch enumeration only, never install or enable."""
    plugin = StreamUtilityTests.plugin
    start = StreamUtilityTests.start
    end = StreamUtilityTests.end
    tick = StreamUtilityTests.tick
    messages = StreamUtilityTests.messages
    ready = StreamUtilityTests.ready

    def setUp(self):
        StreamUtilityTests.setUp(self)
        host = Path(HOST_ROOT)
        if (host / 'dafeiyu-vtuber').is_dir():
            host /= 'dafeiyu-vtuber'
        before = list(sys.path)
        sys.path.insert(0, str(host))
        self.addCleanup(lambda: sys.path.__setitem__(slice(None), before))
        from host.scheduler import Scheduler
        from host.plugins import PluginContext, PluginManager
        self.Scheduler, self.Context, self.Manager = Scheduler, PluginContext, PluginManager

    def scheduler(self):
        return self.Scheduler({'dedupe_seconds': 300, 'queue_size': 1,
                               'topic_ttl_seconds': 180}, clock=lambda: self.now)

    def test_real_queue_rejection_seen_key_does_not_block_retry(self):
        for ident in IDS:
            with self.subTest(plugin=ident):
                self.now = 0
                module, _, _ = self.plugin(ident)
                scheduler = self.scheduler()
                manager = SimpleNamespace(scheduler=scheduler, hub=None, memory=None)
                ctx = self.Context(manager, {'id': ident, 'permissions': ['speak']})
                hooks = module.setup(ctx)
                due = self.ready(ident, ctx, hooks)
                self.now = due
                self.assertTrue(scheduler.offer('priority fixture', priority=1, key='busy', ttl=10))
                self.tick(hooks, ctx, due)
                self.assertEqual([t.text for t in scheduler.queue], ['priority fixture'])
                self.tick(hooks, ctx, due + 30)
                self.assertEqual(len(scheduler.queue), 1)
                self.assertTrue(scheduler.queue[0].key.startswith(ident + ':'))
                self.assertGreater(scheduler.queue[0].expires, due + 30)
                self.assertLessEqual(scheduler.queue[0].expires, due + 90)

    def test_accepted_then_expired_or_evicted_is_not_reoffered(self):
        for ident in IDS:
            with self.subTest(plugin=ident):
                self.now = 0
                module, _, _ = self.plugin(ident)
                scheduler = self.scheduler()
                ctx = self.Context(SimpleNamespace(scheduler=scheduler, hub=None, memory=None),
                                   {'id': ident, 'permissions': ['speak']})
                hooks = module.setup(ctx)
                due = self.ready(ident, ctx, hooks)
                self.tick(hooks, ctx, due)
                self.assertEqual(len(scheduler.queue), 1)
                scheduler.offer('urgent', priority=0, key='urgent', ttl=10)
                self.tick(hooks, ctx, due + 30)
                scheduler.purge()
                self.assertEqual(scheduler.queue, [])

    def test_real_runtime_loads_speak_only_setup_hooks_and_isolates_failure(self):
        from host import plugin_market
        from host import plugins as runtime
        scheduler = self.scheduler()
        hub = SimpleNamespace(status={})
        manifests = [json.loads((ROOT / 'plugins/general' / ident / 'plugin.json').read_text(encoding='utf-8'))
                     for ident in IDS]
        items = [{'path': str(ROOT / 'plugins/general' / m['id']),
                  'manifest': m, 'enabled': True} for m in manifests]
        with patch.object(plugin_market, 'enabled_plugins', return_value=items), \
                patch.object(plugin_market, 'installed_plugins', return_value=items, create=True), \
                patch.object(plugin_market, 'runtime_signature', return_value='fixture', create=True):
            manager = self.Manager(scheduler=scheduler, hub=hub).load()
        self.assertEqual({p['id'] for p in manager.plugins}, set(IDS))
        for plugin in manager.plugins:
            self.assertTrue(plugin['ctx'].restricted)
            self.assertIsNone(plugin['ctx'].scheduler)
            self.assertIsNone(plugin['ctx'].memory)
        asyncio.run(manager.on_stream_start('fixture'))
        self.now = 30
        with patch.object(scheduler, 'offer', side_effect=RuntimeError('fixture')), \
                self.assertLogs(runtime.log.name, level='WARNING'):
            asyncio.run(manager.on_tick())
        self.now = 60
        asyncio.run(manager.on_tick())
        self.assertEqual(len(scheduler.queue), 1)
        self.assertTrue(scheduler.queue[0].key.startswith('stream-welcome:'))


if __name__ == '__main__':
    unittest.main()
