#!/usr/bin/perl
use strict;
use warnings;
BEGIN { push @INC, '..'; }
use WebminCore;

init_config();
redirect('/turnkey/hub.cgi');
