import json
import os
from pathlib import Path
import subprocess
import tempfile
import unittest
from datetime import datetime, timedelta, timezone


ROOT = Path(__file__).resolve().parents[1]


class SecurityUpdatesPage(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.path = Path(self.temp.name)
        (self.path / 'WebminCore.pm').write_text('''
package WebminCore;
use Exporter 'import';
our @EXPORT = qw(init_config ReadParse error html_escape ui_print_header
    ui_print_unbuffered_header ui_print_footer ui_form_start ui_hidden ui_form_end ui_subheading
    is_readonly_mode);
sub init_config { }
sub ReadParse { if (ref($_[0])) { $_[0]->{action} = $ENV{QUERY_ACTION} if $ENV{QUERY_ACTION}; }
                else { $main::in{action} = $ENV{ACTION} if $ENV{ACTION}; } }
sub error { print "ERROR:$_[0]"; exit 2 }
sub html_escape { my $s = shift; $s =~ s/&/&amp;/g; $s =~ s/</&lt;/g; $s =~ s/>/&gt;/g; return $s }
sub ui_print_header { print "HEADER:$_[1]" }
sub ui_print_unbuffered_header { print "HEADER:$_[1]" }
sub ui_print_footer { print "FOOTER:$_[1]" }
sub ui_form_start { '<form>' }
sub ui_form_end { '</form>' }
sub ui_hidden { '<input>' }
sub ui_subheading { "<h2>$_[0]</h2>" }
sub is_readonly_mode { $ENV{READONLY} }
1;
''')
        self.status = self.path / 'status'
        self.status.write_text('#!/bin/sh\nprintf "%s" "$STATUS"\n')
        self.status.chmod(0o755)
        self.install = self.path / 'install'
        self.install.write_text('#!/bin/sh\nprintf "%s\\n" "$INSTALL_OUTPUT"\nexit "${INSTALL_EXIT:-0}"\n')
        self.install.chmod(0o755)
        code = (ROOT / 'security-updates/index.cgi').read_text()
        code = code.replace('/usr/sbin/turnkey-security-updates-status', str(self.status))
        code = code.replace('/usr/sbin/turnkey-install-security-updates', str(self.install))
        (self.path / 'index.cgi').write_text(code)
        self.daily_log = self.path / 'daily.log'
        self.manual_log = self.path / 'manual.log'
        log_code = (ROOT / 'security-updates/logs.cgi').read_text()
        log_code = log_code.replace('/usr/sbin/turnkey-security-updates-status', str(self.status))
        log_code = log_code.replace('/var/lib/turnkey-security-updates/daily.log', str(self.daily_log))
        log_code = log_code.replace('/var/log/inithooks/secupdates.log', str(self.manual_log))
        (self.path / 'logs.cgi').write_text(log_code)

    def page(self, state=None, **env):
        values = dict(os.environ, STATUS=json.dumps(state or {}), REQUEST_METHOD='GET',
                      HTTP_HOST='server:12321', HTTPS='on', HTTP_ORIGIN='https://server:12321',
                      ACTION='', QUERY_ACTION='', READONLY='')
        values.update(env)
        return subprocess.run(['perl', '-I', str(self.path), str(self.path / 'index.cgi')],
                              env=values, text=True, capture_output=True)

    def test_status_success_failure_running_and_missing(self):
        success = {'daily': {'result': 'success', 'last_success': '2024-01-02T03:04:05Z'}}
        self.assertIn('Last successful update:', self.page(success).stdout)
        failure = {'daily': {'result': 'failed', 'last_attempt': '2024-01-02T03:04:05Z',
                             'last_success': '2024-01-01T03:04:05Z', 'failure_stage': 'repository refresh'}}
        page = self.page(failure).stdout
        self.assertIn('Daily update failed', page)
        self.assertIn('could not be refreshed', page)
        self.assertIn('Install security updates', page)
        self.assertNotIn('sudo', page)
        self.assertIn('View update details and logs', page)
        running = self.page({'daily': {'result': 'running'}}).stdout
        self.assertIn('update in progress', running)
        self.assertNotIn('Install security updates</button>', running)
        self.assertIn('status is unavailable', self.page().stdout)

    def test_readonly_cannot_install(self):
        self.assertNotIn('Install security updates</button>', self.page(READONLY='1').stdout)
        result = self.page(REQUEST_METHOD='POST', ACTION='install', READONLY='1')
        self.assertNotEqual(result.returncode, 0)
        self.assertIn('permission to view', result.stdout)

    def test_success_gets_overdue_after_two_days(self):
        def daily(ago):
            when = (datetime.now(timezone.utc) - ago).strftime('%Y-%m-%dT%H:%M:%SZ')
            return {'daily': {'result': 'success', 'last_success': when}}
        current = self.page(daily(timedelta(hours=12))).stdout
        self.assertIn('Last successful update:', current)
        self.assertNotIn('overdue', current)
        overdue = self.page(daily(timedelta(hours=49))).stdout
        self.assertIn('Daily update is overdue', overdue)
        self.assertIn('Last successful update:', overdue)

    def test_rejects_cross_origin_and_query_actions(self):
        result = self.page(REQUEST_METHOD='POST', ACTION='install', HTTP_ORIGIN='https://evil.example')
        self.assertNotEqual(result.returncode, 0)
        result = self.page(QUERY_ACTION='install')
        self.assertNotEqual(result.returncode, 0)

    def test_install_outputs_escaped_success_and_failure(self):
        result = self.page({'result': 'success'}, REQUEST_METHOD='POST', ACTION='install', INSTALL_OUTPUT='<error>')
        self.assertIn('&lt;error&gt;', result.stdout)
        self.assertIn('The update command finished. Review the output above for any errors.', result.stdout)
        result = self.page(REQUEST_METHOD='POST', ACTION='install', INSTALL_EXIT='1')
        self.assertIn('Security update failed.', result.stdout)
        for unrelated_state in ({'result': 'success'}, {'result': 'running'}, {'result': 'failed'}):
            result = self.page(unrelated_state, REQUEST_METHOD='POST', ACTION='install')
            self.assertIn('The update command finished.', result.stdout)
            self.assertNotIn('Security update finished.', result.stdout)
            self.assertNotIn('Security update failed.', result.stdout)
        result = self.page({'result': 'success'}, REQUEST_METHOD='POST', ACTION='install', INSTALL_EXIT='1')
        self.assertIn('Security update failed.', result.stdout)
        self.assertIn('View update logs', result.stdout)

    def test_logs_are_escaped_bounded_and_restricted(self):
        self.daily_log.write_text('a' * 70000 + '\n<daily error>\n')
        self.manual_log.write_text('<manual error>\n')
        state = {'source': 'manual', 'result': 'failed', 'failure_stage': '<manual failure>',
                 'last_check': '2026-11-24T03:00:00Z',
                 'daily': {'result': 'failed', 'failure_stage': 'repository refresh'}}
        env = dict(os.environ, READONLY='', STATUS=json.dumps(state))
        result = subprocess.run(['perl', '-I', str(self.path), str(self.path / 'logs.cgi')],
                                env=env, text=True, capture_output=True)
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertIn('&lt;daily error&gt;', result.stdout)
        self.assertIn('&lt;manual error&gt;', result.stdout)
        self.assertIn('Daily failure stage', result.stdout)
        self.assertIn('repository refresh', result.stdout)
        self.assertIn('&lt;manual failure&gt;', result.stdout)
        self.assertIn('2026-11-24T03:00:00Z', result.stdout)
        self.assertIn('Showing the most recent log output.', result.stdout)
        self.assertLess(len(result.stdout), 2000)
        env['READONLY'] = '1'
        denied = subprocess.run(['perl', '-I', str(self.path), str(self.path / 'logs.cgi')],
                                env=env, text=True, capture_output=True)
        self.assertNotEqual(denied.returncode, 0)
        self.assertNotIn('daily error', denied.stdout)

    def test_details_remain_available_when_status_is_missing(self):
        self.daily_log.write_text('Refresh failed\n')
        self.status.write_text('#!/bin/sh\nexit 1\n')
        result = subprocess.run(['perl', '-I', str(self.path), str(self.path / 'logs.cgi')],
                                env=dict(os.environ, READONLY=''), text=True, capture_output=True)
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertIn('Update status is unavailable', result.stdout)
        self.assertIn('Refresh failed', result.stdout)


if __name__ == '__main__':
    unittest.main()
