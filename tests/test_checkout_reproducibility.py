"""Keep immutable package inputs identical across Git checkout platforms."""
from pathlib import Path
import shutil
import subprocess
import tempfile
import unittest


ROOT = Path(__file__).resolve().parents[1]
GIT = shutil.which('git')


@unittest.skipUnless(GIT, 'Git is required for checkout byte-preservation tests')
class CheckoutReproducibilityTests(unittest.TestCase):
    def test_package_bytes_survive_index_and_both_autocrlf_modes(self):
        attributes = ROOT / '.gitattributes'
        self.assertTrue(attributes.is_file(), 'Package sources need an explicit Git byte-preservation policy')
        members = {
            'plugins/games/example/plugin.py': b'first = 1\r\nsecond = 2\r\n',
            'plugins/general/example/README.md': b'# Example\n\nPreserve these bytes.\n',
            'plugins/themes/example/theme.json': b'{"schema": 1}\r\n',
            'plugins/startup/example/startup.json': b'{"schema": 1}\n',
            'plugins/personas/example/persona.md': b'Keep mixed\r\nand LF\n',
            'plugins/games/example/fixtures/state.json': b'{"ready": true}\r\n',
            'dist/example/1.0.0/content.zip': b'PK\x03\x04\x00\r\n\xff\x00',
        }
        with tempfile.TemporaryDirectory() as temporary:
            root = Path(temporary) / 'repository'
            root.mkdir()
            (root / '.gitattributes').write_bytes(attributes.read_bytes())
            for relative, content in members.items():
                path = root / relative
                path.parent.mkdir(parents=True, exist_ok=True)
                path.write_bytes(content)

            def git(*arguments):
                result = subprocess.run(
                    [GIT, '-C', str(root), *arguments], capture_output=True, timeout=30,
                )
                self.assertEqual(result.returncode, 0, result.stderr.decode('utf-8', errors='replace'))
                return result.stdout

            git('init', '-q')
            git('-c', 'core.autocrlf=true', 'add', '--', '.gitattributes', 'plugins', 'dist')
            for relative, content in members.items():
                with self.subTest(stage='index', path=relative):
                    self.assertEqual(git('show', ':' + relative), content)
            for mode in ('true', 'false'):
                checkout = Path(temporary) / ('checkout-' + mode)
                checkout.mkdir()
                git('-c', 'core.autocrlf=' + mode, '--work-tree=' + str(checkout),
                    'checkout-index', '--all', '--force')
                for relative, content in members.items():
                    with self.subTest(stage='checkout', autocrlf=mode, path=relative):
                        self.assertEqual((checkout / relative).read_bytes(), content)


if __name__ == '__main__':
    unittest.main()
