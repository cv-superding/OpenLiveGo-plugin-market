"""Execute CI validation against temporary artifacts; never execute package code."""
from __future__ import annotations

import copy
import hashlib
import json
import os
from pathlib import Path
import re
import subprocess
import sys
import tempfile
import textwrap
import unittest
import zipfile

ROOT = Path(__file__).resolve().parents[1]
WORKFLOW = ROOT / '.github/workflows/check.yml'
TRUCK_TEST = ROOT / 'tests/tests_game_ets2_ats.py'
TYPES = ('python', 'game', 'persona', 'theme', 'startup')
RAW = 'https://raw.githubusercontent.com/cv-superding/DaFeiYu-Live-Plugin-market/main/'


def verifier():
    # Run the exact embedded Python the CI step runs, not a mirrored validator.
    workflow = WORKFLOW.read_text(encoding='utf-8')
    match = re.search(r"python -B - <<'PY'\n(.*?)\n[ ]+PY(?:\n|$)", workflow, re.S)
    if match is None:
        raise AssertionError('CI package verifier heredoc is missing')
    return textwrap.dedent(match.group(1))


class CiArtifactTests(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.root = Path(temp.name)
        self.source = self.root / 'source'
        self.source.mkdir()

    def release(self, count=19, *, without=None, packed_id=None, unsafe_member=False):
        source = {}
        for i in range(count):
            kind = TYPES[i % len(TYPES)]
            if kind == without:
                continue
            ident = f'fixture-{i:02}'
            folder = self.source / 'plugins' / kind / ident
            folder.mkdir(parents=True)
            manifest = {'id': ident, 'name': ident, 'version': '1.0.0',
                        'apiVersion': 1, 'type': kind}
            entry = 'plugin.py' if kind in ('python', 'game') else 'payload.md' if kind == 'persona' else 'payload.json'
            manifest['entry' if kind in ('python', 'game') else 'file'] = entry
            if kind == 'game':
                manifest['game'] = {'kind': ident, 'name': ident, 'capabilities': []}
            (folder / 'plugin.json').write_text(json.dumps(manifest), encoding='utf-8')
            # A package entry must never execute as part of catalog verification.
            (folder / entry).write_text('raise AssertionError("package executed")\n'
                                       if entry.endswith('.py') else '{}', encoding='utf-8')
            source[ident] = (folder, manifest)
        for suffix in ('a', 'b'):
            output = self.root / ('market-build-' + suffix)
            output.mkdir()
            items = []
            for ident, (folder, manifest) in source.items():
                packed = copy.deepcopy(manifest)
                if packed_id is not None and ident == 'fixture-00':
                    packed['id'] = packed_id
                import io
                stream = io.BytesIO()
                with zipfile.ZipFile(stream, 'w', zipfile.ZIP_STORED) as archive:
                    files = {f.name: f.read_bytes() for f in folder.iterdir()}
                    files['plugin.json'] = json.dumps(packed).encode('utf-8')
                    if unsafe_member and ident == 'fixture-00':
                        files['../escaped.txt'] = b'fixture'
                    for name, data in sorted(files.items()):
                        info = zipfile.ZipInfo(name, date_time=(1980, 1, 1, 0, 0, 0))
                        info.create_system = 3
                        info.external_attr = 0o100644 << 16
                        archive.writestr(info, data)
                data = stream.getvalue()
                digest = hashlib.sha256(data).hexdigest()
                package = f'dist/{ident}/1.0.0/{digest}.zip'
                path = output / package
                path.parent.mkdir(parents=True)
                path.write_bytes(data)
                items.append({**manifest, 'package': package, 'sha256': digest, 'download': RAW + package})
            (output / 'catalog.json').write_text(json.dumps({'schema': 1, 'plugins': items}), encoding='utf-8')
        return source

    def mutate_catalogs(self, transform):
        for suffix in ('a', 'b'):
            path = self.root / ('market-build-' + suffix) / 'catalog.json'
            data = json.loads(path.read_text(encoding='utf-8'))
            transform(data)
            path.write_text(json.dumps(data), encoding='utf-8')

    def check(self):
        return subprocess.run([sys.executable, '-I', '-B', '-c', verifier()], cwd=self.source,
                              env={**os.environ, 'RUNNER_TEMP': str(self.root)},
                              capture_output=True, text=True, encoding='utf-8', timeout=20)

    def test_accepts_nineteen_packages_without_executing_entries(self):
        self.release()
        result = self.check()
        self.assertEqual(result.returncode, 0, result.stdout + result.stderr)
        self.assertIn('19', result.stdout)

    def test_adding_a_twentieth_source_requires_no_ci_count_change(self):
        self.release(count=20)
        result = self.check()
        self.assertEqual(result.returncode, 0, result.stdout + result.stderr)
        self.assertIn('20', result.stdout)

    def test_missing_required_type_is_rejected_even_if_catalog_matches_sources(self):
        self.release(without='startup')
        self.assertNotEqual(self.check().returncode, 0)

    def test_missing_catalog_source_is_rejected(self):
        self.release()
        self.mutate_catalogs(lambda c: c['plugins'].pop())
        self.assertNotEqual(self.check().returncode, 0)

    def test_duplicate_catalog_identity_is_rejected(self):
        self.release()
        self.mutate_catalogs(lambda c: c['plugins'].append(c['plugins'][0]))
        self.assertNotEqual(self.check().returncode, 0)

    def test_zip_manifest_identity_cannot_differ_from_source_and_catalog(self):
        self.release(packed_id='other-plugin')
        self.assertNotEqual(self.check().returncode, 0)

    def test_reproducibility_and_digest_are_checked(self):
        self.release()
        archive = next((self.root / 'market-build-b').rglob('*.zip'))
        archive.write_bytes(b'not the same artifact')
        self.assertNotEqual(self.check().returncode, 0)

    def test_zip_paths_must_stay_inside_package(self):
        self.release(unsafe_member=True)
        self.assertNotEqual(self.check().returncode, 0)


class TruckDiscoveryTests(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.root = Path(temp.name)
        self.market = self.root / 'market'
        tests = self.market / 'tests'
        tests.mkdir(parents=True)
        (tests / 'tests_game_ets2_ats.py').write_text(TRUCK_TEST.read_text(encoding='utf-8'), encoding='utf-8')
        for kind, game in (('ets2', 'ETS2'), ('ats', 'ATS')):
            folder = self.market / 'plugins/games' / ('game-' + kind)
            (folder / 'fixtures').mkdir(parents=True)
            manifest = {'id': 'game-' + kind, 'type': 'game', 'apiVersion': 1,
                        'entry': 'plugin.py', 'game': {'kind': kind, 'capabilities': []}}
            (folder / 'plugin.json').write_text(json.dumps(manifest), encoding='utf-8')
            (folder / 'plugin.py').write_text('raise AssertionError("must stay static")\n', encoding='utf-8')
            (folder / 'fixtures/telemetry.json').write_text(json.dumps({'game': {'gameName': game}}), encoding='utf-8')

    def host_fixture(self, *, with_http=False):
        host_root = self.root / 'host-fixture'
        package = host_root / 'host'
        package.mkdir(parents=True)
        for name, body in {
                '__init__': '', 'config': 'def load_config(): pass\n',
                'game_api': 'class GameAdapter: pass\nclass GameContext: pass\n',
                'plugins': 'class PluginManager: pass\n', 'safety': 'class Safety: pass\n',
                'scheduler': 'class Scheduler: pass\n'}.items():
            (package / (name + '.py')).write_text(body, encoding='utf-8')
        if with_http:
            package = host_root / 'aiohttp'
            package.mkdir()
            (package / '__init__.py').write_text('', encoding='utf-8')
            (package / 'web.py').write_text('', encoding='utf-8')
        return host_root

    def run_fixture(self, *, blocked=('host', 'aiohttp'), host_root=None, polluted=False):
        code = '''
import importlib.abc
import importlib.util
import json
import os
from pathlib import Path
import sys
import types
import unittest
BLOCKED = json.loads(os.environ['BLOCKED_IMPORTS'])
class Blocker(importlib.abc.MetaPathFinder):
    def find_spec(self, fullname, path=None, target=None):
        if fullname.split('.')[0] in BLOCKED:
            raise ModuleNotFoundError(fullname, name=fullname.split('.')[0])
sys.meta_path.insert(0, Blocker())
if os.environ.get('POLLUTED') == '1':
    for name in ('host', 'host.config', 'host.game_api', 'host.scheduler'):
        sys.modules[name] = types.ModuleType(name)
    http = types.ModuleType('aiohttp')
    http.web = types.ModuleType('aiohttp.web')
    sys.modules['aiohttp'] = http
source = Path('tests/tests_game_ets2_ats.py')
spec = importlib.util.spec_from_file_location('tests_game_ets2_ats', source)
module = importlib.util.module_from_spec(spec)
sys.modules[spec.name] = module
spec.loader.exec_module(module)
if os.environ.get('POLLUTED') == '1':
    assert module.RUNTIME_AVAILABLE, module.RUNTIME_SKIP_REASON
    import host
    assert Path(host.__file__).resolve().is_relative_to(Path(os.environ['DAFEIYU_HOST_ROOT']).resolve())
    assert not getattr(module.AdapterTests, '__unittest_skip__', False)
    assert not getattr(module.ReaderTests, '__unittest_skip__', False)
    assert Path(module.web.__file__).resolve().is_relative_to(Path(os.environ['DAFEIYU_HOST_ROOT']).resolve() / 'aiohttp')
    print(json.dumps({'runtime_available': True}))
else:
    # Default discover pattern must collect tests_* as well as test_* modules.
    suite = unittest.defaultTestLoader.discover('tests')
    result = unittest.TextTestRunner(verbosity=1).run(suite)
    static = [t for t, _ in result.skipped if '.PackageTests.' in t.id()]
    print(json.dumps({'tests': result.testsRun, 'skipped': len(result.skipped),
                      'static_skipped': len(static), 'ok': result.wasSuccessful(),
                      'runtime_available': module.RUNTIME_AVAILABLE,
                      'skip_reason': module.RUNTIME_SKIP_REASON}))
    sys.exit(not result.wasSuccessful())
'''
        env = {key: value for key, value in os.environ.items()
               if key not in ('DAFEIYU_HOST_ROOT', 'DAFEIYU_PLUGIN_MARKET', 'PYTHONPATH')}
        env.update(BLOCKED_IMPORTS=json.dumps(blocked), POLLUTED='1' if polluted else '0')
        if host_root:
            env['DAFEIYU_HOST_ROOT'] = str(host_root)
        return subprocess.run([sys.executable, '-I', '-B', '-c', code], cwd=self.market,
                              env=env, capture_output=True, text=True, encoding='utf-8', timeout=20)

    def test_clean_market_without_host_and_http_dependency_collects_static_tests(self):
        result = self.run_fixture()
        self.assertEqual(result.returncode, 0, result.stdout + result.stderr)
        data = json.loads(result.stdout.strip().splitlines()[-1])
        self.assertGreater(data['skipped'], 0)
        self.assertGreater(data['tests'], data['skipped'])
        self.assertEqual(data['static_skipped'], 0)

    def test_static_package_contract_is_not_hidden_by_missing_runtime_dependencies(self):
        manifest = self.market / 'plugins/games/game-ets2/plugin.json'
        data = json.loads(manifest.read_text(encoding='utf-8'))
        data['game']['kind'] = 'wrong-game'
        manifest.write_text(json.dumps(data), encoding='utf-8')
        result = self.run_fixture()
        self.assertNotEqual(result.returncode, 0)
        self.assertNotIn('Failed to import test module', result.stderr)
        self.assertIn('FAIL', result.stderr)

    def test_host_without_aiohttp_skips_runtime_but_not_static_tests(self):
        result = self.run_fixture(blocked=('aiohttp',), host_root=self.host_fixture())
        self.assertEqual(result.returncode, 0, result.stdout + result.stderr)
        data = json.loads(result.stdout.strip().splitlines()[-1])
        self.assertFalse(data['runtime_available'])
        self.assertIn('aiohttp', data['skip_reason'])
        self.assertGreater(data['skipped'], 0)
        self.assertGreater(data['tests'], data['skipped'])
        self.assertEqual(data['static_skipped'], 0)

    def test_static_fixture_identity_is_checked_without_runtime(self):
        fixture = self.market / 'plugins/games/game-ats/fixtures/telemetry.json'
        fixture.write_text(json.dumps({'game': {'gameName': 'ETS2'}}), encoding='utf-8')
        result = self.run_fixture()
        self.assertNotEqual(result.returncode, 0)
        self.assertNotIn('Failed to import test module', result.stderr)
        self.assertIn('FAIL', result.stderr)

    def test_static_entry_syntax_is_checked_without_executing_entry(self):
        entry = self.market / 'plugins/games/game-ets2/plugin.py'
        entry.write_text('def broken(:\n', encoding='utf-8')
        result = self.run_fixture()
        self.assertNotEqual(result.returncode, 0)
        self.assertNotIn('Failed to import test module', result.stderr)
        self.assertIn('SyntaxError', result.stderr)

    def test_explicit_host_is_loaded_from_disk_instead_of_leaked_stub(self):
        host_root = self.host_fixture(with_http=True)
        result = self.run_fixture(blocked=(), host_root=host_root, polluted=True)
        self.assertEqual(result.returncode, 0, result.stdout + result.stderr)


if __name__ == '__main__':
    unittest.main()
