#!/usr/bin/perl
use strict;
use warnings;
BEGIN { push @INC, '..'; }
use WebminCore;
use Fcntl qw(SEEK_END SEEK_SET);

init_config();
error('You have permission to view these settings only.') if is_readonly_mode();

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

ui_print_header(undef, 'Security update logs', '', undef, 0, 1);
show_log('Daily update', '/var/lib/turnkey-security-updates/daily.log');
show_log('Manual update', '/var/log/inithooks/secupdates.log');
ui_print_footer('index.cgi', 'Security Updates');
