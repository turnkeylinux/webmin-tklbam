#!/usr/bin/perl
use strict;
use warnings;
use JSON::PP ();
our %in;
our $certificate_entry;
require 'turnkey-lib.pl';

my $post = read_input();
my ($status, $unavailable) = cert_call('status');
my ($message, $problem);
my $action = $post ? ($in{'action'} || '') : '';
my $step = !$post && ($in{'step'} || '') eq 'request' ? 'request' : '';
my %draft;
my $may_configure = manage_allowed() && $status->{'configurable'};
my $job = $status->{'job'} || {};
if ($post) {
    error('Choose an action on the certificate page.')
        unless $action =~ /\A(?:start|review|edit|renewal)\z/;
    if ($action eq 'renewal') {
        error('Choose whether to turn automatic renewal on or off.')
            unless ($in{'enabled'} || '') =~ /\A(?:on|off)\z/;
        my ($result, $failed) = cert_call('renewal', {
            enabled => ($in{'enabled'} eq 'on' ? JSON::PP::true : JSON::PP::false),
        });
        if (!$failed) {
            redirect(certificate_route('?renewal=updated'));
            exit;
        }
        ($message, $problem) = ($result->{'error'} || 'Could not change automatic renewal. Check the server and try again.', 1);
    } elsif (!$may_configure || ($job->{'state'} || '') eq 'running') {
        ($message, $problem) = ($status->{'reason'} || 'Certificate setup is already running.', 1);
    } else {
        %draft = ('primary' => $in{'primary'} || '', 'additional' => $in{'additional'} || '',
                  'challenge' => $in{'challenge'} || '', 'provider' => $in{'provider'} || '');
        if ($action eq 'edit') {
            $step = 'request';
        } else {
            my ($domains, $failure) = requested_domains(\%draft);
            my $is_dns = $draft{'challenge'} eq 'dns-01';
            my $provider = $is_dns ? provider_by_id($status, $draft{'provider'}) : undef;
            if ($failure || ($is_dns && !$provider)) {
                $step = 'request';
                ($message, $problem) = ($failure || 'Choose a DNS provider to continue.', 1);
            } elsif ($action eq 'review') {
                $step = 'review';
            } else {
                my %credentials;
                for my $field (@{($provider || {})->{'fields'} || []}) {
                    my $id = $field->{'id'} || '';
                    next unless valid_provider_field($id);
                    $credentials{$id} = $in{"credential_$id"} if defined($in{"credential_$id"}) &&
                                                                length($in{"credential_$id"});
                }
                my ($result, $failed) = cert_call('start', {
                    domains => $domains,
                    challenge => $draft{'challenge'},
                    provider => $is_dns ? $draft{'provider'} : '',
                    credentials => \%credentials,
                    accept_terms => ($in{'terms'} || '') eq '1' ? JSON::PP::true : JSON::PP::false,
                });
                if ($failed) {
                    $step = 'review';
                    ($message, $problem) = ($result->{'error'} || 'Could not start certificate setup. Check the server and try again.', 1);
                } else {
                    redirect(certificate_route());
                    exit;
                }
            }
        }
    }
}

my $draft_retry = !%draft && ($job->{'state'} || '') eq 'failed';
if (!%draft) {
    my @configured = @{$status->{'configured_domains'} || []};
    %draft = ('primary' => shift(@configured) // '', 'additional' => join("\n", @configured),
              'challenge' => $status->{'challenge'} || 'http-01', 'provider' => $status->{'provider'} || '');
}
view_page('HTTPS certificates');
print '<div data-certificate-draft-key="', e(turnkey_path('certificate-draft')), '">';
message('You have permission to view these settings only.', 0) unless manage_allowed();

if ($unavailable) {
    message('Certificate settings are unavailable. Update Confconsole on this server, then reload this page.', 1);
} else {
    message($message, $problem);
    message('Automatic renewal updated.', 0) if !$post && ($in{'renewal'} || '') eq 'updated';
    if ($status->{'staging'}) {
        message("This server is using Let's Encrypt staging. Browsers do not trust staging certificates.", 0);
    }
    display_certificate($status);
    print '<p>Get free HTTPS certificates from Let\'s Encrypt and manage automatic renewal.</p>'
        unless $status->{'managed'};
    my $job_state = $job->{'state'} || '';
    if ($job_state eq 'running') {
        print '<div id="turnkey-certificate-job" role="status" aria-live="polite" data-endpoint="',
            e(turnkey_path('status.cgi?section=certificate')), '" data-return="',
            e(webmin_path(certificate_route())), '">';
        print ui_subheading('Certificate setup in progress');
        print '<p id="turnkey-job-message">', e($job->{'message'}), '</p>';
        print '<p>Webmin may briefly disconnect while it reloads. Keep this tab open or return to the certificate page to check the result.</p>';
        print '</div>';
        button_link(webmin_path(certificate_route()), 'Check again');
    } else {
        if (!$step && ($job_state eq 'failed' || $job_state eq 'succeeded')) {
            print '<span id="turnkey-certificate-installed" hidden></span>' if $job_state eq 'succeeded';
            message($job->{'message'}, $job_state eq 'failed');
        }
        display_renewal($status, $step);
        if (!$may_configure && manage_allowed()) {
            message($status->{'reason'} || 'Certificate settings are read-only for this server.', 0);
        } elsif ($may_configure) {
            if ($step eq 'review') {
                review_request(\%draft, $status);
            } elsif ($step eq 'request' || $draft_retry) {
                request_form(\%draft, $status, $draft_retry ? 'restore' : 'server');
            } else {
                button_link(webmin_path(certificate_route('?step=request')),
                    $status->{'managed'} ? 'Replace certificate' : 'Get a certificate', 1);
            }
        }
    }
    turnkey_javascript();
}
print '</div>';
turnkey_footer();

sub valid_provider_field {
    return $_[0] =~ /\A[a-z][a-z0-9_]{0,30}\z/;
}

sub provider_by_id {
    my ($state, $id) = @_;
    for my $provider (@{$state->{'providers'} || []}) {
        return $provider if ($provider->{'id'} || '') eq $id;
    }
    return;
}

sub requested_domains {
    my ($data) = @_;
    my @names = ($data->{'primary'}, split(/[\s,]+/, $data->{'additional'}));
    for my $name (@names) { $name =~ s/^\s+|\s+$//g; }
    @names = grep { length } @names;
    return (undef, 'Enter the primary hostname for the certificate.') unless length($data->{'primary'}) && @names;
    return (undef, 'Enter no more than five hostnames in total.') if @names > 5;
    return (undef, 'Choose HTTP or DNS validation.') unless $data->{'challenge'} =~ /\A(?:http-01|dns-01)\z/;
    for my $name (@names) {
        return (undef, 'Enter hostnames without URLs, spaces, or ports.')
            if length($name) > 253 || $name !~ /\A(?:\*\.)?(?:[A-Za-z0-9](?:[A-Za-z0-9-]{0,61}[A-Za-z0-9])?\.)+[A-Za-z0-9](?:[A-Za-z0-9-]{0,61}[A-Za-z0-9])?\z/;
        return (undef, 'Choose DNS validation for a wildcard hostname.')
            if $name =~ /^\*/ && $data->{'challenge'} eq 'http-01';
    }
    return (\@names, undef);
}

sub display_certificate {
    my ($state) = @_;
    print ui_subheading('Current HTTPS certificate');
    my @names = @{$state->{'domains'} || []};
    if (@names || $state->{'expires'}) {
        print '<dl><dt>Hostnames</dt><dd>', e(join(', ', @names) || 'Unavailable'), '</dd>';
        my ($expiry, $date) = expiry_status($state->{'expires'});
        print '<dt>', e($expiry || 'Expiry'), '</dt><dd>', e($date || 'Unavailable'), '</dd>';
        print '</dl>';
        my ($primary) = grep { /\A[A-Za-z0-9][A-Za-z0-9.-]*\.[A-Za-z0-9]+\z/ } @names;
        button_link("https://$primary/", 'Open the site over HTTPS', 0, 1)
            if $primary && $state->{'managed'} && !$state->{'staging'} && $step ne 'review';
    } else {
        print '<p>No current certificate found.</p>';
    }
}

sub display_renewal {
    my ($state, $mode) = @_;
    return if $mode eq 'review';
    print ui_subheading('Automatic renewal');
    print '<p>', ($state->{'renewal_enabled'} ? 'On' : 'Off'), '</p>';
    if (!$state->{'renewal_available'} && $state->{'configurable'}) {
        print '<p>Install a certificate to turn on automatic renewal.</p>';
    } elsif (manage_allowed() && $state->{'renewal_available'}) {
        action_form(webmin_path(certificate_route()), 'renewal',
            $state->{'renewal_enabled'} ? 'Turn off automatic renewal' : 'Turn on automatic renewal',
            {'enabled' => $state->{'renewal_enabled'} ? 'off' : 'on'});
    }
}

sub request_form {
    my ($data, $state, $draft_mode) = @_;
    print ui_subheading($state->{'managed'} ? 'Replace the certificate' : 'Get an HTTPS certificate');
    print ui_form_start(webmin_path(certificate_route()), 'post', undef,
        'id="turnkey-certificate-request" data-draft-mode="' . $draft_mode . '"');
    print hidden('action', 'review');
    print ui_table_start();
    print ui_table_row('Primary hostname', ui_textbox('primary', $data->{'primary'}, 35, 0, 253, 'required'));
    print ui_table_row('Additional hostnames (optional)',
        ui_textarea('additional', $data->{'additional'}, 3, 35) . '<p>Enter one hostname per line, up to four.</p>');
    print ui_table_row('Validation method', ui_select('challenge', $data->{'challenge'},
        [['http-01', 'Validate over HTTP'], ['dns-01', 'Validate through DNS']]));
    my @choices = (['', 'Choose a DNS provider']);
    for my $provider (@{$state->{'providers'} || []}) {
        push @choices, [$provider->{'id'}, $provider->{'label'}] if valid_provider_field($provider->{'id'} || '');
    }
    print ui_table_row('DNS provider (for DNS validation)',
        ui_select('provider', $data->{'provider'}, \@choices));
    print ui_table_end();
    print '<p><strong>HTTP:</strong> The hostnames must already point to this server and public port 80 must be reachable.</p>';
    print '<p><strong>DNS:</strong> Use your DNS provider to validate the hostnames. Choose this method for wildcard hostnames.</p>';
    print ui_form_end([[undef, 'Review certificate request']]);
}

sub review_request {
    my ($data, $state) = @_;
    my $dns = $data->{'challenge'} eq 'dns-01';
    my $provider = $dns ? provider_by_id($state, $data->{'provider'}) : undef;
    my ($domains) = requested_domains($data);
    print ui_subheading('Review certificate request');
    print '<dl><dt>Hostnames</dt><dd>', e(join(', ', @$domains)), '</dd><dt>Validation</dt><dd>',
        $dns ? 'DNS using ' . e($provider->{'label'}) : 'HTTP on public port 80', '</dd></dl>';
    print '<p>HTTP validation can briefly stop the app’s web server.</p>' unless $dns;
    print '<p>Webmin may briefly disconnect when the certificate is installed. Return to the certificate page to check the result.</p>';
    if ($dns && $state->{'dns_setup_needed'}) {
        print '<p>The server installs the DNS validation tool on its first DNS request. That can take a few minutes.</p>';
    }
    print ui_form_start(webmin_path(certificate_route()), 'post', undef, 'id="turnkey-certificate-confirm"');
    for my $key ('primary', 'additional', 'challenge', 'provider') {
        print hidden($key, $data->{$key});
    }
    if ($dns && @{$provider->{'fields'} || []}) {
        print '<p>Leave the credential fields blank to reuse the saved settings for this provider.</p>'
            if $provider->{'stored'};
        print ui_table_start();
        for my $field (@{$provider->{'fields'}}) {
            my $id = $field->{'id'} || '';
            next unless valid_provider_field($id);
            print ui_table_row(e($field->{'label'}), $field->{'secret'}
                ? ui_password('credential_' . $id, '', 35, 0, 2048, 'autocomplete="new-password"')
                : ui_textbox('credential_' . $id, '', 35, 0, 2048));
        }
        print ui_table_end();
    }
    print '<p><label><input type="checkbox" name="terms" value="1"> I accept the ',
        '<a href="https://letsencrypt.org/repository/" target="_blank" rel="noopener noreferrer">Let’s Encrypt Terms of Service</a>.</label></p>';
    print '<p><button class="btn btn-primary" name="action" value="start" type="submit">Request certificate</button> ';
    print '<button class="btn btn-default" name="action" value="edit" type="submit">Edit request</button></p>';
    print ui_form_end();
}

sub certificate_route {
    my ($query) = @_;
    my $page = $certificate_entry // '/turnkey/certificate.cgi';
    return $page . ($query // '');
}

1;
