#!/usr/bin/env python3
"""Offline release-notifier regressions; no network, desktop or board access."""

import importlib.util
import json
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest
from unittest.mock import patch

SCRIPT = Path(__file__).with_name('check-kernel-releases.py')
spec = importlib.util.spec_from_file_location('release_monitor', SCRIPT)
monitor = importlib.util.module_from_spec(spec)
spec.loader.exec_module(monitor)


def feed(stable='7.2.10', eol=False):
    return {'latest_stable': {'version': stable}, 'releases': [
        {'moniker': 'stable', 'version': stable, 'iseol': eol},
        {'moniker': 'mainline', 'version': '7.3-rc6', 'iseol': False},
        {'moniker': 'longterm', 'version': '6.18.55', 'iseol': False}]}


class ReleaseMonitorTests(unittest.TestCase):
    def test_patch_update(self):
        findings, latest = monitor.alerts(feed(), '7.2.9')
        self.assertEqual(latest, '7.2.10')
        self.assertEqual([key for key, _ in findings], ['patch:7.2.10'])

    def test_current_baseline(self):
        self.assertEqual(monitor.alerts(feed('7.2.9'), '7.2.9')[0], [])

    def test_missing_branch_does_not_assert_eol(self):
        findings, _ = monitor.alerts(feed('7.3.1'), '7.2.9')
        self.assertEqual([key for key, _ in findings], ['unlisted:7.2', 'branch:7.3'])
        self.assertIn('check maintenance/EOL', findings[0][1])

    def test_new_release_still_listed_as_mainline(self):
        value = {'latest_stable': {'version': '7.4'}, 'releases': [
            {'moniker': 'mainline', 'version': '7.4', 'iseol': False},
            {'moniker': 'stable', 'version': '7.3.11', 'iseol': False}]}
        self.assertEqual(monitor.alerts(value, '7.4'), ([], '7.4'))
        self.assertEqual([key for key, _ in monitor.alerts(value, '7.3.11')[0]], ['branch:7.4'])

    def test_explicit_eol(self):
        findings, _ = monitor.alerts(feed('7.2.9', True), '7.2.9')
        self.assertEqual([key for key, _ in findings], ['eol:7.2'])

    def test_malformed_feed_refused(self):
        for value in ({'latest_stable': {'version': '7.2.9'}, 'releases': []},
                      {'latest_stable': {'version': '7.2.9'}, 'releases': feed()['releases']},
                      feed('7.2.10; reboot')):
            with self.assertRaises(ValueError):
                monitor.alerts(value, '7.2.9')

    def test_false_eol_string_refused(self):
        value = feed()
        value['releases'][0]['iseol'] = 'false'
        with self.assertRaises(ValueError):
            monitor.alerts(value, '7.2.9')

    def test_duplicate_alerts_and_new_patch(self):
        with tempfile.TemporaryDirectory() as temp:
            fixture = Path(temp) / 'feed.json'
            state = Path(temp) / 'state.json'
            def run():
                return subprocess.run([sys.executable, str(SCRIPT), '--baseline', '7.2.9', '--state', str(state),
                                       '--feed-file', str(fixture)], capture_output=True, text=True)
            fixture.write_text(json.dumps(feed()))
            first = run()
            self.assertEqual(first.returncode, 0, first.stderr)
            self.assertIn('ALERT:', first.stdout)
            second = run()
            self.assertEqual(second.returncode, 0, second.stderr)
            self.assertNotIn('ALERT:', second.stdout)
            fixture.write_text(json.dumps(feed('7.2.11')))
            self.assertIn('ALERT:', run().stdout)
            before = state.read_bytes()
            fixture.write_text('{}')
            self.assertEqual(run().returncode, 1)
            self.assertEqual(state.read_bytes(), before)

    def test_failed_desktop_delivery_does_not_mark_seen(self):
        with tempfile.TemporaryDirectory() as temp:
            fixture = Path(temp) / 'feed.json'
            state = Path(temp) / 'state.json'
            fixture.write_text(json.dumps(feed()))
            argv = ['check', '--baseline', '7.2.9', '--state', str(state), '--feed-file', str(fixture), '--desktop-notify']
            with patch.object(sys, 'argv', argv), \
                 patch.object(monitor.subprocess, 'run', side_effect=OSError('no notification bus')):
                self.assertEqual(monitor.main(), 1)
            self.assertFalse(state.exists())


if __name__ == '__main__':
    unittest.main(verbosity=2)
