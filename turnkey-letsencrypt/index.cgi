#!/usr/bin/perl
use strict;
use warnings;
BEGIN { push @INC, '..', '../turnkey'; }
use WebminCore;

init_config();
error('Access to Hub Services is required.') unless foreign_available('turnkey');
our $certificate_entry = '/turnkey-letsencrypt/';
require '../turnkey/certificate.cgi';
