"""Validate plugin sources and explicitly build deterministic schema-1 releases.

No plugin entry point is imported or executed. Only --build writes output.
"""
from __future__ import annotations

import argparse
import base64
import binascii
import hashlib
import importlib.util
import io
import json
import os
from pathlib import Path, PurePosixPath
import re
import stat
import struct
import sys
import tempfile
from urllib.parse import urlsplit
import zipfile
import zlib

ROOT = Path(__file__).resolve().parents[1]
PLUGIN_API_VERSION = 1
MAX_CATALOG_BYTES = 2000000
PERMISSIONS = frozenset({'speak', 'memory', 'status'})
RAW = 'https://raw.githubusercontent.com/cv-superding/DaFeiYu-Live-Plugin-market/main'
SLUG = re.compile(r'[a-z][a-z0-9]*(?:-[a-z0-9]+)*\Z')
SEMVER = re.compile(
    r'(0|[1-9][0-9]*)\.(0|[1-9][0-9]*)\.(0|[1-9][0-9]*)'
    r'(?:-((?:0|[1-9][0-9]*|[0-9]*[A-Za-z-][0-9A-Za-z-]*)'
    r'(?:\.(?:0|[1-9][0-9]*|[0-9]*[A-Za-z-][0-9A-Za-z-]*))*))?'
    r'(?:\+([0-9A-Za-z-]+(?:\.[0-9A-Za-z-]+)*))?\Z')
RESERVED = {'con', 'prn', 'aux', 'nul', *(f'com{i}' for i in range(1, 10)),
            *(f'lpt{i}' for i in range(1, 10))}
EXCLUDED_DIRS = {'__pycache__', '.git', '.hg', '.svn', '.venv', 'venv', 'env',
                 'node_modules', 'cache', 'caches', '.cache', '.pytest_cache',
                 '.mypy_cache', '.ruff_cache', 'logs', 'log', 'development',
                 'dev', 'tests', 'test', 'dist', 'build', 'probes'}


class ValidationError(ValueError):
    """Invalid source or conflicting immutable release."""


def no_links(path):
    """Reject symlinks and Windows junctions on every existing path component."""
    for part in (path, *path.parents):
        if part.is_symlink() or (hasattr(part, 'is_junction') and part.is_junction()):
            raise ValidationError(f'Symlink/junction is forbidden: {part}')


def relative_path(value, label):
    if not isinstance(value, str) or not value or '\\' in value:
        raise ValidationError(f'{label}: expected a relative POSIX path')
    parts = value.split('/')
    if any(not p or p in {'.', '..'} or p.endswith((' ', '.')) or
           p.split('.')[0].lower() in RESERVED or
           any(ord(c) < 32 or c in ':<>"|?*' for c in p) for p in parts):
        raise ValidationError(f'{label}: unsafe path {value!r}')
    if PurePosixPath(value).is_absolute():
        raise ValidationError(f'{label}: absolute path is forbidden')
    return value


def excluded(relative):
    parts = PurePosixPath(relative).parts
    for part in parts:
        name = part.lower()
        if name in EXCLUDED_DIRS or name.startswith('.') or name == '$null':
            return True
        if any(word in name for word in ('secret', 'credential', 'private_key', 'private-key')):
            return True
    name = parts[-1].lower()
    stem = PurePosixPath(name).stem
    return (name.endswith(('.pyc', '.pyo', '.log', '.key', '.pem', '.p12', '.pfx',
                           '.tmp', '.bak', '.swp')) or
            stem == 'probe' or stem.startswith(('probe_', 'probe-', 'test_', 'debug_')) or
            stem.endswith(('_probe', '-probe', '_test')))


def source_files(folder):
    files = {}
    folded = set()
    for base, dirs, names in os.walk(folder, followlinks=False):
        base = Path(base)
        for name in sorted(dirs + names):
            path = base / name
            no_links(path)
            relative = path.relative_to(folder).as_posix()
            relative_path(relative, 'archive member')
            if path.is_dir() or excluded(relative):
                continue
            if not stat.S_ISREG(path.stat().st_mode):
                raise ValidationError(f'Non-regular file is forbidden: {path}')
            if relative.casefold() in folded:
                raise ValidationError(f'Duplicate archive path: {relative}')
            folded.add(relative.casefold())
            if not path.resolve().is_relative_to(folder.resolve()):
                raise ValidationError(f'Path escapes plugin folder: {path}')
            files[relative] = path
        dirs[:] = sorted(d for d in dirs if not excluded((base / d).relative_to(folder).as_posix()))
    return files


MAX_ICON_BYTES = 128 * 1024
MAX_ICON_DIMENSION = 512


def validate_icon_bytes(raw):
    """Validate a complete, bounded PNG without loading image or plugin code."""
    if len(raw) > MAX_ICON_BYTES:
        raise ValidationError('icon.png exceeds 128 KiB')
    if raw[:8] != b'\x89PNG\r\n\x1a\n':
        raise ValidationError('icon.png must be a PNG image')
    offset, seen, idat_closed = 8, set(), False
    color = None
    compressed = bytearray()
    while offset + 12 <= len(raw):
        size = struct.unpack_from('>I', raw, offset)[0]
        kind = raw[offset + 4:offset + 8]
        end = offset + 12 + size
        if (end > len(raw) or not re.fullmatch(b'[A-Za-z]{4}', kind) or
                kind[2] & 32):
            raise ValidationError('icon.png has an invalid PNG chunk')
        data = raw[offset + 8:end - 4]
        checksum = struct.unpack_from('>I', raw, end - 4)[0]
        if binascii.crc32(kind + data) & 0xffffffff != checksum:
            raise ValidationError('icon.png has an invalid PNG checksum')
        if not seen and kind != b'IHDR':
            raise ValidationError('icon.png must begin with IHDR')
        if kind == b'IHDR':
            if seen or size != 13:
                raise ValidationError('icon.png has an invalid IHDR')
            width, height, depth, color, compression, filtering, interlace = struct.unpack('>IIBBBBB', data)
            depths = {0: {1, 2, 4, 8, 16}, 2: {8, 16}, 3: {1, 2, 4, 8},
                      4: {8, 16}, 6: {8, 16}}
            if (not 1 <= width <= MAX_ICON_DIMENSION or
                    not 1 <= height <= MAX_ICON_DIMENSION or
                    depth not in depths.get(color, ()) or compression != 0 or
                    filtering != 0 or interlace not in {0, 1}):
                raise ValidationError('icon.png must be a valid PNG at most 512 x 512 pixels')
        elif kind == b'PLTE':
            if (kind in seen or b'IDAT' in seen or color in {0, 4} or
                    size == 0 or size % 3 or size > 768):
                raise ValidationError('icon.png has an invalid palette')
        elif kind == b'IDAT':
            if idat_closed or (color == 3 and b'PLTE' not in seen):
                raise ValidationError('icon.png has invalid IDAT ordering')
            compressed.extend(data)
        elif kind == b'IEND':
            if size or b'IDAT' not in seen or end != len(raw) or not compressed:
                raise ValidationError('icon.png has an invalid IEND')
            # Match the host's IHDR-derived inflation bound, including Adam7.
            passes = ((0, 0, 1, 1),) if not interlace else (
                (0, 0, 8, 8), (4, 0, 8, 8), (0, 4, 4, 8), (2, 0, 4, 4),
                (0, 2, 2, 4), (1, 0, 2, 2), (0, 1, 1, 2))
            channels = {0: 1, 2: 3, 3: 1, 4: 2, 6: 4}
            rows = []
            for x, y, dx, dy in passes:
                w = max(0, (width - x + dx - 1) // dx)
                h = max(0, (height - y + dy - 1) // dy)
                if w and h:
                    rows.extend([1 + (w * depth * channels[color] + 7) // 8] * h)
            expected = sum(rows)
            decoder = zlib.decompressobj()
            try:
                pixels = decoder.decompress(compressed, expected + 1)
            except zlib.error as exc:
                raise ValidationError('icon.png has an invalid PNG compression stream') from exc
            if (len(pixels) != expected or not decoder.eof or
                    decoder.unused_data or decoder.unconsumed_tail):
                raise ValidationError('icon.png has invalid PNG pixel data length or stream')
            position = 0
            for row_size in rows:
                if pixels[position] > 4:
                    raise ValidationError('icon.png has an invalid PNG scanline filter')
                position += row_size
            return
        elif not kind[0] & 32:
            raise ValidationError('icon.png has an unknown critical PNG chunk')
        if b'IDAT' in seen and kind != b'IDAT':
            idat_closed = True
        seen.add(kind)
        offset = end
    raise ValidationError('icon.png is truncated or missing IEND')


def load_json(path):
    def pairs(items):
        result = {}
        for key, value in items:
            if key in result:
                raise ValidationError(f'{path}: duplicate JSON key {key!r}')
            result[key] = value
        return result
    no_links(path)
    try:
        return json.loads(path.read_text(encoding='utf-8-sig'), object_pairs_hook=pairs)
    except (OSError, UnicodeError, json.JSONDecodeError) as exc:
        raise ValidationError(f'{path}: {exc}') from exc


def text_field(data, key, required=False):
    value = data.get(key, '')
    if not isinstance(value, str) or (required and not value.strip()):
        raise ValidationError(f'{key}: expected {"non-empty " if required else ""}string')
    return value


def string_list(data, key, allowed=None):
    value = data.get(key, [])
    if (not isinstance(value, list) or
            any(not isinstance(v, str) or not v.strip() for v in value) or
            len(set(value)) != len(value)):
        raise ValidationError(f'{key}: expected unique non-empty string list')
    if allowed is not None and any(v not in allowed for v in value):
        raise ValidationError(f'{key}: unsupported value; allowed: {sorted(allowed)}')
    return value


_DATA_RULES = None
DATA_TYPES = frozenset({'theme', 'startup'})
DATA_MANIFEST_FIELDS = frozenset({
    'id', 'name', 'version', 'apiVersion', 'author', 'description', 'type',
    'tags', 'homepage', 'repository', 'license', 'readmeFile', 'file', 'icon',
})


def data_rules():
    """Load our trusted schema helper by exact path, never a plugin module."""
    global _DATA_RULES
    if _DATA_RULES is None:
        path = Path(__file__).with_name('plugin_data.py')
        no_links(path)
        spec = importlib.util.spec_from_file_location('market_payload_schema', path)
        if spec is None or spec.loader is None:
            raise ValidationError('Missing tools/plugin_data.py schema helper')
        module = importlib.util.module_from_spec(spec)
        # --check is strictly read-only, even when invoked without Python -B.
        previous = sys.dont_write_bytecode
        try:
            sys.dont_write_bytecode = True
            spec.loader.exec_module(module)
        finally:
            sys.dont_write_bytecode = previous
        _DATA_RULES = module
    return _DATA_RULES


def validate_data_bytes(manifest, raw):
    """Validate the exact bytes to be archived with the host schema rules."""
    rules = data_rules()
    if len(raw) > rules.MAX_DATA_BYTES:
        raise ValidationError('Data payload exceeds 32 KiB')
    try:
        value = json.loads(raw.decode('utf-8'), object_pairs_hook=rules._object_pairs)
        return (rules.validate_theme(value) if manifest['type'] == 'theme'
                else rules.validate_startup(value))
    except (ValueError, UnicodeError, RecursionError) as exc:
        raise ValidationError(f'{manifest["id"]}: invalid data payload: {exc}') from exc


def validate_data_files(manifest, files):
    unknown = set(manifest) - DATA_MANIFEST_FIELDS
    if unknown:
        raise ValidationError(f'Data plugin manifest has forbidden fields: {sorted(unknown)}')
    # A data package consists only of its manifest, referenced payload and docs.
    allowed = {'plugin.json', manifest['file'], manifest.get('readmeFile', 'README.md'),
               'LICENSE', 'LICENSE.txt', 'LICENSE.md'}
    if 'icon' in manifest:
        allowed.add('icon.png')
    if set(files) - allowed:
        raise ValidationError(f'Data plugin has unexpected members: {sorted(set(files) - allowed)}')
    payload = files[manifest['file']]
    no_links(payload)
    with payload.open('rb') as stream:
        raw = stream.read(data_rules().MAX_DATA_BYTES + 1)
    validate_data_bytes(manifest, raw)


def validate_manifest(manifest, files):
    if not isinstance(manifest, dict):
        raise ValidationError('plugin.json must contain an object')
    plugin_id = text_field(manifest, 'id', True)
    if not SLUG.fullmatch(plugin_id) or plugin_id.lower() in RESERVED:
        raise ValidationError(f'Invalid plugin id: {plugin_id!r}')
    version = text_field(manifest, 'version', True)
    if not SEMVER.fullmatch(version):
        raise ValidationError(f'Invalid semantic version: {version!r}')
    api = manifest.get('apiVersion', PLUGIN_API_VERSION)
    if type(api) is not int or api != PLUGIN_API_VERSION:
        raise ValidationError(f'apiVersion must be integer {PLUGIN_API_VERSION}')
    for key in ('name', 'author', 'description', 'homepage', 'repository', 'license'):
        text_field(manifest, key, required=(key == 'name'))
    string_list(manifest, 'tags')
    if 'permissions' in manifest:
        string_list(manifest, 'permissions', PERMISSIONS)
    kind = manifest.get('type')
    if not isinstance(kind, str) or kind not in {'python', 'game', 'persona'} | DATA_TYPES:
        raise ValidationError('type must be python, game, persona, theme or startup')

    def reference(key, suffix):
        name = relative_path(manifest.get(key), key)
        if not name.lower().endswith(suffix) or name not in files:
            raise ValidationError(f'{key}: missing, excluded or wrong file type: {name}')

    if kind in {'python', 'game'}:
        reference('entry', '.py')
        if 'file' in manifest:
            raise ValidationError('file is only valid for persona/theme/startup plugins')
    elif kind in DATA_TYPES:
        reference('file', '.json')
    else:
        reference('file', '.md')
        if 'entry' in manifest:
            raise ValidationError('persona plugins cannot declare entry')
    if kind == 'game':
        game = manifest.get('game')
        if not isinstance(game, dict):
            raise ValidationError('game plugins must declare a game object')
        game_kind = text_field(game, 'kind', True)
        if not SLUG.fullmatch(game_kind) or game_kind.lower() in RESERVED:
            raise ValidationError('game.kind must be a safe identifier')
        text_field(game, 'name', True)
        text_field(game, 'description')
        string_list(game, 'capabilities', {'mod'})
        if 'defaultBaseUrl' in game:
            url = urlsplit(text_field(game, 'defaultBaseUrl', True))
            if url.scheme not in {'http', 'https'} or not url.hostname or url.username or url.password:
                raise ValidationError('game.defaultBaseUrl must be HTTP(S) with a host')
    elif 'game' in manifest:
        raise ValidationError('game metadata is only valid for game plugins')
    if 'readmeFile' in manifest:
        reference('readmeFile', '.md')
    if 'icon' in manifest:
        if manifest['icon'] != 'icon.png' or 'icon.png' not in files:
            raise ValidationError('icon must reference the included root file icon.png')
        no_links(files['icon.png'])
        with files['icon.png'].open('rb') as stream:
            validate_icon_bytes(stream.read(MAX_ICON_BYTES + 1))
    if kind in DATA_TYPES:
        validate_data_files(manifest, files)
    return api


def validate_all(root):
    plugins = root / 'plugins'
    no_links(plugins)
    if not plugins.is_dir():
        raise ValidationError(f'Missing plugins directory: {plugins}')
    manifests = []
    for base, dirs, names in os.walk(plugins, followlinks=False):
        base = Path(base)
        for name in dirs + names:
            no_links(base / name)
        dirs[:] = sorted(d for d in dirs if not excluded(d))
        if 'plugin.json' in names:
            manifests.append(base / 'plugin.json')
    if not manifests:
        raise ValidationError('No plugin manifests found')
    result, ids, games = [], set(), set()
    for path in sorted(manifests):
        folder = path.parent
        if not folder.resolve().is_relative_to(plugins.resolve()):
            raise ValidationError(f'Plugin escapes source root: {folder}')
        files = source_files(folder)
        manifest = load_json(path)
        try:
            api = validate_manifest(manifest, files)
        except (ValidationError, ValueError) as exc:
            raise ValidationError(f'{path}: {exc}') from exc
        plugin_id = manifest['id']
        if plugin_id in ids:
            raise ValidationError(f'Duplicate plugin id: {plugin_id}')
        ids.add(plugin_id)
        if manifest['type'] == 'game':
            game_kind = manifest['game']['kind']
            if game_kind in games:
                raise ValidationError(f'Duplicate game.kind: {game_kind}')
            games.add(game_kind)
        result.append((manifest, files, api))
    return sorted(result, key=lambda item: item[0]['id'])


def prepare_releases(validated):
    """Read only validated, included files; create all ZIP bytes before writing."""
    releases = []
    for manifest, files, api in validated:
        stream = io.BytesIO()
        contents = {}
        for relative, path in sorted(files.items()):
            no_links(path)
            if 'icon' in manifest and relative == 'icon.png':
                with path.open('rb') as source:
                    contents[relative] = source.read(MAX_ICON_BYTES + 1)
            elif manifest['type'] in DATA_TYPES and relative == manifest['file']:
                with path.open('rb') as source:
                    contents[relative] = source.read(data_rules().MAX_DATA_BYTES + 1)
            else:
                contents[relative] = path.read_bytes()
        if 'icon' in manifest:
            validate_icon_bytes(contents['icon.png'])
            try:
                packed_manifest = json.loads(contents['plugin.json'].decode('utf-8-sig'))
            except (ValueError, UnicodeError, RecursionError) as exc:
                raise ValidationError(f'{manifest["id"]}: invalid manifest snapshot') from exc
            if packed_manifest != manifest:
                raise ValidationError(f'{manifest["id"]}: manifest changed during build')
        if manifest['type'] in DATA_TYPES:
            # Catch changed/oversized payloads and manifest rewrites between
            # validation and snapshotting; only these captured bytes are packed.
            try:
                packed_manifest = json.loads(contents['plugin.json'].decode('utf-8-sig'),
                                             object_pairs_hook=data_rules()._object_pairs)
            except (ValueError, UnicodeError, RecursionError) as exc:
                raise ValidationError(f'{manifest["id"]}: invalid manifest snapshot') from exc
            if packed_manifest != manifest:
                raise ValidationError(f'{manifest["id"]}: manifest changed during build')
            validate_data_bytes(manifest, contents[manifest['file']])
        with zipfile.ZipFile(stream, 'w', compression=zipfile.ZIP_STORED) as archive:
            for relative, data in contents.items():
                info = zipfile.ZipInfo(relative, date_time=(1980, 1, 1, 0, 0, 0))
                info.create_system = 3
                info.external_attr = 0o100644 << 16
                info.compress_type = zipfile.ZIP_STORED
                archive.writestr(info, data)
        content = stream.getvalue()
        digest = hashlib.sha256(content).hexdigest()
        package = f'dist/{manifest["id"]}/{manifest["version"]}/{digest}.zip'
        item = {key: manifest.get(key, '') for key in
                ('id', 'name', 'version', 'author', 'description', 'type', 'homepage', 'repository', 'license')}
        readme_name = manifest.get('readmeFile', 'README.md')
        try:
            readme = contents.get(readme_name, b'').decode('utf-8-sig').replace('\r\n', '\n').replace('\r', '\n')[:120000]
        except UnicodeError as exc:
            raise ValidationError(f'{manifest["id"]}: README must be UTF-8') from exc
        item.update(tags=manifest.get('tags', []), readme=readme, apiVersion=api,
                    package=package, download=f'{RAW}/{package}', sha256=digest)
        for key in ('game', 'permissions'):
            if key in manifest:
                item[key] = manifest[key]
        if manifest['type'] in DATA_TYPES:
            item['file'] = manifest['file']
        if 'icon' in manifest:
            item['icon'] = 'icon.png'
            item['icon_data'] = 'data:image/png;base64,' + base64.b64encode(contents['icon.png']).decode('ascii')
        releases.append((item, content))
    return releases


def verify_output(output, releases):
    """Preflight all conflicts, including versions no longer in current catalog."""
    no_links(output)
    catalog_path = output / 'catalog.json'
    previous = {}
    if catalog_path.exists():
        catalog = load_json(catalog_path)
        if not isinstance(catalog, dict) or catalog.get('schema') != 1 or not isinstance(catalog.get('plugins'), list):
            raise ValidationError(f'Invalid existing catalog: {catalog_path}')
        for item in catalog['plugins']:
            if not isinstance(item, dict) or not isinstance(item.get('id'), str):
                raise ValidationError(f'Invalid existing catalog item: {catalog_path}')
            previous[item['id']] = item
    for item, _ in releases:
        archive = output / item['package']
        no_links(archive)
        if archive.exists():
            if not archive.is_file() or hashlib.sha256(archive.read_bytes()).hexdigest() != item['sha256']:
                raise ValidationError(f'Existing content-addressed package is corrupt: {archive}')
        version_dir = archive.parent
        if version_dir.exists():
            for old in version_dir.iterdir():
                no_links(old)
                if old.name != archive.name:
                    raise ValidationError(f'{item["id"]} {item["version"]}: content changed; bump version')
        old = previous.get(item['id'])
        if old and old.get('version') == item['version'] and old.get('sha256') != item['sha256']:
            # Only the original unversioned 1.0.0 release may migrate once.
            legacy = (old.get('version') == '1.0.0' and 'package' not in old and
                      str(old.get('download', '')).endswith(f'/dist/{item["id"]}.zip'))
            if not legacy:
                raise ValidationError(f'{item["id"]} {item["version"]}: content changed; bump version')


def atomic_write(path, data, immutable=False):
    no_links(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    fd, temporary = tempfile.mkstemp(dir=path.parent, prefix='.catalog-build-')
    try:
        with os.fdopen(fd, 'wb') as stream:
            stream.write(data)
            stream.flush()
            os.fsync(stream.fileno())
        if immutable:
            # Hard-link publication is atomic and cannot overwrite an existing name.
            try:
                os.link(temporary, path)
            except FileExistsError:
                no_links(path)
                if path.read_bytes() != data:
                    raise ValidationError(f'Existing immutable package differs: {path}')
        else:
            os.replace(temporary, path)
    finally:
        if os.path.exists(temporary):
            os.unlink(temporary)


def build(root, output, check=False):
    validated = validate_all(root)
    releases = prepare_releases(validated)
    catalog = {'schema': 1, 'plugins': [item for item, _ in releases]}
    catalog_bytes = (json.dumps(catalog, ensure_ascii=False, indent=2) + '\n').encode('utf-8')
    if len(catalog_bytes) > MAX_CATALOG_BYTES:
        raise ValidationError(f'Catalog exceeds {MAX_CATALOG_BYTES:,} bytes: {len(catalog_bytes):,} bytes')
    # A temporary destination must not bypass already published source history.
    verify_output(root, releases)
    if output != root:
        verify_output(output, releases)
    if check:
        return len(releases)
    for item, content in releases:
        atomic_write(output / item['package'], content, immutable=True)
    atomic_write(output / 'catalog.json', catalog_bytes)
    return len(releases)


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    action = parser.add_mutually_exclusive_group(required=True)
    action.add_argument('--check', action='store_true', help='validate only; never write files')
    action.add_argument('--build', action='store_true', help='explicitly build ZIPs and catalog')
    parser.add_argument('--root', type=Path, default=ROOT, help='market source root')
    parser.add_argument('--output-dir', type=Path, help='output root (default: market root)')
    args = parser.parse_args(argv)
    if args.check and args.output_dir is not None:
        parser.error('--output-dir requires --build')
    root = Path(os.path.abspath(args.root))
    output = Path(os.path.abspath(args.output_dir)) if args.output_dir is not None else root
    try:
        count = build(root, output, check=args.check)
    except (ValidationError, OSError, ValueError) as exc:
        print(f'ERROR: {exc}', file=sys.stderr)
        return 1
    print(f'{"Validated" if args.check else "Built"} {count} plugins')
    return 0


if __name__ == '__main__':
    raise SystemExit(main())
