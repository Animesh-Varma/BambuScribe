import json
import os
from pathlib import Path
import tempfile
import unittest
from unittest.mock import MagicMock, patch

import local_start


class LauncherTest(unittest.TestCase):
    def test_configure(self):
        with tempfile.TemporaryDirectory() as root:
            path = Path(root) / "config.json"
            with patch('builtins.input', side_effect=['172.16.0.8', 'Demo123']), \
                    patch('getpass.getpass', return_value='dummy'):
                local_start.configure(path)
            self.assertEqual(path.stat().st_mode & 0o777, 0o600)
            self.assertEqual(json.loads(path.read_text())['SERIAL_NUMBER'], 'Demo123')
            previous = path.read_bytes()
            with patch('builtins.input', return_value='127.0.0.1'), self.assertRaises(SystemExit):
                local_start.configure(path)
            self.assertEqual(path.read_bytes(), previous)

    def test_existing_config(self):
        app = MagicMock()
        with tempfile.TemporaryDirectory() as root:
            path = Path(root) / "config.json"
            path.write_text('{"existing": true}')
            with patch('local_start.Path', return_value=path), patch.object(os, 'umask'), \
                    patch.dict('sys.modules', app=app), patch('sys.argv', ['local_start.py']):
                local_start.main()
            self.assertEqual(path.read_text(), '{"existing": true}')
            app.app.run.assert_called_once_with(host="127.0.0.1", port=5050, debug=False, threaded=True)
