"""Static data-package checks; payloads are never imported or executed."""
from __future__ import annotations

import hashlib
import importlib.util
import json
import os
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile
import unittest
import zipfile

from test_build_catalog import make_png

SCRIPT = Path(__file__).resolve().parents[1] / 'tools' / 'build_catalog.py'
SPEC = importlib.util.spec_from_file_location('market_data_builder', SCRIPT)
builder = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(builder)

THEME_KEYS = {
    'bg', 'sidebar', 'surface', 'sunk', 'sunk-2',
    'line', 'line-soft', 'line-strong',
    'text', 'text-2', 'text-3',
    'accent', 'accent-hover', 'accent-soft', 'accent-line',
    'ok', 'ok-soft', 'ok-line', 'warn', 'warn-soft', 'warn-line',
    'bad', 'bad-soft', 'bad-line',
}

PALETTES = {
    'theme-default': {
        'bg': '#f4f5f7', 'sidebar': '#fbfbfc', 'surface': '#ffffff', 'sunk': '#f3f4f6', 'sunk-2': '#eceef2',
        'line': '#e3e5e9', 'line-soft': '#edeef1', 'line-strong': '#ccd0d7',
        'text': '#14161a', 'text-2': '#4a505c', 'text-3': '#626a79',
        'accent': '#2b5cd9', 'accent-hover': '#2249b8', 'accent-soft': '#edf1fd', 'accent-line': '#c9d6f8',
        'ok': '#0d7a52', 'ok-soft': '#e7f5ee', 'ok-line': '#c6e6d6',
        'warn': '#8a5a00', 'warn-soft': '#fbf2dd', 'warn-line': '#eddcb6',
        'bad': '#b3261e', 'bad-soft': '#fceceb', 'bad-line': '#f2cdc9',
    },
    'theme-dark': {
        'bg': '#111318', 'sidebar': '#181b22', 'surface': '#20242d', 'sunk': '#282d37', 'sunk-2': '#313744',
        'line': '#414956', 'line-soft': '#343b46', 'line-strong': '#596374',
        'text': '#f5f7fa', 'text-2': '#d5dae3', 'text-3': '#bac3d0',
        'accent': '#96b8ff', 'accent-hover': '#b9d0ff', 'accent-soft': '#182940', 'accent-line': '#425c81',
        'ok': '#7fddb0', 'ok-soft': '#142c23', 'ok-line': '#3d745c',
        'warn': '#f3cc7a', 'warn-soft': '#302812', 'warn-line': '#88713d',
        'bad': '#ffaaa0', 'bad-soft': '#38211f', 'bad-line': '#8a514a',
    },
    'theme-forest': {
        'bg': '#f0f4ef', 'sidebar': '#f7faf5', 'surface': '#ffffff', 'sunk': '#e6eee4', 'sunk-2': '#dce7d9',
        'line': '#ccd9c9', 'line-soft': '#dde7db', 'line-strong': '#b7c9b3',
        'text': '#17241b', 'text-2': '#314438', 'text-3': '#465c4d',
        'accent': '#195b3d', 'accent-hover': '#10482f', 'accent-soft': '#e2efe6', 'accent-line': '#bbd6c5',
        'ok': '#0d6744', 'ok-soft': '#e1f4ea', 'ok-line': '#b6ddc7',
        'warn': '#775000', 'warn-soft': '#fff1d1', 'warn-line': '#e6ca8f',
        'bad': '#98231a', 'bad-soft': '#ffebe7', 'bad-line': '#e6b5ae',
    },
    'theme-high-contrast': {
        'bg': '#ffffff', 'sidebar': '#f8f8f8', 'surface': '#ffffff', 'sunk': '#ececec', 'sunk-2': '#dfdfdf',
        'line': '#555555', 'line-soft': '#777777', 'line-strong': '#222222',
        'text': '#000000', 'text-2': '#111111', 'text-3': '#222222',
        'accent': '#003cc7', 'accent-hover': '#002a8f', 'accent-soft': '#d9e4ff', 'accent-line': '#395bae',
        'ok': '#006037', 'ok-soft': '#d6f4e4', 'ok-line': '#41815f',
        'warn': '#674300', 'warn-soft': '#fff0bc', 'warn-line': '#80621c',
        'bad': '#b00000', 'bad-soft': '#ffdddd', 'bad-line': '#8c0000',
    },
}

STARTUPS = {
    'startup-preview': {'schema': 1, 'hostMode': 'preview', 'openPreview': True},
    'startup-live-preview': {'schema': 1, 'hostMode': 'live', 'openObs': True, 'openPreview': True},
    'startup-radio': {'schema': 1, 'hostMode': 'live', 'openObs': False, 'openPreview': False},
}


def contrast(left: str, right: str) -> float:
    def luminance(color):
        channels = [int(color[index:index + 2], 16) / 255 for index in (1, 3, 5)]
        linear = [value / 12.92 if value <= 0.04045 else ((value + 0.055) / 1.055) ** 2.4
                  for value in channels]
        return sum(value * weight for value, weight in zip(linear, (0.2126, 0.7152, 0.0722)))
    light, dark = sorted((luminance(left), luminance(right)), reverse=True)
    return (light + 0.05) / (dark + 0.05)


def make_manifest(plugin_id, kind, filename, **extra):
    value = {'id': plugin_id, 'name': plugin_id, 'version': '1.0.0', 'apiVersion': 1,
             'author': 'fixture', 'description': 'Static data fixture', 'type': kind,
             'tags': ['data'], 'file': filename}
    value.update(extra)
    return value


def populate(root: Path):
    for plugin_id, tokens in PALETTES.items():
        folder = root / 'plugins' / 'themes' / plugin_id
        folder.mkdir(parents=True)
        (folder / 'plugin.json').write_text(json.dumps(make_manifest(plugin_id, 'theme', 'theme.json')),
                                            encoding='utf-8')
        (folder / 'theme.json').write_text(json.dumps({'schema': 1, 'tokens': tokens}), encoding='utf-8')
    for plugin_id, payload in STARTUPS.items():
        folder = root / 'plugins' / 'startup' / plugin_id
        folder.mkdir(parents=True)
        (folder / 'plugin.json').write_text(json.dumps(make_manifest(plugin_id, 'startup', 'startup.json')),
                                            encoding='utf-8')
        (folder / 'startup.json').write_text(json.dumps(payload), encoding='utf-8')


class DataPluginCatalogTests(unittest.TestCase):
    def setUp(self):
        temporary = tempfile.TemporaryDirectory()
        self.addCleanup(temporary.cleanup)
        self.root = Path(temporary.name) / 'market'
        populate(self.root)
        tools = self.root / 'tools'
        tools.mkdir()
        shutil.copyfile(SCRIPT, tools / 'build_catalog.py')
        helper = SCRIPT.with_name('plugin_data.py')
        if helper.exists():
            shutil.copyfile(helper, tools / helper.name)

    def test_seven_theme_and_startup_packages_validate_with_exact_schemas(self):
        try:
            validated = builder.validate_all(self.root)
        except builder.ValidationError as exc:
            self.fail(f'Valid theme/startup packages were rejected: {exc}')
        manifests = {manifest['id']: (manifest, files) for manifest, files, _ in validated}
        self.assertEqual(set(manifests), set(PALETTES) | set(STARTUPS))
        for plugin_id, expected in PALETTES.items():
            manifest, files = manifests[plugin_id]
            self.assertEqual(manifest['type'], 'theme')
            self.assertEqual(manifest['apiVersion'], 1)
            self.assertEqual(manifest['version'], '1.0.0')
            self.assertEqual(set(files), {'plugin.json', 'theme.json'})
            payload = json.loads(files['theme.json'].read_text(encoding='utf-8'))
            self.assertEqual(payload, {'schema': 1, 'tokens': expected})
            self.assertEqual(set(payload['tokens']), THEME_KEYS)
            for foreground in ('text', 'text-2', 'text-3'):
                for background in ('bg', 'sidebar', 'surface', 'sunk', 'sunk-2',
                                   'accent-soft', 'ok-soft', 'warn-soft', 'bad-soft'):
                    self.assertGreaterEqual(contrast(expected[foreground], expected[background]), 4.5,
                                            (plugin_id, foreground, background))
            for foreground, background in (
                ('accent', 'accent-soft'), ('accent-hover', 'accent-soft'),
                ('ok', 'ok-soft'), ('warn', 'warn-soft'), ('bad', 'bad-soft'),
                ('accent', 'surface'), ('ok', 'surface'), ('warn', 'surface'), ('bad', 'surface'),
            ):
                self.assertGreaterEqual(contrast(expected[foreground], expected[background]), 4.5,
                                        (plugin_id, foreground, background))
            on_accent = max(('#ffffff', '#000000'), key=lambda color: contrast(color, expected['accent']))
            self.assertGreaterEqual(contrast(on_accent, expected['accent']), 4.5, (plugin_id, 'button/accent'))
            self.assertGreaterEqual(contrast(on_accent, expected['accent-hover']), 4.5,
                                    (plugin_id, 'button/accent-hover'))
        for plugin_id, expected in STARTUPS.items():
            manifest, files = manifests[plugin_id]
            self.assertEqual(manifest['type'], 'startup')
            self.assertEqual(manifest['apiVersion'], 1)
            self.assertEqual(manifest['version'], '1.0.0')
            self.assertEqual(set(files), {'plugin.json', 'startup.json'})
            payload = json.loads(files['startup.json'].read_text(encoding='utf-8'))
            self.assertEqual(payload, expected)

    def test_data_manifest_execution_fields_and_non_json_payload_members_are_rejected(self):
        for field, value in (('entry', 'payload.py'), ('requirements', ['requests']),
                             ('permissions', ['speak'])):
            with self.subTest(field=field):
                fixture = Path(tempfile.mkdtemp()) / 'market'
                self.addCleanup(shutil.rmtree, fixture.parent, True)
                populate_single(fixture, field=field, extra=value)
                with self.assertRaises(builder.ValidationError):
                    builder.validate_all(fixture)
        for filename in ('payload.py', 'plugin.py', 'module.css', 'payload.json'):
            with self.subTest(member=filename):
                fixture = Path(tempfile.mkdtemp()) / 'market'
                self.addCleanup(shutil.rmtree, fixture.parent, True)
                populate_single(fixture, extra_file=filename)
                with self.assertRaises(builder.ValidationError):
                    builder.validate_all(fixture)

    def test_theme_and_startup_allow_only_the_declared_icon_member(self):
        image = make_png()
        for kind in ('theme', 'startup'):
            with self.subTest(kind=kind):
                fixture = Path(tempfile.mkdtemp()) / 'market'
                self.addCleanup(shutil.rmtree, fixture.parent, True)
                payload = {'schema': 1, 'hostMode': 'preview'} if kind == 'startup' else None
                populate_single(fixture, kind=kind, field='icon', extra='icon.png', payload=payload)
                folder = next((fixture / 'plugins').rglob('plugin.json')).parent
                (folder / 'icon.png').write_bytes(image)
                output = fixture.parent / 'output'
                try:
                    count = builder.build(fixture, output)
                except builder.ValidationError as exc:
                    self.fail(f'Valid declared data icon was rejected: {exc}')
                self.assertEqual(count, 1)
                item = json.loads((output / 'catalog.json').read_text(encoding='utf-8'))['plugins'][0]
                self.assertEqual(item['icon'], 'icon.png')
                self.assertTrue(item['icon_data'].startswith('data:image/png;base64,'))
                self.assertFalse({'entry', 'requirements', 'permissions'} & set(item))
                with zipfile.ZipFile(output / item['package']) as archive:
                    self.assertEqual(set(archive.namelist()), {'plugin.json', 'theme.json', 'icon.png'})
                    self.assertEqual(archive.read('icon.png'), image)
                for name in ('extra.png', 'payload.py', 'style.css', 'icon.svg', 'contact-sheet.jpg'):
                    with self.subTest(member=name):
                        (folder / name).write_bytes(image)
                        with self.assertRaises(builder.ValidationError):
                            builder.validate_all(fixture)
                        (folder / name).unlink()

    def test_data_icon_member_requires_declaration_and_cannot_enable_urls_or_execution(self):
        path = self.root / 'plugins/themes/theme-default/plugin.json'
        manifest = json.loads(path.read_text(encoding='utf-8'))
        (path.parent / 'icon.png').write_bytes(make_png())
        with self.assertRaises(builder.ValidationError):
            builder.validate_all(self.root)
        for key, value in (('entry', ''), ('requirements', []), ('permissions', []),
                           ('url', 'https://example.test/payload.json'),
                           ('icon_data', 'data:image/png;base64,AAAA')):
            with self.subTest(field=key):
                path.write_text(json.dumps({**manifest, 'icon': 'icon.png', key: value}), encoding='utf-8')
                with self.assertRaises(builder.ValidationError):
                    builder.validate_all(self.root)

    def test_data_payload_schema_paths_duplicates_and_size_are_rejected(self):
        cases = (
            ('wrong schema', b'{"schema":2,"tokens":{}}'),
            ('python entry', b'{"schema":1,"tokens":{},"entry":"evil.py"}'),
            ('duplicate key', b'{"schema":1,"tokens":{"accent":"#111111","accent":"#222222"}}'),
            ('oversized', b'{"schema":1,"tokens":{}}' + b' ' * 32768),
            ('bad encoding', b'\xff\xfe'),
        )
        for name, raw in cases:
            with self.subTest(name=name):
                fixture = Path(tempfile.mkdtemp()) / 'market'
                self.addCleanup(shutil.rmtree, fixture.parent, True)
                populate_single(fixture)
                (fixture / 'plugins/themes/theme-fixture/theme.json').write_bytes(raw)
                with self.assertRaises(builder.ValidationError):
                    builder.validate_all(fixture)

    def test_theme_schema_and_foreground_contrast_match_host_allowlist(self):
        for payload in (
            {'schema': 1, 'tokens': {'text': '#ffffff'}},
            {'schema': 1, 'tokens': {'accent': 'url(https://example.test/a)'}},
            {'schema': 1, 'tokens': {'text-4': '#000000'}},
            {'schema': 1, 'tokens': {'accent': '#123'}},
            {'schema': 1, 'tokens': {'accent': '#00000080'}},
            {'schema': 1, 'tokens': {'accent': ['#123456']}},
            {'schema': 1, 'tokens': []},
            {'schema': True, 'tokens': {}},
        ):
            with self.subTest(payload=payload):
                path = self.root / 'plugins/themes/theme-default/theme.json'
                path.write_text(json.dumps(payload), encoding='utf-8')
                with self.assertRaises(builder.ValidationError):
                    builder.validate_all(self.root)

    def test_data_manifest_rejects_empty_execution_fields_and_unknown_keys(self):
        for field, value in (('entry', ''), ('requirements', []), ('permissions', []),
                             ('command', 'touch marker'), ('game', {}), ('url', 'https://example.test')):
            with self.subTest(field=field):
                fixture = Path(tempfile.mkdtemp()) / 'market'
                self.addCleanup(shutil.rmtree, fixture.parent, True)
                populate_single(fixture, field=field, extra=value)
                with self.assertRaises(builder.ValidationError):
                    builder.validate_all(fixture)

    def test_data_payload_accepts_exactly_32_kib_then_rejects_one_more_byte(self):
        path = self.root / 'plugins/themes/theme-default/theme.json'
        raw = b'{"schema":1,"tokens":{}}'
        path.write_bytes(raw + b' ' * (32768 - len(raw)))
        self.assertEqual(len(builder.validate_all(self.root)), 7)
        path.write_bytes(raw + b' ' * (32769 - len(raw)))
        with self.assertRaises(builder.ValidationError):
            builder.validate_all(self.root)

    def test_payload_changed_after_validation_is_rejected_before_packaging(self):
        validated = builder.validate_all(self.root)
        (self.root / 'plugins/themes/theme-default/theme.json').write_text(
            '{"schema":1,"tokens":{},"script":"never execute"}', encoding='utf-8')
        with self.assertRaises(builder.ValidationError):
            builder.prepare_releases(validated)

    def test_file_path_must_be_relative_posix_json_reference(self):
        path = self.root / 'plugins/themes/theme-default/plugin.json'
        original = json.loads(path.read_text(encoding='utf-8'))
        for value in ('../outside.json', '/outside.json', 'C:/outside.json',
                      'nested/../../outside.json', 'nested\\theme.json', 'theme.py', '', 'missing.json'):
            with self.subTest(file=value):
                path.write_text(json.dumps({**original, 'file': value}), encoding='utf-8')
                with self.assertRaises(builder.ValidationError):
                    builder.validate_all(self.root)

    def test_invalid_startup_actions_are_rejected(self):
        for payload in (
            {'schema': True, 'hostMode': 'preview', 'openObs': True},
            {'schema': 1, 'hostMode': 'none', 'openPreview': False},
            {'schema': 1, 'hostMode': 'live', 'openPreview': 1},
            {'schema': 1, 'hostMode': 'launch', 'openObs': False},
            {'schema': 1, 'hostMode': 'live', 'openObs': False, 'openPreview': False,
             'openGame': True},
        ):
            with self.subTest(payload=payload):
                fixture = Path(tempfile.mkdtemp()) / 'market'
                self.addCleanup(shutil.rmtree, fixture.parent, True)
                populate_single(fixture, kind='startup', payload=payload)
                with self.assertRaises(builder.ValidationError):
                    builder.validate_all(fixture)

    def test_check_is_read_only_and_build_outputs_deterministic_data_only_archives(self):
        first = self.root / 'build-a'
        second = self.root / 'build-b'
        source_before = {path.relative_to(self.root).as_posix(): path.read_bytes()
                         for path in (self.root / 'plugins').rglob('*') if path.is_file()}
        tree_before = {path.relative_to(self.root).as_posix(): path.read_bytes()
                       for path in self.root.rglob('*') if path.is_file()}
        check = subprocess.run([sys.executable, '-I', str(self.root / 'tools/build_catalog.py'), '--check',
                                '--root', str(self.root)], capture_output=True, text=True, encoding='utf-8')
        self.assertEqual(check.returncode, 0, check.stdout + check.stderr)
        tree_after = {path.relative_to(self.root).as_posix(): path.read_bytes()
                      for path in self.root.rglob('*') if path.is_file()}
        self.assertEqual(tree_after, tree_before, '--check must not even create bytecode caches')
        self.assertFalse((self.root / 'catalog.json').exists())
        self.assertFalse((self.root / 'dist').exists())
        a = builder.build(self.root, first)
        b = builder.build(self.root, second)
        self.assertEqual(a, 7)
        self.assertEqual(b, 7)
        self.assertEqual((first / 'catalog.json').read_bytes(), (second / 'catalog.json').read_bytes())
        catalog = json.loads((first / 'catalog.json').read_text(encoding='utf-8'))
        self.assertEqual({row['id'] for row in catalog['plugins']}, set(PALETTES) | set(STARTUPS))
        for row in catalog['plugins']:
            self.assertEqual(row['file'], 'theme.json' if row['type'] == 'theme' else 'startup.json')
            self.assertFalse({'entry', 'requirements', 'permissions'} & set(row))
            package = first / row['package']
            payload_package = second / row['package']
            data = package.read_bytes()
            self.assertEqual(data, payload_package.read_bytes())
            self.assertEqual(hashlib.sha256(data).hexdigest(), row['sha256'])
            with zipfile.ZipFile(package) as archive:
                names = archive.namelist()
                self.assertEqual(names, sorted(names))
                self.assertEqual(len(names), 2)
                self.assertEqual({Path(name).suffix for name in names}, {'.json'})
        after = {path.relative_to(self.root).as_posix(): path.read_bytes()
                 for path in (self.root / 'plugins').rglob('*') if path.is_file()}
        self.assertEqual(after, source_before)


def populate_single(root: Path, *, kind='theme', field=None, extra=None, extra_file=None, payload=None):
    folder = root / 'plugins' / ('themes' if kind == 'theme' else 'startup') / 'theme-fixture'
    folder.mkdir(parents=True)
    manifest = make_manifest('theme-fixture', kind, 'theme.json')
    if field:
        manifest[field] = extra
    (folder / 'plugin.json').write_text(json.dumps(manifest), encoding='utf-8')
    value = payload or {'schema': 1, 'tokens': PALETTES['theme-default']}
    (folder / 'theme.json').write_text(json.dumps(value), encoding='utf-8')
    if extra_file:
        (folder / extra_file).write_text('not executable by the catalog builder', encoding='utf-8')


class ShippedDataPluginTests(unittest.TestCase):
    def test_shipped_seven_packages_are_data_only_and_readable(self):
        source = SCRIPT.parents[1] / 'plugins'
        with tempfile.TemporaryDirectory() as temporary:
            root = Path(temporary)
            for group in ('themes', 'startup'):
                self.assertTrue((source / group).is_dir(), f'Missing shipped data group {group}')
                shutil.copytree(source / group, root / 'plugins' / group)
            validated = builder.validate_all(root)
            manifests = {manifest['id']: (manifest, files) for manifest, files, _ in validated}
            self.assertEqual(set(manifests), set(PALETTES) | set(STARTUPS))
            for plugin_id, (manifest, files) in manifests.items():
                with self.subTest(plugin=plugin_id):
                    self.assertEqual(manifest['apiVersion'], 1)
                    self.assertEqual(manifest['version'], '1.0.1')
                    self.assertEqual(manifest['icon'], 'icon.png')
                    self.assertFalse({'entry', 'permissions', 'requirements'} & set(manifest))
                    raw = files[manifest['file']].read_bytes()
                    self.assertLessEqual(len(raw), 32768)
                    payload = json.loads(raw.decode('utf-8'))
                    allowed = {'plugin.json', manifest['file'], 'README.md', 'LICENSE', 'icon.png'}
                    self.assertEqual(set(files), allowed)
                    if manifest['type'] == 'startup':
                        expected = {'schema': 1, 'openObs': False, 'openPreview': False,
                                    **STARTUPS[plugin_id]}
                        self.assertEqual(payload, expected)
                        continue
                    colors = payload['tokens']
                    self.assertEqual(set(colors), THEME_KEYS)
                    surfaces = ('bg', 'sidebar', 'surface', 'sunk', 'sunk-2',
                                'accent-soft', 'ok-soft', 'warn-soft', 'bad-soft')
                    for foreground in ('text', 'text-2', 'text-3', 'accent', 'accent-hover', 'ok', 'warn', 'bad'):
                        for background in surfaces:
                            self.assertGreaterEqual(contrast(colors[foreground], colors[background]), 4.5,
                                                    (plugin_id, foreground, background))
                    on_accent = max(('#ffffff', '#000000'), key=lambda color: contrast(color, colors['accent']))
                    on_ok = max(('#ffffff', '#000000'), key=lambda color: contrast(color, colors['ok']))
                    for foreground, background in ((on_accent, 'accent'), (on_accent, 'accent-hover'), (on_ok, 'ok')):
                        self.assertGreaterEqual(contrast(foreground, colors[background]), 4.5,
                                                (plugin_id, 'derived foreground', background))

    @unittest.skipUnless(os.environ.get('DAFEIYU_HOST_PLUGIN_DATA'), 'optional host schema contract path not set')
    def test_market_and_host_accept_the_same_payload_corpus(self):
        modules = []
        for name, path in (('data_host_contract', Path(os.environ['DAFEIYU_HOST_PLUGIN_DATA'])),
                           ('data_market_contract', SCRIPT.with_name('plugin_data.py'))):
            spec = importlib.util.spec_from_file_location(name, path)
            module = importlib.util.module_from_spec(spec)
            spec.loader.exec_module(module)
            modules.append(module)
        host, market = modules
        corpus = [
            ('theme', b'{"schema":1,"tokens":{}}'),
            ('theme', b'{"schema":1,"tokens":{"accent":"#245BB9"}}'),
            ('theme', b'{"schema":1,"tokens":{"text":"#ffffff"}}'),
            ('theme', b'{"schema":1,"tokens":{"unknown":"#123456"}}'),
            ('theme', b'{"schema":true,"tokens":{}}'),
            ('theme', b'{"schema":1,"tokens":{"accent":"url(test)"}}'),
            ('theme', b'{"schema":1,"schema":1,"tokens":{}}'),
            ('theme', b'{"schema":1,"tokens":{}}' + b' ' * (32768 - 24)),
            ('theme', b'{"schema":1,"tokens":{}}' + b' ' * 32768),
            ('startup', b'{"schema":1,"hostMode":"live"}'),
            ('startup', b'{"schema":1,"hostMode":"preview","openPreview":true}'),
            ('startup', b'{"schema":1,"hostMode":"none"}'),
            ('startup', b'{"schema":1,"openObs":true}'),
            ('startup', b'{"schema":1,"hostMode":"live","command":"exec"}'),
            ('startup', b'{"schema":1,"hostMode":"live","openObs":1}'),
        ]
        with tempfile.TemporaryDirectory() as temporary:
            folder = Path(temporary)
            for kind, raw in corpus:
                with self.subTest(kind=kind, raw=raw[:90]):
                    (folder / 'payload.json').write_bytes(raw)
                    outcomes = []
                    for module in (host, market):
                        try:
                            value = module.read_payload(folder, {'type': kind, 'file': 'payload.json'})
                            outcomes.append(('valid', value))
                        except ValueError:
                            outcomes.append(('invalid', None))
                    self.assertEqual(outcomes[0], outcomes[1])


if __name__ == '__main__':
    unittest.main()
