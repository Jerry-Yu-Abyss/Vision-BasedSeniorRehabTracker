"""Launcher discovery/failure tests do not open installed applications."""

from pathlib import Path
import subprocess
import tempfile
import unittest
from unittest import mock

from rehab_records.camo_launcher import launch_camo


class CamoLauncherTests(unittest.TestCase):
    def setUp(self):
        self.platform = mock.patch('rehab_records.camo_launcher.sys.platform', 'win32')
        self.platform.start()
        self.addCleanup(self.platform.stop)
        # Replacing/restoring the real Windows environment can drop inherited
        # empty Git configuration values. Isolate only this module's OS facade.
        self.environment = mock.patch('rehab_records.camo_launcher.os',
            mock.Mock(environ={'APPDATA': '', 'PROGRAMDATA': ''}))
        self.environment.start()
        self.addCleanup(self.environment.stop)

    def test_store_install_uses_registered_app_identity(self):
        app_id = 'ReincubateLtd.CamoStudio_9bq3v28c93p4r!App'
        with mock.patch('rehab_records.camo_launcher.subprocess.run', return_value=mock.Mock(stdout='"'+app_id+'"')) as discover, \
             mock.patch('rehab_records.camo_launcher.subprocess.Popen') as launch:
            self.assertIn('已送出', launch_camo())
        self.assertEqual(launch.call_args.args[0][-1], 'shell:AppsFolder\\'+app_id)
        self.assertNotIn('shell', discover.call_args.kwargs)

    def test_desktop_install_uses_existing_start_menu_shortcut(self):
        with tempfile.TemporaryDirectory() as folder:
            shortcut = Path(folder)/'Microsoft/Windows/Start Menu/Programs/Camo/Camo Studio.lnk'
            shortcut.parent.mkdir(parents=True)
            shortcut.touch()
            with mock.patch.dict('rehab_records.camo_launcher.os.environ', {'APPDATA': folder}), \
                 mock.patch('rehab_records.camo_launcher.os.startfile', create=True) as start, \
                 mock.patch('rehab_records.camo_launcher.subprocess.run') as discover:
                launch_camo()
            start.assert_called_once_with(str(shortcut))
            discover.assert_not_called()

    def test_missing_or_unexpected_identity_does_not_launch(self):
        for output in ('', '[]', '"Other.App_xxx!App"', '{}'):
            with mock.patch('rehab_records.camo_launcher.subprocess.run', return_value=mock.Mock(stdout=output)), \
                 mock.patch('rehab_records.camo_launcher.subprocess.Popen') as launch:
                with self.assertRaisesRegex(RuntimeError, '找不到'):
                    launch_camo()
                launch.assert_not_called()

    def test_discovery_timeout_and_invalid_output_have_manual_recovery(self):
        for error in (subprocess.TimeoutExpired('powershell', 15), OSError('unavailable')):
            with mock.patch('rehab_records.camo_launcher.subprocess.run', side_effect=error):
                with self.assertRaisesRegex(RuntimeError, '手動開啟'):
                    launch_camo()
        with mock.patch('rehab_records.camo_launcher.subprocess.run', return_value=mock.Mock(stdout='invalid json')):
            with self.assertRaisesRegex(RuntimeError, '手動開啟'):
                launch_camo()

    def test_non_windows_explains_manual_launch(self):
        with mock.patch('rehab_records.camo_launcher.sys.platform', 'linux'), \
             mock.patch('rehab_records.camo_launcher.subprocess.run') as discover:
            with self.assertRaisesRegex(RuntimeError, '手動開啟'):
                launch_camo()
            discover.assert_not_called()
