"""重新打包 plugins/ 下的插件并生成 catalog.json。

在仓库根目录运行：python tools/build_catalog.py
生成的 zip 放在 dist/，下载地址按 raw.githubusercontent.com 的 main 分支生成。
"""
from __future__ import annotations

import hashlib
import json
from pathlib import Path
import zipfile

ROOT = Path(__file__).resolve().parents[1]
PLUGINS = ROOT / 'plugins'
DIST = ROOT / 'dist'
RAW = 'https://raw.githubusercontent.com/cv-superding/DaFeiYu-Live-Plugin-market/main/dist'


def main():
    DIST.mkdir(exist_ok=True)
    items = []
    for manifest_path in sorted(PLUGINS.rglob('plugin.json')):
        folder = manifest_path.parent
        if '__pycache__' in folder.parts:
            continue
        manifest = json.loads(manifest_path.read_text(encoding='utf-8'))
        archive = DIST / f'{manifest["id"]}.zip'
        with zipfile.ZipFile(archive, 'w', zipfile.ZIP_DEFLATED) as zf:
            for file in sorted(folder.rglob('*')):
                if file.is_file() and '__pycache__' not in file.parts:
                    zf.write(file, file.relative_to(folder).as_posix())
        digest = hashlib.sha256(archive.read_bytes()).hexdigest()
        readme_file = folder / (manifest.get('readmeFile') or 'README.md')
        try:
            readme = readme_file.read_text(encoding='utf-8-sig')[:120000] if readme_file.is_file() else ''
        except OSError:
            readme = ''
        entry = {
            'id': manifest['id'],
            'name': manifest.get('name') or manifest['id'],
            'version': manifest.get('version') or '0.0.0',
            'author': manifest.get('author') or '',
            'description': manifest.get('description') or '',
            'type': manifest.get('type') or 'python',
            'tags': manifest.get('tags') or [],
            'homepage': manifest.get('homepage') or '',
            'repository': manifest.get('repository') or '',
            'license': manifest.get('license') or '',
            'readme': readme,
            'download': f'{RAW}/{archive.name}',
            'sha256': digest,
        }
        if isinstance(manifest.get('game'), dict):
            entry['game'] = manifest['game']
        items.append(entry)
    catalog = {'schema': 1, 'plugins': items}
    (ROOT / 'catalog.json').write_text(
        json.dumps(catalog, ensure_ascii=False, indent=2) + '\n', encoding='utf-8')
    print(f'生成 {len(items)} 个插件')


if __name__ == '__main__':
    main()
