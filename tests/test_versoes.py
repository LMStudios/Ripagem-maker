import json, re, unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent


class VersionTests(unittest.TestCase):
    """VERSION é a fonte única: o shell, o instalador e as notas de versão seguem o mesmo número."""

    def test_electron_shell_matches_version_file(self):
        version = (ROOT / 'VERSION').read_text(encoding='utf-8').strip()
        package = json.loads((ROOT / 'electron/package.json').read_text(encoding='utf-8'))
        lock = json.loads((ROOT / 'electron/package-lock.json').read_text(encoding='utf-8'))
        self.assertEqual(package['version'], version)
        self.assertEqual(lock['version'], version)
        self.assertEqual(lock['packages']['']['version'], version)
        self.assertIn('-' + version + '-', package['build']['artifactName'])

    def test_changelog_starts_with_current_version(self):
        version = (ROOT / 'VERSION').read_text(encoding='utf-8').strip()
        first = re.search(r'^## (\S+)', (ROOT / 'CHANGELOG.md').read_text(encoding='utf-8'), re.M)
        self.assertEqual(first.group(1), version)


if __name__ == '__main__':
    unittest.main()
