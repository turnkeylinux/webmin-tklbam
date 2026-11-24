use strict;
use warnings;
BEGIN { $ENV{'WEBMIN_CONFIG'} = '/etc/webmin'; }
use WebminCore;

init_config();
my @grants;
if (!foreign_exists('security-updates')) {
    # Package management is an existing privilege. Preserve its user and group
    # grants instead of giving a new system-management capability to Hub users.
    my %users;
    read_acl(undef, \%users);
    foreign_require('acl', 'acl-lib.pl');
    my @principals = (
        (grep { indexof('software', @{$users{$_}}) >= 0 } keys %users),
        (map { $_->{'name'} }
         grep { indexof('software', @{$_->{'modules'}}) >= 0 } acl::list_groups()),
    );
    @grants = map { ('--acl', $_) } @principals;
    @grants = ('--acl', '') unless @grants;
}
exec '/usr/share/webmin/install-module.pl', @grants,
    '/usr/share/webmin/module-archives/security-updates.wbm.gz'
    or die "Could not install Security Updates: $!";
