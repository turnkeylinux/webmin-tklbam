#!/usr/bin/perl
use strict;
use warnings;
our %in;
require 'turnkey-lib.pl';

error('Open a TurnKey settings page to view its status.')
    unless ($ENV{'REQUEST_METHOD'} || '') eq 'GET';
ReadParse();
if (($in{'section'} || '') eq 'certificate') {
    my ($status, $failed) = cert_call('status');
    my $job = $status->{'job'};
    if ($failed || ref($job) ne 'HASH') {
        json_response({'state' => 'unavailable'});
    } else {
        json_response({'state' => $job->{'state'}, 'message' => $job->{'message'}});
    }
} elsif (($in{'section'} || '') eq 'hub') {
    my ($status, $failed) = hub_call('status', '--local', '--read-only');
    json_response({'state' => $failed ? 'unavailable'
        : $status->{'setup_pending'} ? 'running' : 'finished'});
} else {
    error('Choose a TurnKey settings page.');
}
