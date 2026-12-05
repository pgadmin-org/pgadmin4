.. _mfa:

*************************************************
`Enabling two-factor authentication (2FA)`:index:
*************************************************

About two-factor authentication
===============================
Two-factor authentication (2FA) is an extra layer of security used when logging
into websites or apps. With 2FA, you have to log in with your username and
password and provide another form of authentication that only you know or have
access to.


Setup two-factor authentication
===============================
To set up 2FA for pgAdmin 4, you must configure the Two-factor Authentication
settings in *config_local.py* or *config_system.py* (see the
:ref:`config.py <config_py>` documentation) on the system where pgAdmin is
installed in Server mode. You can copy these settings from *config.py* file and
modify the values for the following parameters.

.. csv-table::
   :header: "**Parameter**", "**Description**"
   :class: longtable
   :widths: 35, 55

   "MFA_ENABLED","The default value for this parameter is True.
   To disable 2FA, set the value to *False*"
   "MFA_SUPPORTED_METHODS", "Set the authentication methods to be supported e.g. email, authenticator"
   "MFA_EMAIL_SUBJECT", "<APP_NAME> - Verification Code e.g. pgAdmin 4 -
   Verification Code"
   "MFA_EMAIL_CODE_MAX_ATTEMPTS", "The number of wrong entries allowed for one
   emailed verification code, after which the code is discarded and a new one
   must be sent. The default value is 5. Values below 1 are treated as 1."
   "MFA_MAX_ATTEMPTS", "The number of wrong verification codes, with any
   method, that a user may enter in a row before being logged out and made to
   wait. A correct code starts the count again, and so does a pause of
   MFA_LOCKOUT_PERIOD seconds without an attempt. The default value is 5.
   Values below 1 are treated as 1."
   "MFA_LOCKOUT_PERIOD", "The number of seconds a user must wait, after
   MFA_MAX_ATTEMPTS wrong codes, before entering a code again. Until then every
   code is refused, even the right one, and logging in again does not help.
   The default value is 300. Values below 1 are treated as 1, so a value of 0
   is a wait of one second, which is hardly a limit at all."
   "MFA_FORCE_REGISTRATION", "Force the user to configure the authentication
   method on login (if no authentication is already configured)."

*NOTE: You must set the 'Mail server settings' in config_local.py or
config_system.py in order to use 'email' as two-factor authentication method
(see the* :ref:`config.py <config_py>` *documentation). If email is turned off
by setting MAIL_SERVER to an empty string or None while 'email' is still in
MFA_SUPPORTED_METHODS, 'email' is not offered, and a user who has registered
only for 'email' keeps MFA enforced: they cannot log in, or change their
methods, on their own, and an administrator must either re-enable mail or remove 'email' from
MFA_SUPPORTED_METHODS. Once 'email' is removed from the list, such a user is
treated as having no second factor and is asked to set one up only if
MFA_FORCE_REGISTRATION is True.*

*NOTE: The count of wrong verification codes is kept in the memory of the
pgAdmin process, for each user. It is lost when pgAdmin restarts, and if
pgAdmin runs as more than one process, each process keeps its own count. Anyone
who knows a user's password can also use up that user's attempts by entering
wrong codes, which stops the user logging in with two-factor authentication
until MFA_LOCKOUT_PERIOD has passed.*


Configure two-factor authentication
===================================
To configure 2FA for a user, you must click on 'Two-factor Authentication'
in the `User` menu in right-top corner. It will list down all the supported
multi factor authentication methods. Click on 'Setup' of one of those methods
and follow the steps for each authentication method. You will see the `Delete`
button for the authentication method, which is already been configured.
Clicking on `Delete` button will deregister the authentication method for the
current user.

.. image:: images/mfa_registration.png
    :alt: Configure two-factor authentication
    :align: center

You can also force users to configure the two-factor
authentication methods on login by setting *MFA_FORCE_REGISTRATION* parameter
to *True*.
