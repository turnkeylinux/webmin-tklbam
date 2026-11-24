#!/usr/bin/perl
use strict;
use warnings;
BEGIN { push @INC, '..'; }
use WebminCore;
use Fcntl qw(SEEK_END SEEK_SET);
use JSON::PP qw(decode_json);

init_config();
error('You have permission to view these settings only.') if is_readonly_mode();

sub show_status {
    print ui_subheading('Update status');
    my $pid = open(my $cmd, '-|');
    if (!defined $pid) {
        print '<p>Update status is unavailable.</p>';
        return;
    }
    if (!$pid) {
        open STDERR, '>', '/dev/null' or exit 1;
        exec '/usr/sbin/turnkey-security-updates-status', '--json';
        exit 1;
    }
    local $/;
    my $output = <$cmd> // '';
    my $ok = close $cmd;
    my $status = $ok ? eval { decode_json($output) } : undef;
    if (ref($status) ne 'HASH') {
        print '<p>Update status is unavailable.</p>';
        return;
    }
    my %results = (success => 'Successful', failed => 'Failed',
                   interrupted => 'Interrupted', running => 'In progress', unknown => 'Unavailable');
    my $daily = ref($status->{'daily'}) eq 'HASH' ? $status->{'daily'} : {};
    my @rows = (
        ['Daily update', $results{$daily->{'result'} // ''} // 'Unavailable'],
        ['Last daily attempt (UTC)', $daily->{'last_attempt'}],
        ['Last successful daily update (UTC)', $daily->{'last_success'}],
        ['Daily failure stage', $daily->{'failure_stage'}],
    );
    if (($status->{'source'} // '') eq 'manual') {
        push @rows,
            ['Last manual update', $results{$status->{'result'} // ''} // 'Unavailable'],
            ['Manual failure stage', $status->{'failure_stage'}],
            ['Last manual attempt (UTC)', $status->{'last_attempt'}];
    }
    push @rows,
        ['Last successful package information refresh (UTC)', $status->{'last_check'}],
        ['Last installation (UTC)', $status->{'last_install'}];
    push @rows, ['Reboot required', 'Yes'] if $status->{'reboot_required'};
    print '<dl>';
    for my $row (@rows) {
        next unless defined($row->[1]) && !ref($row->[1]) && length($row->[1]);
        print '<dt>', html_escape($row->[0]), '</dt><dd>', html_escape($row->[1]), '</dd>';
    }
    print '</dl>';
}

sub show_log {
    my ($title, $path) = @_;
    print ui_subheading($title);
    if (!open(my $log, '<', $path)) {
        print '<p>No log is available.</p>';
        return;
    } else {
        # Keep the page bounded even when the manual log has grown for years.
        my $size = -s $log;
        if (defined($size) && $size > 65536) {
            seek($log, -65536, SEEK_END);
            <$log>; # Omit a partial line.
            print '<p>Showing the most recent log output.</p>';
        }
        local $/;
        my $output = <$log> // '';
        close $log;
        $output =~ s/\e\[[0-9;?]*[ -\/]*[\@-~]//g;
        print '<pre>', html_escape($output), '</pre>';
    }
}

ui_print_header(undef, 'Update details', '', undef, 0, 1);
show_status();
show_log('Daily update log', '/var/lib/turnkey-security-updates/daily.log');
show_log('Manual update log', '/var/log/inithooks/secupdates.log');
ui_print_footer('index.cgi', 'Security Updates');
