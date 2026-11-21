use strict;
use warnings;
our %in;

sub acl_security_form {
    my ($acl) = @_;
    print ui_table_row("Can manage Hub services and HTTPS certificates?",
        ui_yesno_radio('manage', ($acl->{'manage'} || '') eq '1'));
}

sub acl_security_save {
    my ($acl) = @_;
    $acl->{'manage'} = ($in{'manage'} || '') eq '1' ? 1 : 0;
}
1;
