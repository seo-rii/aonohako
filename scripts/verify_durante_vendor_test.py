import subprocess
import sys
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest

from verify_durante_vendor import verify


class VendorRevisionTests(unittest.TestCase):
    def test_v15r1_preserves_v15_and_uses_the_backported_runtime(self):
        with TemporaryDirectory() as temporary:
            roots = {}
            script = Path(__file__).with_name('verify_durante_vendor.py')
            for version in ('v14r1', 'v15', 'v15r1'):
                roots[version] = Path(temporary) / version
                subprocess.run([sys.executable, script, '--version', version, '--output', roots[version]],
                               check=True, stdout=subprocess.DEVNULL)

            old, new = roots['v15'], roots['v15r1']
            patch = 'toolkit/patches/dynamorio-code-replay.patch'
            self.assertNotEqual((new / patch).read_bytes(), (old / patch).read_bytes())
            self.assertEqual((new / patch).read_bytes(), (roots['v14r1'] / patch).read_bytes())
            self.assertFalse((old / 'client/fp_flow.h').exists())
            self.assertTrue((new / 'client/fp_flow.h').is_file())
            with self.assertRaisesRegex(ValueError, 'unexpected upstream commit'):
                verify(new, 'v15')
            for path in (patch, 'client/fp_flow.h', 'client/durante.c'):
                with self.subTest(path=path):
                    file = new / path
                    data = file.read_bytes()
                    file.write_bytes(data + b'\n')
                    with self.assertRaisesRegex(ValueError, 'vendor source hash mismatch'):
                        verify(new, 'v15r1')
                    file.write_bytes(data)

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
