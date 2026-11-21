#!/usr/bin/perl
use strict;
use warnings;
our %in;
require 'turnkey-lib.pl';

my $post = read_input();
my $back = ($in{'return'} || '') eq 'backup' && foreign_available('tklbam');
my %back = $back ? ('return' => 'backup') : ();
my $route = '/turnkey/hub.cgi';
my $page = turnkey_path('hub.cgi');
my $return = $back ? 'return=backup&' : '';
my $action = $post ? ($in{'action'} || '') : '';
my %notices = (
    'expired' => 'The connection code expired. Start a new connection to continue.',
    'denied' => 'The connection was declined. Start a new connection to try again.',
    'replaced' => 'This connection request changed. Check the current request below.',
    'queued' => 'Test email queued. Check the recipient inbox to confirm delivery.',
);
my $notice = $in{'notice'} || '';
my ($message, $problem, $state, $pending);
my $recipient = '';

if ($action eq 'poll' || $action eq 'poll-json') {
    my $code = $in{'code'} || '';
    error('Use the connection code shown on the Hub connection page.') unless $code =~ /\A[A-Z0-9]{4}-[A-Z0-9]{4}\z/;
    my ($result, $bad) = hub_call('connect', '--poll', '--expected-code', $code, '--background');
    my $outcome =
        $bad ? 'unavailable'
        : ($result->{'connection_status'} || '') eq 'linked' ? 'linked'
        : ($result->{'status'} || 'unavailable');
    if ($action eq 'poll-json') {
        json_response({outcome => $outcome, interval => shown_interval($result->{'interval'}, 5)});
        exit;
    }
    if ($outcome eq 'unavailable') {
        $message = 'Could not check approval. Check the server network and try again.';
        $problem = 1;
    } elsif ($outcome ne 'pending') {
        redirect("$route?$return" . 'notice=' . urlize($outcome));
        exit;
    }
} elsif ($action eq 'start' || $action eq 'restart') {
    my ($result, $bad) = $action eq 'restart'
        ? hub_call('connect', '--start')
        : hub_call('connect', '--start', '--resume');
    if (!$bad && ($result->{'user_code'} || '') =~ /\A[A-Z0-9]{4}-[A-Z0-9]{4}\z/) {
        redirect($back ? "$route?return=backup" : $route);
        exit;
    }
    $message = 'Could not prepare a connection code. Check the server network and try again.';
    $problem = 1;
} elsif ($action eq 'refresh' || $action eq 'use-email' || $action eq 'test-email') {
    my ($result, $bad);
    if ($action eq 'refresh') {
        ($result, $bad) = hub_call('status');
    } elsif ($action eq 'use-email') {
        ($result, $bad) = hub_call('use-hub');
    } else {
        $recipient = $in{'recipient'} || '';
        my ($local) = hub_call('status', '--local', '--read-only');
        if (!mail_ready($local)) {
            ($result, $bad) = ({message => 'Wait for Hub email setup to finish, then send the test again.'}, 1);
        } elsif (length($recipient) > 254 || $recipient !~ /\A[^\s\@]+\@[^\s\@]+\z/) {
            ($result, $bad) = ({message => 'Enter an email address to receive the test message.'}, 1);
        } else {
            ($result, $bad) = hub_call('test', '--recipient', $recipient);
        }
    }
    if (!$bad && $action eq 'test-email' && ($result->{'status'} || '') eq 'queued') {
        redirect("$route?$return" . 'notice=queued');
        exit;
    }
    $message = $result->{'message'} || ($bad ? 'The Hub could not complete this action. Try again.' :
        $action eq 'refresh' ? 'Connection status checked.' : 'Hub email selected.');
    $problem = $bad;
    $state = $result if !$bad && $action ne 'test-email';
} elsif ($action) {
    error('Choose an action on the Hub connection page.');
}

my $cannot_read;
if (!$state) {
    ($state, $cannot_read) = hub_call('status', '--local', '--read-only');
}
($pending) = hub_call('connect', '--pending');
my $can_manage = manage_allowed();
my $linked = ($state->{'connection_status'} || '') eq 'linked';
my $reconnect = !$post && ($in{'reconnect'} || '') eq '1';

view_page('Hub connection');
message($message || $notices{$notice}, $problem || $notice =~ /^(?:expired|denied|replaced)$/);
message('You have permission to view these settings only.', 0) unless $can_manage;
if ($cannot_read) {
    message('Hub connection status is unavailable. Update the TurnKey Hub tools on this server, then reload this page.', 1);
} elsif (pairing_valid($pending) && $can_manage && !$reconnect) {
    my $code = $pending->{'user_code'};
    my $interval = shown_interval($pending->{'interval'}, 5);
    print ui_subheading('Approve the connection');
    print '<p>Sign in to TurnKey Hub and match this code before you approve. Then return to this tab.</p>';
    print '<p>Connection code: <strong>', e($code), '</strong></p>';
    button_link("https://hub.turnkeylinux.org/connect?code=$code", 'Open TurnKey Hub to approve', 1, 1);
    print '<p id="turnkey-pairing-status" role="status" aria-live="polite">Waiting for approval.</p>';
    print '<div id="turnkey-pairing" data-interval="', $interval, '" data-backup="', ($back ? '1' : '0'), '">';
    action_form($page, 'poll', 'Check again', {%back, 'code' => $code});
    print '</div><details><summary>Replace connection code</summary><p>Starting over will replace this request in every tab.</p>';
    action_form($page, 'restart', 'Start a new connection', \%back);
    print '</details>';
    turnkey_javascript();
} elsif ($reconnect && $can_manage && $linked) {
    print ui_subheading('Reconnect to TurnKey Hub');
    print '<p>Approving a connection can change the Hub account and the services this server can use. The current account stays connected until approval.</p>';
    action_form($page, 'start', 'Continue to approval', \%back, 1);
    button_link($back ? "$page?return=backup" : $page, 'Back to Hub connection');
} elsif (!$linked) {
    print ui_subheading('Not connected');
    print '<p>Connect this server to use Hub services such as app email delivery and backups.</p>';
    action_form($page, 'start', ($notice =~ /^(?:expired|denied)$/ ? 'Start a new connection' : 'Connect to TurnKey Hub'),
                \%back, 1) if $can_manage;
} else {
    print ui_subheading(connection_state($state) eq 'Reconnect needed' ? 'Reconnect needed' : 'Connected to TurnKey Hub');
    print '<dl><dt>App email delivery</dt><dd>', e(mail_state($state)), '</dd>';
    print '<dt>Backups</dt><dd>', e(backup_state($state) || 'Status unavailable'), '</dd></dl>';
    if ($state->{'setup_pending'}) {
        print '<p role="status" id="turnkey-provisioning" data-endpoint="', e(turnkey_path('status.cgi?section=hub')),
            '">Hub services are still being configured. This page checks for progress automatically.</p>';
        turnkey_javascript();
    }

    if ($back) {
        button_link(webmin_path('/tklbam/'), 'Return to backup setup', 1);
    }

    if ($can_manage) {
        if (mail_ready($state)) {
            print ui_subheading('Test app email delivery');
            print ui_form_start($page, 'post'), hidden('action', 'test-email');
            print hidden('return', 'backup') if $back;
            print ui_table_start();
            print ui_table_row('<label for="recipient">Recipient email address</label>',
                '<input class="ui_textbox form-control" name="recipient" id="recipient" type="email" maxlength="254" size="35" value="' . e($recipient) . '">');
            print ui_table_end(), ui_form_end([[undef, 'Send test email']]);
        } elsif (!$state->{'setup_pending'} && mail_state($state) ne 'Disabled in the Hub'
            && ($state->{'status'} || '') ne 'revoked') {
            action_form($page, 'use-email', 'Use Hub email', \%back);
        }
        action_form($page, 'refresh', 'Refresh status', \%back);
        button_link($page . '?' . $return . 'reconnect=1', 'Reconnect to Hub');
    }
    button_link('https://hub.turnkeylinux.org/', 'Manage services in TurnKey Hub', 0, 1);
}
if ($back && !$linked) {
    button_link(webmin_path('/tklbam/'), 'Return to backup setup');
}
turnkey_footer();
