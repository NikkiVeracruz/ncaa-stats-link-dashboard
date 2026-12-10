"""Runs the browser-side ESPN link tests with Node (the pre-merge workflow already uses Node)."""
import shutil
import subprocess
import unittest
from pathlib import Path


class SiteEspnLinks(unittest.TestCase):
    @unittest.skipUnless(shutil.which("node"), "node is not installed")
    def test_site_script(self):
        script = Path(__file__).with_name("espn_links_site_test.js")
        result = subprocess.run(["node", str(script)], capture_output=True, text=True, timeout=60)
        self.assertEqual(result.returncode, 0, result.stdout + result.stderr)
        self.assertIn("site ESPN link tests passed", result.stdout)


if __name__ == "__main__":
    unittest.main()
