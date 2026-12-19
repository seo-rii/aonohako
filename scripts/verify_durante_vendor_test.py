import subprocess
import sys
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest

from verify_durante_vendor import verify


class VendorRevisionTests(unittest.TestCase):
    def test_v14_backport_checks_revision_and_both_runtime_patches(self):
        with TemporaryDirectory() as temporary:
            tree = Path(temporary) / 'durante'
            script = Path(__file__).with_name('verify_durante_vendor.py')
            subprocess.run([sys.executable, script, '--version', 'v14r1', '--output', tree],
                           check=True, stdout=subprocess.DEVNULL)
            verify(tree, 'v14r1')
            with self.assertRaisesRegex(ValueError, 'unexpected upstream commit for v14$'):
                verify(tree, 'v14')

            for name in ('dynamorio-vfork-lifetime.patch', 'dynamorio-code-replay.patch'):
                with self.subTest(patch=name):
                    patch = tree / 'toolkit' / 'patches' / name
                    original = patch.read_bytes()
                    patch.write_bytes(original + b'\n')
                    with self.assertRaisesRegex(ValueError, 'vendor source hash mismatch'):
                        verify(tree, 'v14r1')
                    patch.write_bytes(original)


if __name__ == '__main__':
    unittest.main()
