#!/usr/bin/perl
use strict;
use warnings;
BEGIN { push @INC, '..'; }
use WebminCore;
use JSON::PP qw(decode_json);
use POSIX qw(strftime);
use Time::Local qw(timegm);

our %in;
init_config();

sub e { html_escape($_[0] // '') }

sub read_request {
    error('The form is too large.') if ($ENV{'CONTENT_LENGTH'} || 0) > 16384;
    my %query;
    ReadParse(\%query, 'GET');
    error('Submit this action from the Security Updates page.') if exists $query{'action'};
    if (($ENV{'REQUEST_METHOD'} || '') eq 'POST') {
        local $ENV{'QUERY_STRING'} = '';
        ReadParse();
    }
    for my $v (values %in) {
        error('Submit each form field once.') if defined($v) && $v =~ /\x00/;
    }
    return unless length($in{'action'} || '');
    error('Choose an action on the Security Updates page.') unless $in{'action'} eq 'install';
    error('You have permission to view these settings only.') if is_readonly_mode();
    error('Submit this action from the Security Updates page.')
        unless ($ENV{'REQUEST_METHOD'} || '') eq 'POST';
    # Match the origin check used by the other TurnKey Webmin settings pages.
    my $host = $ENV{'HTTP_HOST'} || '';
    my $origin = $ENV{'HTTP_ORIGIN'} || '';
    my $referer = $ENV{'HTTP_REFERER'} || '';
    my $scheme = lc($ENV{'HTTPS'} || '') =~ /\A(?:on|1)\z/ ? 'https' : 'http';
    my $site = "$scheme://$host";
    error('Open this page in Webmin and submit the action again.')
        if !$host || ($origin ? lc($origin) ne lc($site) : $referer !~ m{^\Q$site\E/}i)
        || ($ENV{'HTTP_SEC_FETCH_SITE'} || '') =~ /^(?:same-site|cross-site)$/;
    return 1;
}

sub status {
    my $output = '';
    my $pid = open(my $cmd, '-|');
    return {} unless defined $pid;
    if (!$pid) {
        open STDERR, '>', '/dev/null' or exit 1;
        exec '/usr/sbin/turnkey-security-updates-status', '--json';
        exit 1;
    }
    { local $/; $output = <$cmd> // ''; }
    close $cmd or return {};
    my $decoded = eval { decode_json($output) };
    return ref($decoded) eq 'HASH' ? $decoded : {};
}

sub parse_date {
    my ($value) = @_;
    return undef unless ($value || '') =~ /\A(\d{4})-(\d\d)-(\d\d)T(\d\d):(\d\d):(\d\d)(?:\.\d+)?(?:Z|\+00:00)\z/;
    my $time = eval { timegm($6, $5, $4, $3, $2 - 1, $1) };
    return undef unless defined $time && $time <= time() + 60;
    return $time;
}

sub friendly_date {
    my ($value) = @_;
    my $time = parse_date($value);
    return defined $time ? strftime('%d %b %Y, %H:%M', localtime($time)) : '';
}

sub show_status {
    my ($state) = @_;
    my $daily = ref($state->{'daily'}) eq 'HASH' ? $state->{'daily'} : {};
    my $result = $daily->{'result'} || 'unknown';
    my $attempt = friendly_date($daily->{'last_attempt'});
    my $success = friendly_date($daily->{'last_success'});
    print ui_subheading('Daily security updates');
    my $success_time = parse_date($daily->{'last_success'});
    if ($result eq 'success' && defined($success_time) && time() - $success_time > 48 * 60 * 60) {
        print '<p role="alert"><strong>Daily update is overdue.</strong></p>',
            '<p>Last successful update: ', e($success), '.</p>';
    } elsif ($result eq 'success' && $success) {
        print '<p>Last successful update: <strong>', e($success), '</strong></p>';
    } elsif ($result eq 'failed' || $result eq 'interrupted') {
        print '<p role="alert"><strong>Daily update ', ($result eq 'failed' ? 'failed' : 'was interrupted'),
            '</strong>', ($attempt ? ' on ' . e($attempt) : ''), '.</p>';
        print '<p>Last successful update: ', e($success), '.</p>' if $success;
        my %stages = ('repository refresh' => 'The package information could not be refreshed.',
                      'package cleanup' => 'Package cleanup failed.',
                      'security update installation' => 'The security updates could not be installed.');
        print '<p>', e($stages{$daily->{'failure_stage'}}), '</p>'
            if defined($daily->{'failure_stage'}) && exists($stages{$daily->{'failure_stage'}});
    } elsif ($result eq 'running') {
        print '<p role="status">Daily security update in progress.</p>';
    } else {
        print '<p>Daily security update status is unavailable.</p>';
        print '<p>Last successful update: ', e($success), '.</p>' if $success;
    }
    print '<p>For diagnostic details, run <code style="white-space:nowrap">sudo security-updates --status</code> in a shell.</p>'
        if $result eq 'failed' || $result eq 'interrupted';
    return $result;
}

my $install = read_request();
if ($install) {
    ui_print_unbuffered_header(undef, 'Install security updates', '');
    print '<p>Installing security updates. Keep this page open until the update finishes.</p><pre>';
    $| = 1;
    my $pid = open(my $cmd, '-|');
    my $ok = 0;
    if (defined $pid && !$pid) {
        sysopen STDIN, '/dev/null', 0 or do { print "Could not start the update.\n"; exit 1; };
        open STDERR, '>&', STDOUT or do { print "Could not start the update.\n"; exit 1; };
        exec '/usr/sbin/turnkey-install-security-updates';
        exit 1;
    } elsif (defined $pid) {
        while (my $line = <$cmd>) {
            $line =~ s/\e\[[0-9;?]*[ -\/]*[\@-~]//g;
            print e($line);
        }
        $ok = close $cmd;
    }
    # The shared status can belong to a different run, including an automatic
    # update overlapping this request. Only report this command's own result.
    my $message = $ok ? 'The update command finished. Review the output above for any errors.'
        : 'Security update failed. Review the output above.';
    print '</pre><p role="', ($ok ? 'status' : 'alert'), '"><strong>',
        e($message), '</strong></p>';
    print '<p><a href="logs.cgi">View update logs</a></p>';
    ui_print_footer('index.cgi', 'Security Updates');
    exit;
}

ui_print_header(undef, 'Security Updates', '', undef, 0, 1);
my $result = show_status(status());
if (is_readonly_mode()) {
    print '<p>You have permission to view these settings only.</p>';
} elsif ($result ne 'running') {
    print '<p>Installing updates can take a few minutes. Keep the next page open until it finishes.</p>';
    print ui_form_start('index.cgi', 'post'), ui_hidden('action', 'install');
    print '<p><button class="btn btn-primary" type="submit">Install security updates</button></p>', ui_form_end();
}
print '<p><a href="logs.cgi">View update logs</a></p>' unless is_readonly_mode();
ui_print_footer('/', 'Webmin');
