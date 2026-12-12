"""Standard-library integration tests; plugin code is never imported or executed."""
from __future__ import annotations

import base64
import hashlib
import io
import importlib.util
import json
import os
from pathlib import Path
import struct
import subprocess
import sys
import tempfile
import unittest
from unittest.mock import patch
import zipfile
import zlib

SCRIPT = Path(__file__).resolve().parents[1] / 'tools' / 'build_catalog.py'
SPEC = importlib.util.spec_from_file_location('market_builder', SCRIPT)
builder = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(builder)


def make_png(width=1, height=1, padding=0, *, idat=None):
    """Real RGBA PNG fixture, including checksums and compressed scanlines."""
    def chunk(kind, data):
        return (struct.pack('>I', len(data)) + kind + data +
                struct.pack('>I', zlib.crc32(kind + data) & 0xffffffff))
    header = struct.pack('>IIBBBBB', width, height, 8, 6, 0, 0, 0)
    pixels = (b'\x00' + b'\x20\x60\xa0\xff' * width) * height
    extra = chunk(b'tEXt', b'Note\x00' + b'x' * (padding - 17)) if padding else b''
    return (b'\x89PNG\r\n\x1a\n' + chunk(b'IHDR', header) + extra +
            chunk(b'IDAT', zlib.compress(pixels) if idat is None else idat) + chunk(b'IEND', b''))


class BuildCatalogTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.root = Path(self.tmp.name) / 'market'
        self.root.mkdir()
        self.output = Path(self.tmp.name) / 'output'
        self.folder = self.plugin('alpha')
        # Old builders derive ROOT from __file__ and ignore all CLI arguments.
        # Run a real copy in the fixture so even the RED run cannot touch releases.
        self.script = self.root / 'tools' / 'build_catalog.py'
        self.script.parent.mkdir()
        self.script.write_bytes(SCRIPT.read_bytes())

    def plugin(self, plugin_id, category='general', **changes):
        folder = self.root / 'plugins' / category / plugin_id
        folder.mkdir(parents=True)
        manifest = {'id': plugin_id, 'name': plugin_id, 'version': '1.0.1',
                    'apiVersion': 1, 'type': 'python', 'entry': 'plugin.py',
                    'tags': ['test'], 'permissions': []}
        manifest.update(changes)
        self.save_manifest(folder, manifest)
        (folder / 'plugin.py').write_text('raise RuntimeError("never execute")\n', encoding='utf-8')
        (folder / 'README.md').write_text('# Display metadata\n', encoding='utf-8')
        return folder

    def save_manifest(self, folder, manifest):
        (folder / 'plugin.json').write_text(json.dumps(manifest), encoding='utf-8')

    def change(self, **changes):
        manifest = json.loads((self.folder / 'plugin.json').read_text(encoding='utf-8'))
        manifest.update(changes)
        self.save_manifest(self.folder, manifest)

    def run_cli(self, *args):
        return subprocess.run([sys.executable, '-B', str(self.script), '--root', str(self.root), *args],
                              cwd=self.root, capture_output=True, text=True, encoding='utf-8')

    def build(self):
        result = self.run_cli('--build', '--output-dir', str(self.output))
        self.assertEqual(result.returncode, 0, result.stderr)
        return json.loads((self.output / 'catalog.json').read_text(encoding='utf-8'))

    def test_check_is_read_only_and_build_requires_explicit_flag(self):
        result = self.run_cli('--check')
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertFalse(self.output.exists())
        self.assertFalse((self.root / 'catalog.json').exists())
        self.assertFalse((self.root / 'dist').exists())
        self.assertNotEqual(self.run_cli().returncode, 0)
        self.assertNotEqual(self.run_cli('--output-dir', str(self.output)).returncode, 0)
        self.assertNotEqual(self.run_cli('--check', '--output-dir', str(self.output)).returncode, 0)

    def test_catalog_size_limit_rejects_check_and_build_before_creating_output(self):
        self.change(description='x' * 2000000)
        before = {p.relative_to(self.root).as_posix(): (p.read_bytes(), p.stat().st_mtime_ns)
                  for p in self.root.rglob('*') if p.is_file()}
        for args in (('--check',), ('--build', '--output-dir', str(self.output))):
            with self.subTest(action=args[0]):
                result = self.run_cli(*args)
                self.assertNotEqual(result.returncode, 0)
                self.assertIn('2,000,000', result.stderr)
                self.assertFalse(self.output.exists())
                self.assertFalse((self.root / 'catalog.json').exists())
                self.assertFalse((self.root / 'dist').exists())
        after = {p.relative_to(self.root).as_posix(): (p.read_bytes(), p.stat().st_mtime_ns)
                 for p in self.root.rglob('*') if p.is_file()}
        self.assertEqual(after, before)

    def test_catalog_size_limit_accepts_exactly_two_million_bytes_then_preserves_old_output(self):
        self.build()
        base_size = (self.output / 'catalog.json').stat().st_size
        self.change(version='1.0.2', description='x' * (2000000 - base_size))
        self.build()
        self.assertEqual((self.output / 'catalog.json').stat().st_size, 2000000)
        before = {p.relative_to(self.output).as_posix(): (p.read_bytes(), p.stat().st_mtime_ns)
                  for p in self.output.rglob('*') if p.is_file()}
        self.change(version='1.0.3', description='x' * (2000001 - base_size))
        for check in (True, False):
            with self.subTest(check=check):
                with self.assertRaisesRegex(builder.ValidationError, '2,000,000'):
                    builder.build(self.root, self.output, check=check)
        after = {p.relative_to(self.output).as_posix(): (p.read_bytes(), p.stat().st_mtime_ns)
                 for p in self.output.rglob('*') if p.is_file()}
        self.assertEqual(after, before)

    def test_validates_every_plugin_before_creating_output(self):
        self.plugin('z-invalid', entry='../outside.py')
        result = self.run_cli('--build', '--output-dir', str(self.output))
        self.assertNotEqual(result.returncode, 0)
        self.assertFalse(self.output.exists())

    def test_rejects_manifest_contract_violations(self):
        original = (self.folder / 'plugin.json').read_text(encoding='utf-8')
        bad = [
            {'id': '../escape'}, {'id': 'Wrong_ID'}, {'id': 'CON'},
            {'version': '1.0'}, {'version': '01.0.1'}, {'version': 1},
            {'apiVersion': 2}, {'apiVersion': True}, {'apiVersion': '1'},
            {'type': 'unknown'}, {'type': []}, {'entry': '../outside.py'},
            {'entry': '/tmp/entry.py'}, {'entry': 'C:/entry.py'},
            {'entry': 'sub\\entry.py'}, {'entry': 'missing.py'}, {'entry': 'README.md'},
            {'permissions': 'network'}, {'permissions': [False]},
            {'permissions': ['speak', 'speak']}, {'permissions': ['unknown-permission']},
            {'tags': 'test'}, {'name': []}, {'readmeFile': '../outside.md'},
            {'type': 'persona', 'file': 'missing.md'},
            {'type': 'game', 'game': None},
            {'type': 'game', 'game': {'kind': '../game', 'name': 'Game'}},
            {'type': 'game', 'game': {'kind': 'demo', 'name': 'Game', 'capabilities': 'mod'}},
            {'type': 'game', 'game': {'kind': 'demo', 'name': 'Game', 'defaultBaseUrl': 'file:///tmp'}},
            {'type': 'python', 'game': {'kind': 'demo'}},
        ]
        for changes in bad:
            with self.subTest(changes=changes):
                (self.folder / 'plugin.json').write_text(original, encoding='utf-8')
                self.change(**changes)
                result = self.run_cli('--check')
                self.assertNotEqual(result.returncode, 0, changes)
                self.assertFalse((self.root / 'dist').exists())

    def test_declared_icon_is_embedded_from_exact_archived_bytes(self):
        image = make_png(256, 256)
        (self.folder / 'icon.png').write_bytes(image)
        self.change(icon='icon.png')
        item = self.build()['plugins'][0]
        self.assertIn('icon', item)
        self.assertEqual(item['icon'], 'icon.png')
        self.assertEqual(item['icon_data'], 'data:image/png;base64,' +
                         base64.b64encode(image).decode('ascii'))
        with zipfile.ZipFile(self.output / item['package']) as archive:
            self.assertEqual(archive.read('icon.png'), image)
            self.assertEqual(archive.namelist(),
                             ['README.md', 'icon.png', 'plugin.json', 'plugin.py'])

    def test_legacy_package_without_icon_omits_both_catalog_fields(self):
        item = self.build()['plugins'][0]
        self.assertNotIn('icon', item)
        self.assertNotIn('icon_data', item)

    def test_icon_accepts_only_fixed_local_filename_and_requires_member(self):
        (self.folder / 'icon.png').write_bytes(make_png())
        for value in ('', None, [], True, 'other.png', 'ICON.PNG', './icon.png',
                      '../icon.png', '/icon.png', 'nested/icon.png', 'nested\\icon.png',
                      'https://example.test/icon.png', 'data:image/png;base64,AAAA'):
            with self.subTest(icon=value):
                self.change(icon=value)
                with self.assertRaises(builder.ValidationError):
                    builder.validate_all(self.root)
        self.change(icon='icon.png')
        (self.folder / 'icon.png').unlink()
        with self.assertRaises(builder.ValidationError):
            builder.validate_all(self.root)
        self.assertFalse(self.output.exists())

    def test_icon_validates_png_structure_checksum_and_positive_dimensions(self):
        image = make_png()
        bad_crc = bytearray(image)
        bad_crc[29] ^= 1
        zero_width = bytearray(image)
        zero_width[16:20] = b'\x00' * 4
        zero_width[29:33] = struct.pack('>I', zlib.crc32(zero_width[12:29]) & 0xffffffff)
        self.change(icon='icon.png')
        for raw in (b'', b'<svg onload="never execute"/>', image[:24], image[:-1],
                    bytes(bad_crc), bytes(zero_width), image + b'not PNG',
                    make_png(513, 1), make_png(1, 513)):
            with self.subTest(image=raw[:24], size=len(raw)):
                (self.folder / 'icon.png').write_bytes(raw)
                with self.assertRaises(builder.ValidationError):
                    builder.validate_all(self.root)

    def test_icon_rejects_non_zlib_idat_with_valid_chunk_crc(self):
        self.change(icon='icon.png')
        (self.folder / 'icon.png').write_bytes(make_png(idat=b'not-zlib'))
        with self.assertRaises(builder.ValidationError):
            builder.validate_all(self.root)

    def test_icon_rejects_short_pixel_scanline_with_valid_chunk_crc(self):
        self.change(icon='icon.png')
        (self.folder / 'icon.png').write_bytes(make_png(idat=zlib.compress(b'\x00\x20\x60\xa0')))
        with self.assertRaises(builder.ValidationError):
            builder.validate_all(self.root)

    def test_icon_rejects_filter_five_with_valid_chunk_crc(self):
        self.change(icon='icon.png')
        (self.folder / 'icon.png').write_bytes(make_png(idat=zlib.compress(b'\x05\x20\x60\xa0\xff')))
        with self.assertRaises(builder.ValidationError):
            builder.validate_all(self.root)

    def test_icon_accepts_512_pixels_and_exactly_128_kib_but_not_one_more_byte(self):
        image = make_png(512, 512)
        image = make_png(512, 512, padding=131072 - len(image))
        self.assertEqual(len(image), 131072)
        self.change(icon='icon.png')
        (self.folder / 'icon.png').write_bytes(image)
        item = self.build()['plugins'][0]
        self.assertIn('icon_data', item)
        self.assertEqual(base64.b64decode(item['icon_data'].split(',', 1)[1]), image)
        (self.folder / 'icon.png').write_bytes(image + b'x')
        with self.assertRaises(builder.ValidationError):
            builder.validate_all(self.root)

    def test_icon_changed_after_validation_is_rejected_before_packaging(self):
        self.change(icon='icon.png')
        (self.folder / 'icon.png').write_bytes(make_png())
        validated = builder.validate_all(self.root)
        (self.folder / 'icon.png').write_bytes(b'not a PNG')
        with self.assertRaises(builder.ValidationError):
            builder.prepare_releases(validated)
        self.assertFalse(self.output.exists())

    def test_icon_manifest_changed_after_validation_is_rejected(self):
        self.change(icon='icon.png')
        (self.folder / 'icon.png').write_bytes(make_png())
        validated = builder.validate_all(self.root)
        self.change(icon='https://example.test/icon.png')
        with self.assertRaises(builder.ValidationError):
            builder.prepare_releases(validated)

    def test_icon_check_preserves_source_and_old_release_bytes_and_mtimes(self):
        self.change(icon='icon.png')
        (self.folder / 'icon.png').write_bytes(make_png())
        result = self.run_cli('--build')
        self.assertEqual(result.returncode, 0, result.stderr)
        before = {p.relative_to(self.root).as_posix(): (p.read_bytes(), p.stat().st_mtime_ns)
                  for p in self.root.rglob('*') if p.is_file()}
        result = self.run_cli('--check')
        self.assertEqual(result.returncode, 0, result.stderr)
        after = {p.relative_to(self.root).as_posix(): (p.read_bytes(), p.stat().st_mtime_ns)
                 for p in self.root.rglob('*') if p.is_file()}
        self.assertEqual(after, before)
        self.assertFalse(list(self.root.rglob('__pycache__')))

    def test_icon_build_is_deterministic_and_keeps_legacy_zip(self):
        legacy = self.build()['plugins'][0]
        old_zip = (self.output / legacy['package']).read_bytes()
        self.change(version='1.0.2', icon='icon.png')
        (self.folder / 'icon.png').write_bytes(make_png())
        first = self.build()['plugins'][0]
        second_output = Path(self.tmp.name) / 'icon-output-two'
        result = self.run_cli('--build', '--output-dir', str(second_output))
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertEqual((self.output / 'catalog.json').read_bytes(),
                         (second_output / 'catalog.json').read_bytes())
        self.assertEqual((self.output / first['package']).read_bytes(),
                         (second_output / first['package']).read_bytes())
        self.assertEqual((self.output / legacy['package']).read_bytes(), old_zip)
        with zipfile.ZipFile(io.BytesIO((self.output / first['package']).read_bytes())) as archive:
            self.assertEqual(archive.read('icon.png'), make_png())

    def test_missing_api_version_defaults_to_one(self):
        manifest = json.loads((self.folder / 'plugin.json').read_text(encoding='utf-8'))
        manifest.pop('apiVersion')
        self.save_manifest(self.folder, manifest)
        self.assertEqual(self.build()['plugins'][0]['apiVersion'], 1)

    def test_temporary_build_cannot_bypass_source_release_history(self):
        result = self.run_cli('--build')
        self.assertEqual(result.returncode, 0, result.stderr)
        (self.folder / 'plugin.py').write_text('changed = True\n', encoding='utf-8')
        result = self.run_cli('--build', '--output-dir', str(self.output))
        self.assertNotEqual(result.returncode, 0)
        self.assertFalse(self.output.exists())

    def test_absent_permissions_remain_absent_and_known_permissions_pass_through(self):
        manifest = json.loads((self.folder / 'plugin.json').read_text(encoding='utf-8'))
        manifest.pop('permissions')
        self.save_manifest(self.folder, manifest)
        self.assertNotIn('permissions', self.build()['plugins'][0])
        self.change(version='1.0.2', permissions=['speak', 'memory', 'status'])
        self.assertEqual(self.build()['plugins'][0]['permissions'], ['speak', 'memory', 'status'])

    def test_duplicate_ids_are_rejected(self):
        self.plugin('duplicate', category='games', id='alpha')
        self.assertNotEqual(self.run_cli('--check').returncode, 0)

    def test_duplicate_game_kinds_are_rejected(self):
        game = {'kind': 'demo', 'name': 'Demo', 'capabilities': []}
        self.change(type='game', game=game)
        self.plugin('beta', type='game', game=game)
        self.assertNotEqual(self.run_cli('--check').returncode, 0)

    def test_symlinks_are_rejected_including_excluded_names(self):
        target = self.root / 'external.txt'
        target.write_text('outside', encoding='utf-8')
        link = self.folder / '.env'
        try:
            link.symlink_to(target)
        except OSError as exc:
            self.skipTest(f'Symlink creation unavailable: {exc}')
        self.assertNotEqual(self.run_cli('--check').returncode, 0)
        self.assertFalse((self.root / 'dist').exists())

    def test_excludes_private_generated_and_development_files(self):
        excluded = ['.env', '.env.local', 'secrets.json', 'private.key', 'debug.log',
                    '__pycache__/entry.pyc', '.pytest_cache/state', '.git/config',
                    'logs/session.txt', '.venv/secret.py', 'probe_game.py',
                    'development/debug.py', 'tests/test_plugin.py', '$null']
        for name in excluded:
            path = self.folder / name
            path.parent.mkdir(parents=True, exist_ok=True)
            path.write_text('DO NOT SHIP', encoding='utf-8')
        catalog = self.build()
        item = catalog['plugins'][0]
        archive = next(self.output.glob('dist/alpha/1.0.1/*.zip'))
        with zipfile.ZipFile(archive) as zf:
            self.assertEqual(zf.namelist(), ['README.md', 'plugin.json', 'plugin.py'])
        self.assertEqual(hashlib.sha256(archive.read_bytes()).hexdigest(), item['sha256'])
        self.assertEqual(catalog['schema'], 1)
        self.assertEqual(item['package'], 'dist/alpha/1.0.1/' + item['sha256'] + '.zip')
        self.assertEqual(item['readme'], '# Display metadata\n')
        self.assertEqual(item['download'], 'https://raw.githubusercontent.com/cv-superding/'
                         'DaFeiYu-Live-Plugin-market/main/dist/alpha/1.0.1/' + item['sha256'] + '.zip')

    def test_referenced_excluded_file_is_rejected(self):
        (self.folder / 'probe_entry.py').write_text('pass', encoding='utf-8')
        self.change(entry='probe_entry.py')
        self.assertNotEqual(self.run_cli('--check').returncode, 0)

    def test_zip_bytes_ignore_mtime_mode_and_are_sorted_with_fixed_metadata(self):
        self.plugin('beta')
        first = self.build()
        files = sorted(self.output.glob('dist/*/*/*.zip'))
        snapshot = {p.relative_to(self.output).as_posix(): p.read_bytes() for p in files}
        for path in self.folder.iterdir():
            os.utime(path, (1700000000, 1700000000))
            path.chmod(0o777)
        second_output = Path(self.tmp.name) / 'output-two'
        result = self.run_cli('--build', '--output-dir', str(second_output))
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertEqual([p['id'] for p in first['plugins']], ['alpha', 'beta'])
        self.assertEqual((self.output / 'catalog.json').read_bytes(),
                         (second_output / 'catalog.json').read_bytes())
        for relative, content in snapshot.items():
            self.assertEqual(content, (second_output / relative).read_bytes())
            with zipfile.ZipFile(self.output / relative) as zf:
                for info in zf.infolist():
                    self.assertEqual(info.date_time, (1980, 1, 1, 0, 0, 0))
                    self.assertEqual(info.create_system, 3)
                    self.assertEqual(info.external_attr >> 16, 0o100644)
                    self.assertEqual(info.extra, b'')
                    self.assertEqual(info.comment, b'')

    def test_same_version_is_immutable_and_old_packages_are_preserved(self):
        self.build()
        catalog_before = (self.output / 'catalog.json').read_bytes()
        old_package = next(self.output.glob('dist/alpha/1.0.1/*.zip'))
        self.assertEqual(self.run_cli('--build', '--output-dir', str(self.output)).returncode, 0)
        (self.folder / 'plugin.py').write_text('changed = True\n', encoding='utf-8')
        result = self.run_cli('--build', '--output-dir', str(self.output))
        self.assertNotEqual(result.returncode, 0)
        self.assertEqual((self.output / 'catalog.json').read_bytes(), catalog_before)
        self.assertEqual(list(self.output.glob('dist/alpha/1.0.1/*.zip')), [old_package])
        self.change(version='1.0.2')
        self.build()
        self.assertTrue(old_package.exists())

    def test_immutable_version_is_enforced_even_without_catalog(self):
        self.build()
        (self.output / 'catalog.json').unlink()
        (self.folder / 'plugin.py').write_text('changed = True\n', encoding='utf-8')
        self.assertNotEqual(self.run_cli('--build', '--output-dir', str(self.output)).returncode, 0)
        self.assertFalse((self.output / 'catalog.json').exists())

    def test_existing_hash_path_is_verified_before_catalog_write(self):
        self.build()
        before = (self.output / 'catalog.json').read_bytes()
        archive = next(self.output.glob('dist/alpha/1.0.1/*.zip'))
        archive.write_bytes(b'corrupt')
        result = self.run_cli('--build', '--output-dir', str(self.output))
        self.assertNotEqual(result.returncode, 0)
        self.assertEqual(archive.read_bytes(), b'corrupt')
        self.assertEqual((self.output / 'catalog.json').read_bytes(), before)

    def test_legacy_1_0_0_catalog_can_migrate_once(self):
        self.change(version='1.0.0')
        self.output.mkdir()
        old = {'schema': 1, 'plugins': [{'id': 'alpha', 'version': '1.0.0',
               'download': 'https://example.com/dist/alpha.zip', 'sha256': '0' * 64}]}
        (self.output / 'catalog.json').write_text(json.dumps(old), encoding='utf-8')
        self.assertIn('/1.0.0/', self.build()['plugins'][0]['download'])
        (self.folder / 'plugin.py').write_text('changed = True\n', encoding='utf-8')
        self.assertNotEqual(self.run_cli('--build', '--output-dir', str(self.output)).returncode, 0)

    def test_failed_final_catalog_write_does_not_replace_existing_catalog(self):
        self.build()
        before = (self.output / 'catalog.json').read_bytes()
        self.change(version='1.0.2')
        with patch.object(builder.os, 'replace', side_effect=OSError('injected catalog replacement failure')):
            with self.assertRaises(OSError):
                builder.build(self.root, self.output)
        self.assertEqual((self.output / 'catalog.json').read_bytes(), before)
        self.assertEqual(len(list(self.output.glob('dist/alpha/1.0.2/*.zip'))), 1)
        self.assertEqual(list(self.output.rglob('.catalog-build-*')), [])

    def test_symlink_detection_and_source_escape_without_platform_privilege(self):
        link = self.folder / '.env'
        link.write_text('excluded and never read', encoding='utf-8')
        original_is_symlink = Path.is_symlink
        with patch.object(Path, 'is_symlink', lambda path: path == link or original_is_symlink(path)):
            with self.assertRaises(builder.ValidationError):
                builder.build(self.root, self.output)
        original_resolve = Path.resolve
        outside = Path(self.tmp.name) / 'outside'
        with patch.object(Path, 'resolve', lambda path, *a, **k: outside if path == self.folder else original_resolve(path, *a, **k)):
            with self.assertRaises(builder.ValidationError):
                builder.build(self.root, self.output)
        self.assertFalse(self.output.exists())


class ShippedIconTests(unittest.TestCase):
    def test_all_seventeen_releases_embed_only_their_declared_package_icon(self):
        validated = builder.validate_all(SCRIPT.parents[1])
        self.assertEqual(len(validated), 17)
        for manifest, files, _ in validated:
            with self.subTest(plugin=manifest['id']):
                self.assertEqual(manifest.get('icon'), 'icon.png')
                self.assertIn('icon.png', files)
        for item, content in builder.prepare_releases(validated):
            with self.subTest(plugin=item['id']):
                self.assertIn('icon_data', item)
                image = base64.b64decode(item['icon_data'].split(',', 1)[1], validate=True)
                self.assertEqual(item['icon'], 'icon.png')
                self.assertEqual(item['icon_data'], 'data:image/png;base64,' +
                                 base64.b64encode(image).decode('ascii'))
                self.assertEqual(hashlib.sha256(content).hexdigest(), item['sha256'])
                with zipfile.ZipFile(io.BytesIO(content)) as archive:
                    self.assertEqual(archive.read('icon.png'), image)
                    self.assertFalse(any('contact-sheet' in name or 'generated-images' in name
                                         for name in archive.namelist()))


if __name__ == '__main__':
    unittest.main()
