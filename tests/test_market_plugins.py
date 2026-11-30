"""Market-only regression tests; all OS/process/config fixtures are isolated."""
import importlib.util
import json
import os
from pathlib import Path
import subprocess
import sys
import tempfile
from types import ModuleType, SimpleNamespace
import unittest
from unittest.mock import patch

ROOT = Path(__file__).resolve().parents[1]
STS2 = ROOT / 'plugins/games/game-sts2'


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


class Sts2Tests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.root = Path(self.temp.name).resolve()
        self.env = patch.dict(os.environ, {'APPDATA': str(self.root / 'appdata')})
        self.env.start()
        self.addCleanup(self.env.stop)
        self.modules = patch.dict(sys.modules)
        self.modules.start()
        self.addCleanup(self.modules.stop)
        sys.modules.pop('launcher_paths', None)
        self.mi = load('modinstall', STS2 / 'modinstall.py')
        self.mc = load('market_modconfig_test', STS2 / 'modconfig.py')
        # Isolate the pre-fix implementation too: never probe real Steam/launcher paths.
        for attr, value in {'PROJECT': self.root, 'GAME_CANDIDATES': [],
                            'BUILD_DLL': self.root / 'absent.dll'}.items():
            replacement = patch.object(self.mi, attr, value, create=True)
            replacement.start()
            self.addCleanup(replacement.stop)
        self.proc = patch.object(self.mi.subprocess, 'run', return_value=SimpleNamespace(stdout=b'', returncode=0))
        self.proc.start()
        self.addCleanup(self.proc.stop)

    def fixture(self, name='host', static=True):
        host = self.root / name
        host.mkdir()
        game = host / 'selected-game'
        game.mkdir()
        (game / 'SlayTheSpire2.exe').write_bytes(b'fixture')
        settings = host / 'custom-launcher.json'
        settings.write_text(json.dumps({'paths': {'game': str(game)}}), encoding='utf-8')
        build = host / 'STS2-Agent-dafeiyu/STS2AIAgent/bin/Release/net9.0/STS2AIAgent.dll'
        build.parent.mkdir(parents=True)
        build.write_bytes(b'new-dll')
        mods = game / 'mods'
        mods.mkdir()
        if static:
            (mods / 'STS2AIAgent.pck').write_bytes(b'pck')
            (mods / 'mod_manifest.json').write_text('{}', encoding='utf-8')
        return host, settings, build, mods

    def paths(self, fixture):
        return self.mi.resolve_paths(host_root=fixture[0], settings_path=fixture[1])

    def test_explicit_paths_select_custom_launcher_settings(self):
        f = self.fixture()
        info = self.mi.status(paths=self.paths(f))
        self.assertEqual(info['game_dir'], str(f[3].parent))
        self.assertEqual(info['build_path'], str(f[2]))
        self.assertTrue(info['build_ready'])

    def test_configure_preserves_default_launcher_entry_points(self):
        f = self.fixture()
        self.mi.configure(host_root=f[0], settings_path=f[1])
        self.assertEqual(self.mi.status()['game_dir'], str(f[3].parent))
        self.mc.configure(host_root=f[0], settings_path=f[1])
        result = self.mc.write({'model': 'fixture-model'})
        self.assertTrue(result['ok'])
        self.assertEqual(self.mc.read()['model']['model'], 'fixture-model')
        self.assertEqual(json.loads(f[1].read_text())['paths']['game'], str(f[3].parent))

    def test_unconfigured_does_not_guess_market_or_current_directory(self):
        info = self.mi.status()
        self.assertIsNone(info['game_dir'])
        self.assertFalse(self.mi.install()['ok'])
        self.assertIn('host_root', info['message'])

    def test_legacy_uses_only_already_loaded_launcher_paths(self):
        f = self.fixture()
        sys.modules['launcher_paths'] = SimpleNamespace(BASE=f[0], CONFIG_PATH=f[1])
        self.assertEqual(self.mi.status()['game_dir'], str(f[3].parent))

    def test_missing_static_fails_before_copy_and_reports_every_asset(self):
        f = self.fixture(static=False)
        paths = self.paths(f)
        result = self.mi.install(paths=paths)
        self.assertFalse(result['ok'])
        self.assertEqual(result['missing_static'], ['STS2AIAgent.pck', 'mod_manifest.json'])
        self.assertFalse((f[3] / 'STS2AIAgent.dll').exists())
        self.assertFalse(self.mi.status(paths=paths)['installed'])

    def test_matching_dll_without_static_is_not_current(self):
        f = self.fixture(static=False)
        (f[3] / 'STS2AIAgent.dll').write_bytes(b'new-dll')
        result = self.mi.install(paths=self.paths(f))
        self.assertFalse(result['ok'])
        self.assertFalse(self.mi.status(paths=self.paths(f))['up_to_date'])

    def test_missing_dll_reports_exact_build_path(self):
        f = self.fixture()
        f[2].unlink()
        result = self.mi.install(paths=self.paths(f))
        self.assertFalse(result['ok'])
        self.assertIn(str(f[2]), result['message'])

    def test_success_backup_and_idempotency(self):
        f = self.fixture()
        target = f[3] / 'STS2AIAgent.dll'
        target.write_bytes(b'old-dll')
        result = self.mi.install(paths=self.paths(f))
        self.assertTrue(result['ok'])
        self.assertEqual(target.read_bytes(), b'new-dll')
        self.assertEqual((f[3] / 'STS2AIAgent.dll.bak').read_bytes(), b'old-dll')
        self.assertEqual(self.mi.install(paths=self.paths(f))['action'], 'current')
        self.assertTrue(self.mi.status(paths=self.paths(f))['up_to_date'])

    def test_legacy_manifest_is_preserved(self):
        f = self.fixture()
        (f[3] / 'mod_manifest.json').rename(f[3] / 'mod_id.json')
        self.assertTrue(self.mi.install(paths=self.paths(f))['ok'])
        self.assertTrue((f[3] / 'mod_id.json').is_file())

    def test_running_and_failed_process_check_block_all_writes(self):
        f = self.fixture()
        for response in (SimpleNamespace(stdout=b'SlayTheSpire2.exe', returncode=0), SimpleNamespace(stdout=b'', returncode=1)):
            with self.subTest(response=response), patch.object(self.mi.subprocess, 'run', return_value=response):
                self.assertFalse(self.mi.install(paths=self.paths(f))['ok'])
                self.assertFalse(self.mc.write({'model': 'x'}, paths=self.paths(f))['ok'])
        with patch.object(self.mi.subprocess, 'run', side_effect=subprocess.TimeoutExpired('tasklist', 8)):
            self.assertFalse(self.mi.install(paths=self.paths(f))['ok'])
        self.assertFalse((f[3] / 'STS2AIAgent.dll').exists())
        self.assertFalse((self.root / 'appdata/STS2AIAgent/settings.json').exists())

    def test_resolved_dll_outside_mods_is_rejected_without_symlink_privilege(self):
        f = self.fixture()
        outside = self.root / 'outside.dll'
        outside.write_bytes(b'untouched')
        original_resolve = Path.resolve
        target = f[3] / 'STS2AIAgent.dll'

        def resolved(path, *args, **kwargs):
            return outside if path == target else original_resolve(path, *args, **kwargs)

        with patch.object(Path, 'resolve', autospec=True, side_effect=resolved):
            self.assertFalse(self.mi.install(paths=self.paths(f))['ok'])
        self.assertEqual(outside.read_bytes(), b'untouched')
        self.assertFalse(target.exists())

    def test_two_adapters_do_not_share_launcher_paths(self):
        a, b = self.fixture('a'), self.fixture('b')
        host_api = ModuleType('host.game_api')
        class GameAdapter:
            def __init__(self, ctx):
                self.ctx = ctx
        host_api.GameAdapter = GameAdapter
        sys.modules.update({'host': ModuleType('host'), 'host.game_api': host_api,
                            'game': ModuleType('game'), 'modconfig': self.mc})
        old_path = list(sys.path)
        self.addCleanup(lambda: sys.path.__setitem__(slice(None), old_path))
        adapter = load('market_sts2_plugin_test', STS2 / 'plugin.py')
        first = adapter.create_game(SimpleNamespace(host_root=a[0], settings_path=a[1]))
        second = adapter.create_game(SimpleNamespace(host_root=b[0], settings_path=b[1]))
        self.mi.configure(host_root=b[0], settings_path=b[1])
        self.assertEqual(first.mod_status()['game_dir'], str(a[3].parent))
        self.assertEqual(second.mod_status()['game_dir'], str(b[3].parent))
        self.assertTrue(first.install_mod()['ok'])
        self.assertFalse((b[3] / 'STS2AIAgent.dll').exists())
        legacy = adapter.create_game(SimpleNamespace())
        self.assertEqual(legacy.mod_status()['game_dir'], str(b[3].parent))

    def test_modconfig_handles_bad_shapes_masks_key_and_preserves_other_fields(self):
        f = self.fixture()
        path = self.root / 'appdata/STS2AIAgent/settings.json'
        path.parent.mkdir(parents=True)
        path.write_text(json.dumps({'extra': 42, 'endpoints': {'bad': 1}, 'models': [None]}))
        result = self.mc.write({'apiKey': 'secret-123456', 'model': 'fixture'}, paths=self.paths(f))
        self.assertTrue(result['ok'])
        self.assertNotIn('secret-123456', json.dumps(result))
        self.assertEqual(result['endpoint']['apiKeyTail'], '…3456')
        self.assertEqual(json.loads(path.read_text())['extra'], 42)
        self.assertEqual(self.mc.read(paths=self.paths(f))['path'], str(path))


if __name__ == '__main__':
    unittest.main()
