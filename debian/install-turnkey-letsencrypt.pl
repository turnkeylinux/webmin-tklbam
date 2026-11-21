use strict;
use warnings;
BEGIN { $ENV{'WEBMIN_CONFIG'} = '/etc/webmin'; }
use WebminCore;

init_config();

my @grants;
if (!foreign_exists('turnkey-letsencrypt')) {
    # A new menu entry should be visible to the same users and groups as the
    # existing certificate page. Webmin only applies these grants on install.
    my %users;
    read_acl(undef, \%users);
    foreign_require('acl', 'acl-lib.pl');
    my @principals = (
        (grep { indexof('turnkey', @{$users{$_}}) >= 0 } keys %users),
        (map { $_->{'name'} }
         grep { indexof('turnkey', @{$_->{'modules'}}) >= 0 } acl::list_groups()),
    );
    @grants = map { ('--acl', $_) } @principals;
    @grants = ('--acl', '') unless @grants; # Explicitly grant no users.
}

exec '/usr/share/webmin/install-module.pl', @grants,
    '/usr/share/webmin/module-archives/turnkey-letsencrypt.wbm.gz'
    or die "Could not install Let's Encrypt: $!";
