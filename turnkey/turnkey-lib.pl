BEGIN { push(@INC, '..'); }
use WebminCore;
use strict;
use warnings;
use JSON::PP qw(decode_json encode_json);
use IPC::Open3;
use Time::Local qw(timegm);
use POSIX qw(strftime);

our %in;

init_config();

use constant HUB => '/usr/lib/inithooks/bin/turnkey-hub';
use constant CERT => '/usr/lib/confconsole/plugins.d/Lets_Encrypt/certificate_service.py';

sub e { return html_escape($_[0] // ''); }

sub view_page {
    my ($title) = @_;
    ui_print_header(undef, $title, '', undef, 0, 1);
    print '<link rel="stylesheet" href="', e(turnkey_path('turnkey.css')), '">';
    print '<div class="turnkey-page">';
}

sub manage_allowed {
    my %acl = get_module_acl();
    return ($acl{'manage'} || '') eq '1' && !is_readonly_mode();
}

sub require_post {
    error('Submit this action from its TurnKey settings page.') unless ($ENV{'REQUEST_METHOD'} || '') eq 'POST';
    error('You have permission to view these settings only.') unless manage_allowed();
    # Require the browser to have submitted from this Webmin origin, even on
    # installations which have disabled Webmin's general referer checks.
    my $host = $ENV{'HTTP_HOST'} || '';
    my $origin = $ENV{'HTTP_ORIGIN'} || '';
    my $referer = $ENV{'HTTP_REFERER'} || '';
    my $scheme = lc($ENV{'HTTPS'} || '') =~ /\A(?:on|1)\z/ ? 'https' : 'http';
    my $site = "$scheme://$host";
    error('Open the TurnKey settings page and submit the action again.')
        if !$host || ($origin ? lc($origin) ne lc($site) : $referer !~ m{^\Q$site\E/}i)
        || ($ENV{'HTTP_SEC_FETCH_SITE'} || '') =~ /^(?:same-site|cross-site)$/;
}

sub read_input {
    error('The form is too large.') if ($ENV{'CONTENT_LENGTH'} || 0) > 16384;
    # Authentic uses POST for ordinary navigation. Parse form and query
    # separately so only a form body can nominate a mutation.
    my %query;
    ReadParse(\%query, 'GET');
    error('Submit this action from its TurnKey settings page.') if exists($query{'action'});
    if (($ENV{'REQUEST_METHOD'} || '') eq 'POST') {
        local $ENV{'QUERY_STRING'} = '';
        ReadParse();
    }
    my $write = length($in{'action'} || '') > 0;
    if (!$write) {
        for my $key (qw(step return notice reconnect renewal)) {
            $in{$key} = $query{$key} if exists($query{$key});
        }
    }
    # ReadParse combines repeated inputs with NUL. Each form field here
    # represents a single value, including where the value contains newlines.
    for my $v (values %in) {
        error('Submit each form field once.') if defined($v) && $v =~ /\x00/;
    }
    require_post() if $write;
    return $write;
}

sub command_json {
    my ($input, $path, @args) = @_;
    my ($writer, $reader, $pid, $output, $status);
    my $ok = eval {
        open my $discard, '>', '/dev/null' or die "open: $!";
        $pid = open3($writer, $reader, $discard, $path, @args);
        if (defined($input)) {
            local $SIG{'PIPE'} = 'IGNORE';
            print {$writer} encode_json($input);
        }
        close $writer;
        {
            local $/;
            $output = <$reader>;
        }
        close $reader;
        waitpid($pid, 0);
        $status = $?;
        1;
    };
    my $result = $ok && defined($output) ? eval { decode_json($output) } : undef;
    return ({}, 1) unless ref($result) eq 'HASH';
    return ($result, $status != 0);
}

sub hub_call {
    return command_json(undef, HUB, @_, '--json');
}

sub cert_call {
    my ($action, $input) = @_;
    return command_json($input, CERT, $action);
}

sub webmin_path {
    my ($path) = @_;
    return (get_webprefix() || '') . $path;
}

sub turnkey_path { return webmin_path('/turnkey/' . $_[0]); }

sub turnkey_javascript {
    print '<script src="', e(turnkey_path('turnkey.js')), '" defer></script>';
}

sub hidden { return ui_hidden(@_); }

sub action_form {
    my ($page, $action, $label, $fields, $primary) = @_;
    print ui_form_start($page, 'post'), hidden('action', $action);
    for my $key (sort keys %{$fields || {}}) {
        print hidden($key, $fields->{$key});
    }
    print '<p><button type="submit" class="btn btn-', ($primary ? 'primary' : 'default'),
        '">', e($label), '</button></p>', ui_form_end();
}

sub button_link {
    my ($target, $label, $primary, $new_tab) = @_;
    print '<p><a class="btn btn-', ($primary ? 'primary' : 'default'),
        '" href="', e($target), '"', ($new_tab ? ' target="_blank" rel="noopener noreferrer"' : ''),
        '>', e($label), '</a></p>';
}

sub message {
    my ($text, $failure) = @_;
    return unless defined($text) && length($text);
    print '<div class="alert alert-', ($failure ? 'warning' : 'info'),
          '" role="', ($failure ? 'alert' : 'status'), '">', e($text), '</div>';
}

sub turnkey_footer {
    print '</div>';
    if ($_[0]) {
        ui_print_footer('/', 'Webmin');
    } else {
        ui_print_footer(turnkey_path(''), 'TurnKey settings');
    }
}

sub connection_state {
    my ($state) = @_;
    return 'Unavailable' unless $state && %$state;
    return 'Reconnect needed' if ($state->{'status'} || '') eq 'revoked';
    return ($state->{'connection_status'} || '') eq 'linked' ? 'Connected' : 'Not connected';
}

sub mail_ready {
    my ($state) = @_;
    return !$state->{'setup_pending'} && ($state->{'connection_status'} || '') eq 'linked'
        && ($state->{'mode'} || '') eq 'hub' && ($state->{'status'} || '') eq 'ready';
}

sub mail_state {
    my ($state) = @_;
    return 'Setting up' if $state->{'setup_pending'};
    return 'Ready' if mail_ready($state);
    return 'Not connected' if ($state->{'connection_status'} || '') ne 'linked';
    my $service = ($state->{'services'} || {})->{'mail'} || {};
    return 'Disabled in the Hub' if exists($service->{'enabled'}) && !$service->{'enabled'};
    return 'Manual SMTP' if ($state->{'mode'} || '') eq 'custom' ||
                            ($state->{'mail_preference'} || '') eq 'manual';
    return 'Needs attention' if ($state->{'status'} || '') =~ /^(?:error|revoked)$/;
    return 'Not configured';
}

sub backup_state {
    my ($state) = @_;
    my $service = ($state->{'services'} || {})->{'backup'} || {};
    my %labels = ('active' => 'Access granted', 'ready' => 'Access granted',
                  'disabled' => 'Disabled in the Hub', 'setup_required' => 'Setup needed',
                  'secret_required' => 'Setup needed', 'aws_required' => 'AWS storage needed');
    return $labels{$service->{'status'} || ''} || '';
}

sub expiry_status {
    my ($iso) = @_;
    return ('', '') unless ($iso || '') =~
        /\A(\d{4})-(\d{2})-(\d{2})T(\d{2}):(\d{2}):(\d{2})(?:\.\d+)?(?:\+00:00|Z)\z/;
    my ($year, $month, $day, $hour, $min, $sec) = ($1, $2, $3, $4, $5, $6);
    my $timestamp = eval { timegm($sec, $min, $hour, $day, $month - 1, $year) };
    return ('', '') unless defined($timestamp);
    my $date = strftime('%e %b %Y', gmtime($timestamp));
    $date =~ s/^ +//;
    return ($timestamp < time() ? 'Expired' : 'Expires', $date);
}

sub pairing_valid {
    my ($pending) = @_;
    return ($pending->{'status'} || '') eq 'pending'
        && ($pending->{'user_code'} || '') =~ /\A[A-Z0-9]{4}-[A-Z0-9]{4}\z/;
}

sub shown_interval {
    my ($interval, $default) = @_;
    return defined($interval) && $interval =~ /\A[0-9]+\z/ && $interval >= 3 && $interval <= 60
        ? $interval : $default;
}

sub json_response {
    my ($result) = @_;
    print "Content-Type: application/json\r\nCache-Control: no-store\r\n\r\n", encode_json($result);
}

1;
