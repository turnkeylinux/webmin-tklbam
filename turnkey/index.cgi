#!/usr/bin/perl
use strict;
use warnings;
require 'turnkey-lib.pl';

my ($hub) = hub_call('status', '--local', '--read-only');
my ($cert) = cert_call('status');

my $connection = connection_state($hub);
my $needs_hub = manage_allowed() && $connection =~ /^(?:Not connected|Reconnect needed)$/;
my $needs_certificate = manage_allowed() && $cert->{'configurable'} && !$cert->{'managed'};
my ($expiry, $date) = expiry_status($cert->{'expires'});

view_page('TurnKey');
print ui_subheading('Hub connection');
print '<p>', e($connection), '</p>';
button_link(turnkey_path('hub.cgi'),
    $needs_hub && $connection eq 'Not connected' ? 'Connect to TurnKey Hub' : 'View Hub connection',
    $needs_hub);

print ui_subheading('HTTPS certificates');
my $tls = !%$cert ? 'Certificate settings unavailable'
    : $date ? "$expiry $date" : 'No current certificate';
print '<p>', e($tls), '</p>';
button_link(turnkey_path('certificate.cgi'),
    $needs_certificate ? "Get a Let's Encrypt certificate" : 'View HTTPS certificates',
    !$needs_hub && $needs_certificate);

if (foreign_available('tklbam')) {
    print ui_subheading('Backups');
    my $backup = backup_state($hub);
    print '<p>', e($backup), '</p>' if $backup;
    button_link(webmin_path('/tklbam/'), 'Open Backup and Migration');
}

turnkey_footer(1);
