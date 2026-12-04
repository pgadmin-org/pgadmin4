************
Version 9.20
************

Release date: 2026-12-10

This release contains a number of bug fixes and new features since the release of pgAdmin 4 v9.19.

Supported Database Servers
**************************
**PostgreSQL**: 15, 16, 17, 18 and 19

**EDB Advanced Server**: 15, 16, 17 and 18

Bundled PostgreSQL Utilities
****************************
**psql**, **pg_dump**, **pg_dumpall**, **pg_restore**: 19.0


New features
************

  | `Issue #3060 <https://github.com/pgadmin-org/pgadmin4/issues/3060>`_ -  Allow restoring a backup into a new database from the Databases node, optionally replacing an existing one.
  | `Issue #5827 <https://github.com/pgadmin-org/pgadmin4/issues/5827>`_ -  Show a different Object Explorer icon for NOT NULL columns.
  | `Issue #5866 <https://github.com/pgadmin-org/pgadmin4/issues/5866>`_ -  Allow the Gunicorn request header limits to be set in the container when TLS is enabled.
  | `Issue #5930 <https://github.com/pgadmin-org/pgadmin4/issues/5930>`_ -  Trim leading and trailing whitespace from column names in the Column, Table and ERD table dialogs.
  | `Issue #6282 <https://github.com/pgadmin-org/pgadmin4/issues/6282>`_ -  Show the size of the WAL directory in the server Statistics tab.
  | `Issue #7005 <https://github.com/pgadmin-org/pgadmin4/issues/7005>`_ -  Add a Copy as Markdown option to the Query Tool results grid.
  | `Issue #7129 <https://github.com/pgadmin-org/pgadmin4/issues/7129>`_ -  Add F3 and Shift+F3 shortcuts to move between find matches in the code editors.
  | `Issue #7208 <https://github.com/pgadmin-org/pgadmin4/issues/7208>`_ -  Add a Collapse option to the Object Explorer that closes a node and everything beneath it.
  | `Issue #7276 <https://github.com/pgadmin-org/pgadmin4/issues/7276>`_ -  Add a Preserve layout option to SQL formatting so that only case is changed.
  | `Issue #7354 <https://github.com/pgadmin-org/pgadmin4/issues/7354>`_ -  Add an Auto refresh option to the sessions table on the dashboard State tab.
  | `Issue #7703 <https://github.com/pgadmin-org/pgadmin4/issues/7703>`_ -  Add a 'Select all' option to the Database Servers step of the Import/Export Servers wizard.
  | `Issue #7998 <https://github.com/pgadmin-org/pgadmin4/issues/7998>`_ -  Allow the query to be copied from the Data Output SQL popup in the Query Tool.
  | `Issue #8115 <https://github.com/pgadmin-org/pgadmin4/issues/8115>`_ -  Set the role of OAuth2 users from an identity provider claim.
  | `Issue #8409 <https://github.com/pgadmin-org/pgadmin4/issues/8409>`_ -  Add a Test Connection button to the server dialog.
  | `Issue #8499 <https://github.com/pgadmin-org/pgadmin4/issues/8499>`_ -  Show an overflow indicator for multi-line text in the results grid.
  | `Issue #8582 <https://github.com/pgadmin-org/pgadmin4/issues/8582>`_ -  Add a 'Copy Connection URL' option to the database context menu.
  | `Issue #8648 <https://github.com/pgadmin-org/pgadmin4/issues/8648>`_ -  Add an option to show bytea values as hex in the Query Tool results grid.
  | `Issue #9006 <https://github.com/pgadmin-org/pgadmin4/issues/9006>`_ -  Add a preference for the default object type in the Search Objects dialog.
  | `Issue #9049 <https://github.com/pgadmin-org/pgadmin4/issues/9049>`_ -  Add support for the publish_generated_columns option to publications.
  | `Issue #9050 <https://github.com/pgadmin-org/pgadmin4/issues/9050>`_ -  Add support for NOT ENFORCED foreign key and check constraints on PostgreSQL 18.
  | `Issue #9051 <https://github.com/pgadmin-org/pgadmin4/issues/9051>`_ -  Add support for PERIOD in foreign key constraints on PostgreSQL 18.
  | `Issue #9052 <https://github.com/pgadmin-org/pgadmin4/issues/9052>`_ -  Add support for WITHOUT OVERLAPS in primary key and unique constraints on PostgreSQL 18.
  | `Issue #9054 <https://github.com/pgadmin-org/pgadmin4/issues/9054>`_ -  Allow NOT NULL constraints to be added as NOT VALID on PostgreSQL 18.
  | `Issue #9055 <https://github.com/pgadmin-org/pgadmin4/issues/9055>`_ -  Allow NOT NULL constraints to be made NO INHERIT on PostgreSQL 18.
  | `Issue #9059 <https://github.com/pgadmin-org/pgadmin4/issues/9059>`_ -  Add support for ANALYZE ONLY in the Maintenance dialog.
  | `Issue #9061 <https://github.com/pgadmin-org/pgadmin4/issues/9061>`_ -  Add the REJECT_LIMIT option to the Import/Export Data dialog on PostgreSQL 18 and above.
  | `Issue #9062 <https://github.com/pgadmin-org/pgadmin4/issues/9062>`_ -  Add support for VACUUM ONLY in the Maintenance dialog.
  | `Issue #9213 <https://github.com/pgadmin-org/pgadmin4/issues/9213>`_ -  Add a preference for the font size of the Query Tool results grid.
  | `Issue #9228 <https://github.com/pgadmin-org/pgadmin4/issues/9228>`_ -  Hide the password recovery link and refuse its pages when email is turned off.
  | `Issue #9261 <https://github.com/pgadmin-org/pgadmin4/issues/9261>`_ -  Add OAuth and Microsoft Entra ID authentication for database servers.
  | `Issue #9573 <https://github.com/pgadmin-org/pgadmin4/issues/9573>`_ -  Add an option to quote single cell copies from the Query Tool results grid.
  | `Issue #9773 <https://github.com/pgadmin-org/pgadmin4/issues/9773>`_ -  Allow the Search Objects results to be copied to the clipboard as CSV.
  | `Issue #9809 <https://github.com/pgadmin-org/pgadmin4/issues/9809>`_ -  Add an option to close tabs to the right.
  | `Issue #9848 <https://github.com/pgadmin-org/pgadmin4/issues/9848>`_ -  Add a Go to Trigger Function menu option to trigger nodes.
  | `Issue #10272 <https://github.com/pgadmin-org/pgadmin4/issues/10272>`_ -  Let a SQL file dropped on the Query Tool replace or merge with the editor contents, or ask which.
  | `Issue #10381 <https://github.com/pgadmin-org/pgadmin4/issues/10381>`_ -  Remember the last used folder for each purpose in the desktop file dialogs.
  | `Issue #10570 <https://github.com/pgadmin-org/pgadmin4/issues/10570>`_ -  Make the OpenAI LLM provider work with OpenAI-compatible servers and reasoning models.
  | `Issue #10658 <https://github.com/pgadmin-org/pgadmin4/issues/10658>`_ -  Add an ingress.className value to the Helm chart.
  | `Issue #10703 <https://github.com/pgadmin-org/pgadmin4/issues/10703>`_ -  Tell server mode password exec commands whether the server was shared, and by whom.
  | `Issue #10746 <https://github.com/pgadmin-org/pgadmin4/issues/10746>`_ -  Sign in to pgEdge Starfleet with a pgEdge account in the deployment wizard.
  | `Issue #10747 <https://github.com/pgadmin-org/pgadmin4/issues/10747>`_ -  Import existing pgEdge Starfleet databases and branches as servers.
  | `Issue #10867 <https://github.com/pgadmin-org/pgadmin4/issues/10867>`_ -  Add PostgreSQL and EDB Advanced Server 19 to the binary path settings.
  | `Issue #10927 <https://github.com/pgadmin-org/pgadmin4/issues/10927>`_ -  Add a Ukrainian translation.

Housekeeping
************

  | `Issue #9058 <https://github.com/pgadmin-org/pgadmin4/issues/9058>`_ -  Add tests for NOT VALID foreign keys on partitioned tables on PostgreSQL 18.
  | `Issue #10157 <https://github.com/pgadmin-org/pgadmin4/issues/10157>`_ -  Move the Dashboard documentation into its own page.
  | `Issue #10760 <https://github.com/pgadmin-org/pgadmin4/issues/10760>`_ -  Log uncaught UI errors and crashed renderer or GPU processes in the desktop runtime.
  | `Issue #10819 <https://github.com/pgadmin-org/pgadmin4/issues/10819>`_ -  Add a regression test for Query Tool autocomplete with text after the cursor.
  | `Issue #10901 <https://github.com/pgadmin-org/pgadmin4/issues/10901>`_ -  Make the reverse engineered SQL test delete steps fail when nothing is deleted.
  | `Issue #10925 <https://github.com/pgadmin-org/pgadmin4/issues/10925>`_ -  Test against PostgreSQL 15 to 19 and EDB Advanced Server 15 to 18.
  | `Issue #10966 <https://github.com/pgadmin-org/pgadmin4/issues/10966>`_ -  Update the third-party JavaScript and Python dependencies, including paramiko 5 with sshtunnel 0.5.1 or later. SSH tunnels can no longer use a DSA identity file.

Bug fixes
*********

  | `Issue #2018 <https://github.com/pgadmin-org/pgadmin4/issues/2018>`_ -  Fix the Statistics dialog clearing columns as soon as one is selected.
  | `Issue #7155 <https://github.com/pgadmin-org/pgadmin4/issues/7155>`_ -  Fix the Query Tool sometimes showing no rows when a connection was used by two threads at once.
  | `Issue #7167 <https://github.com/pgadmin-org/pgadmin4/issues/7167>`_ -  Stop Ctrl/Cmd+Enter adding a newline to a SQL field before a dialog saves it.
  | `Issue #7232 <https://github.com/pgadmin-org/pgadmin4/issues/7232>`_ -  Fix the tab switch shortcut not working in non-default workspaces.
  | `Issue #7970 <https://github.com/pgadmin-org/pgadmin4/issues/7970>`_ -  Fix the desktop package not depending on the libraries Electron needs.
  | `Issue #8006 <https://github.com/pgadmin-org/pgadmin4/issues/8006>`_ -  Fix the RPM package upgrade warning 'remove failed: No such file or directory'.
  | `Issue #8144 <https://github.com/pgadmin-org/pgadmin4/issues/8144>`_ -  Fix the Query Tool staying on its old connection after the password is entered when changing connection.
  | `Issue #8185 <https://github.com/pgadmin-org/pgadmin4/issues/8185>`_ -  Fix Copy being disabled after selecting all rows of a paged result set.
  | `Issue #8991 <https://github.com/pgadmin-org/pgadmin4/issues/8991>`_ -  Fix the Query Tool showing the previous result grid instead of Messages after Commit or Rollback with server cursors.
  | `Issue #9094 <https://github.com/pgadmin-org/pgadmin4/issues/9094>`_ -  Fix json[] and jsonb[] values not being editable in the results grid.
  | `Issue #9232 <https://github.com/pgadmin-org/pgadmin4/issues/9232>`_ -  Enforce the Manage Server permission on workspace ad hoc connections.
  | `Issue #9526 <https://github.com/pgadmin-org/pgadmin4/issues/9526>`_ -  Restore the saved SQL for Query Tool tabs opened from Scripts after a restart.
  | `Issue #9625 <https://github.com/pgadmin-org/pgadmin4/issues/9625>`_ -  Preserve opclass options and all storage parameters in reverse engineered index SQL.
  | `Issue #9720 <https://github.com/pgadmin-org/pgadmin4/issues/9720>`_ -  Fix the View dialog dropping and re-creating a view when only a column's expression changed.
  | `Issue #9783 <https://github.com/pgadmin-org/pgadmin4/issues/9783>`_ -  Accept TOTP codes from one time step either side of the current one.
  | `Issue #9915 <https://github.com/pgadmin-org/pgadmin4/issues/9915>`_ -  Fix saving large query results to a file stalling part-way through on Windows.
  | `Issue #10128 <https://github.com/pgadmin-org/pgadmin4/issues/10128>`_ -  Fix an updated saved password not being persisted.
  | `Issue #10140 <https://github.com/pgadmin-org/pgadmin4/issues/10140>`_ -  Prompt for the password when a saved password cannot be decrypted, rather than failing to connect.
  | `Issue #10461 <https://github.com/pgadmin-org/pgadmin4/issues/10461>`_ -  Debounce and cancel Query Tool autocomplete requests.
  | `Issue #10657 <https://github.com/pgadmin-org/pgadmin4/issues/10657>`_ -  Fix removing a parent table from 'Inherited from' hiding its columns in the Table dialog.
  | `Issue #10672 <https://github.com/pgadmin-org/pgadmin4/issues/10672>`_ -  Fix Import/Export Data failing for a file name containing a backslash.
  | `Issue #10673 <https://github.com/pgadmin-org/pgadmin4/issues/10673>`_ -  Return a bad request for an invalid Google client secret file.
  | `Issue #10688 <https://github.com/pgadmin-org/pgadmin4/issues/10688>`_ -  Refresh AI tool availability after the LLM provider preferences change.
  | `Issue #10689 <https://github.com/pgadmin-org/pgadmin4/issues/10689>`_ -  Keep restored default tabs in their default layout position.
  | `Issue #10690 <https://github.com/pgadmin-org/pgadmin4/issues/10690>`_ -  Fix the AI Assistant's 'Insert at Cursor' not inserting the generated SQL.
  | `Issue #10693 <https://github.com/pgadmin-org/pgadmin4/issues/10693>`_ -  Fix login of a locked account failing when the browser session has open connections.
  | `Issue #10694 <https://github.com/pgadmin-org/pgadmin4/issues/10694>`_ -  Disable the server level pgTimeTable Chain create menu when pg_timetable is not available.
  | `Issue #10695 <https://github.com/pgadmin-org/pgadmin4/issues/10695>`_ -  Show the pgTimeTable Chains node only to roles with INSERT, SELECT and UPDATE on timetable.chain.
  | `Issue #10700 <https://github.com/pgadmin-org/pgadmin4/issues/10700>`_ -  Fix a crash in the foreign key header when adding a column to a table.
  | `Issue #10733 <https://github.com/pgadmin-org/pgadmin4/issues/10733>`_ -  Fix every request failing when an already logged in user submits the OAuth2 button.
  | `Issue #10736 <https://github.com/pgadmin-org/pgadmin4/issues/10736>`_ -  Fix the dark theme showing a white main panel after closing all tabs.
  | `Issue #10742 <https://github.com/pgadmin-org/pgadmin4/issues/10742>`_ -  Keep open Query Tool connections when the Object Explorer connects their server.
  | `Issue #10762 <https://github.com/pgadmin-org/pgadmin4/issues/10762>`_ -  Fix Schema Diff reporting identical tables as different when comparing differently named schemas.
  | `Issue #10765 <https://github.com/pgadmin-org/pgadmin4/issues/10765>`_ -  Fix AI Insights for EXPLAIN failing silently on large plans.
  | `Issue #10784 <https://github.com/pgadmin-org/pgadmin4/issues/10784>`_ -  Fix Schema Diff ignoring a change to INITIALLY DEFERRED on primary key and unique constraints.
  | `Issue #10786 <https://github.com/pgadmin-org/pgadmin4/issues/10786>`_ -  Fix Schema Diff not detecting foreign keys that reference a different schema.
  | `Issue #10797 <https://github.com/pgadmin-org/pgadmin4/issues/10797>`_ -  Silence the sshtunnel SyntaxWarning on Python 3.14 and later.
  | `Issue #10807 <https://github.com/pgadmin-org/pgadmin4/issues/10807>`_ -  Fix security labels containing '=' being split incorrectly.
  | `Issue #10810 <https://github.com/pgadmin-org/pgadmin4/issues/10810>`_ -  Fix Properties failing for a database or function with a parameter value containing '='.
  | `Issue #10813 <https://github.com/pgadmin-org/pgadmin4/issues/10813>`_ -  Fix Schema Diff omitting DROP CONSTRAINT for primary key and unique constraints when a column is dropped.
  | `Issue #10815 <https://github.com/pgadmin-org/pgadmin4/issues/10815>`_ -  Fix foreign key SQL dropping the column list from ON DELETE SET NULL/SET DEFAULT.
  | `Issue #10816 <https://github.com/pgadmin-org/pgadmin4/issues/10816>`_ -  Fix Schema Diff rebuilding a partitioned table on any difference.
  | `Issue #10817 <https://github.com/pgadmin-org/pgadmin4/issues/10817>`_ -  Fix security labels spanning several lines breaking the Properties dialog.
  | `Issue #10818 <https://github.com/pgadmin-org/pgadmin4/issues/10818>`_ -  Fix Change Password returning HTTP 500 when no password was held for the server connection.
  | `Issue #10820 <https://github.com/pgadmin-org/pgadmin4/issues/10820>`_ -  Fix closing a Query Tool, ERD, Schema Diff or Debugger tab in Chrome leaving its connection open.
  | `Issue #10829 <https://github.com/pgadmin-org/pgadmin4/issues/10829>`_ -  Fix Linux package builds downloading the x64 Electron on aarch64.
  | `Issue #10833 <https://github.com/pgadmin-org/pgadmin4/issues/10833>`_ -  Quote text search dictionary option values, owner and schema in generated SQL.
  | `Issue #10860 <https://github.com/pgadmin-org/pgadmin4/issues/10860>`_ -  Stop concurrent OAuth2 callbacks from using each other's provider.
  | `Issue #10861 <https://github.com/pgadmin-org/pgadmin4/issues/10861>`_ -  Verify the server certificate against the host name in utilities run over an SSH tunnel.
  | `Issue #10866 <https://github.com/pgadmin-org/pgadmin4/issues/10866>`_ -  Make the Data Output SQL popup in the Query Tool keyboard accessible.
  | `Issue #10882 <https://github.com/pgadmin-org/pgadmin4/issues/10882>`_ -  Omit the inline NOT NULL for NOT VALID NOT NULL constraints in generated SQL on PostgreSQL 18.
  | `Issue #10887 <https://github.com/pgadmin-org/pgadmin4/issues/10887>`_ -  Order Schema Diff tables by foreign key dependencies.
  | `Issue #10890 <https://github.com/pgadmin-org/pgadmin4/issues/10890>`_ -  Free Query Tool results when connections are released.
  | `Issue #10891 <https://github.com/pgadmin-org/pgadmin4/issues/10891>`_ -  Drop a primary key column's NOT NULL after the primary key in a table's update SQL.
  | `Issue #10894 <https://github.com/pgadmin-org/pgadmin4/issues/10894>`_ -  Honour a publication with every event switch turned off.
  | `Issue #10895 <https://github.com/pgadmin-org/pgadmin4/issues/10895>`_ -  Run Maintenance on the selected partition rather than its parent table.
  | `Issue #10896 <https://github.com/pgadmin-org/pgadmin4/issues/10896>`_ -  Don't offer email two-factor authentication when email is turned off.
  | `Issue #10904 <https://github.com/pgadmin-org/pgadmin4/issues/10904>`_ -  Keep the find and go to line dialogs inside the Data Output SQL popup in the Query Tool.
  | `Issue #10906 <https://github.com/pgadmin-org/pgadmin4/issues/10906>`_ -  Fix downloading a BYTEA cell when the whole result has been fetched.
  | `Issue #10908 <https://github.com/pgadmin-org/pgadmin4/issues/10908>`_ -  Check that a server's group belongs to the current user when creating or moving the server.
  | `Issue #10910 <https://github.com/pgadmin-org/pgadmin4/issues/10910>`_ -  Hide the copy button whilst the find or go to line dialog covers it in read-only SQL editors.
  | `Issue #10917 <https://github.com/pgadmin-org/pgadmin4/issues/10917>`_ -  Don't change the current session's saved connection state when releasing an idle session's connections.
  | `Issue #10921 <https://github.com/pgadmin-org/pgadmin4/issues/10921>`_ -  Allow for letter spacing when sizing result grid columns by their data.
  | `Issue #10949 <https://github.com/pgadmin-org/pgadmin4/issues/10949>`_ -  Fix a username of ``.`` or ``..`` being given a storage directory outside the per-user directories in server mode, where usernames from LDAP, OAuth2, Kerberos and Webserver authentication are not validated by pgAdmin: with automatic account creation enabled for the authentication source, a user able to choose their username at the identity provider got the storage root, holding every user's files, or its parent, by default the data directory holding the configuration database and session files (CVE-2026-145782). Such usernames are now mapped to ``pga_user_.`` and ``pga_user_..``, and a storage directory that is not directly beneath the storage root is refused. Reported by Nitish Ramaraj of Artemis Security.
  | `Issue #10950 <https://github.com/pgadmin-org/pgadmin4/issues/10950>`_ -  Fix Kerberos authentication accepting an ``Authorization`` header of a scheme other than ``Negotiate``, where any other scheme was treated as a successful authentication: a login request with no password and, for example, a ``Basic`` header logged in to an existing account named in the email field (a Kerberos account, in 9.19 and later) without any Kerberos ticket being presented (CVE-2026-145783). Only a ``Negotiate`` header carrying a single token is now accepted. Reported by Joseph Harrison of The Hunter's Ledger.
  | `Issue #10951 <https://github.com/pgadmin-org/pgadmin4/issues/10951>`_ -  Fix a user denied the Query Tool permission still being able to run SQL, where the View/Edit Data filter validation route and the routes that run SQL on an existing session carried only a login check, and where object browser routes put an id from the request straight into SQL, including the multi-object delete routes: the filter route ran the caller's WHERE clause, including any statement appended to it, and a crafted id could carry a second statement. This is the gap left by CVE-2026-17350's fix, which added the permission check to the route that opens a View/Edit Data session but not to the routes that run SQL on a session (CVE-2026-145784). These routes now require the Query Tool permission, ids are validated or quoted before they reach the SQL, and the natural language chat and the AI analysis of an EXPLAIN plan also require the AI permission. Reported by Joseph Harrison of The Hunter's Ledger.
  | `Issue #10952 <https://github.com/pgadmin-org/pgadmin4/issues/10952>`_ -  Fix the second authentication factor not being required on the PSQL, ERD and Schema Diff Socket.IO handlers and many HTTP routes in server mode, where these checked only that the user was logged in: a session that had passed only the password could use every object browser route, connecting to servers with their saved passwords and reading and changing objects, as well as the administrator's user management routes. This is the gap CVE-2024-4215's fix, which covered only some HTTP routes, did not close (CVE-2026-145785). All of these now require the second factor. Reported by 0xpack.
  | `Issue #10953 <https://github.com/pgadmin-org/pgadmin4/issues/10953>`_ -  Fix one user's storage directory being moved into another user's in server mode, where an old-style storage directory, named after the part of the username before the ``@``, was renamed to the directory of whichever matching user reached it first: a user such as ``jdoe@example.com`` whose own directory did not yet exist took over the files of a user named ``jdoe``, as LDAP, OAuth2 and Webserver authentication can create, including any password and key files (CVE-2026-145786). The rename is now refused whenever the old-style name could belong to another user, the directory was left by a deleted account, or its exact name cannot be confirmed, with a warning in the server log naming the directory so that an administrator can move it by hand.
  | `Issue #10954 <https://github.com/pgadmin-org/pgadmin4/issues/10954>`_ -  Fix the LLM API key file accepting a file in another user's storage directory in server mode, where the old-style directory named after the part of the username before the ``@`` was also allowed: a user ``jdoe@example.com`` could have pgAdmin use the API key that user ``jdoe`` kept there for their own requests, or, where ``ALLOWED_LLM_API_URLS`` is empty, send it to a server of their choosing (CVE-2026-145787). Only the user's own storage directory is now accepted.
  | `Issue #10955 <https://github.com/pgadmin-org/pgadmin4/issues/10955>`_ -  Fix a bypass of the open redirect check on the multi-factor authentication pages in server mode, where the ``next`` URL was resolved with ``urljoin()``: targets such as ``http:///evil.example`` and ``http:/evil.example`` were treated as paths on the current host, whilst browsers go to ``evil.example``, so a crafted ``/mfa/validate`` or ``/mfa/register`` link redirected a logged-in user off-site. This is the case CVE-2026-12049's check did not cover (CVE-2026-145788). ``next`` must now be a relative path starting with a single ``/``, with no scheme or host.
  | `Issue #10956 <https://github.com/pgadmin-org/pgadmin4/issues/10956>`_ -  Fix quadratic time in Query Tool autocomplete, where the search for a function body rescanned the rest of the text for every unterminated dollar-quote tag and descended without limit into nested ``CREATE FUNCTION`` bodies: a user with a Query Tool open could send text that kept the server busy for seconds per request, or failed it with a ``RecursionError`` (CVE-2026-145789). The function body is now found in linear time and nesting is followed at most three levels deep; text longer than the new ``AUTOCOMPLETE_MAX_QUERY_LENGTH`` setting (15000 characters by default) gets no suggestions, and sqlparse 0.6.0 or later is now required on Python 3.10 and later.
  | `Issue #10957 <https://github.com/pgadmin-org/pgadmin4/issues/10957>`_ -  Fix a shared server's password exec command being run through the SSH tunnel of a user who does not own the server in server mode, where that user cannot change the server's host or port but sets their own tunnel: pointing it at an SSH server they control gave them the password the command produced (CVE-2026-145790). For such a user the command now runs only when their tunnel host and port match the owner's; otherwise they are prompted for the password. Every server mode command also receives ``PGADMIN_PASSEXEC_TUNNEL_HOST`` and ``PGADMIN_PASSEXEC_TUNNEL_PORT``, which are empty when no tunnel is used.
  | `Issue #10958 <https://github.com/pgadmin-org/pgadmin4/issues/10958>`_ -  Fix a plain-format restore in server mode letting the restored file run shell commands as the pgAdmin service account, where psql from PostgreSQL 13, or older than 14.24, 15.19, 16.15, 17.11 or 18.6, still expands backquotes in the argument of ``\unrestrict``: a crafted line ran a command despite ``\restrict`` (CVE-2026-145791). In server mode such a psql, any older one, a build whose version cannot be read, and any development, beta or release candidate build, is now refused for a plain-format restore, and the container no longer includes the PostgreSQL 13 utilities, so a saved ``/usr/local/pgsql-13`` binary path should be cleared. Reported by Hongwei Li (@3rdn4Li), Junmin Zhu (@wzunknown), Zhun Wang (@1chig0), Jiacheng Zhong (@superboy-zjc), Han Dai (@DennyDai), Suyue Guo (@SuyueGuo), Songyang Peng (@alexps9) and Ziyue Pan (@ziyue-pan).
  | `Issue #10959 <https://github.com/pgadmin-org/pgadmin4/issues/10959>`_ -  Fix there being no limit on multi-factor authentication code attempts, where ``/mfa/validate`` accepted any number of wrong codes and a new email code could be requested at once: anyone holding a user's password could guess the authenticator or email code (CVE-2026-145792). After ``MFA_MAX_ATTEMPTS`` (default 5) consecutive failures the user is now logged out and every code is refused for ``MFA_LOCKOUT_PERIOD`` seconds (default 300). The count is kept in memory by each pgAdmin process, so it is lost on restart and each worker counts separately, and anyone holding a user's password can lock that user out for the period. Reported by 0xpack.
  | `Issue #10960 <https://github.com/pgadmin-org/pgadmin4/issues/10960>`_ -  Fix the multi-factor authentication methods being changeable by a session that had passed only the password, where ``/mfa/register`` required the second factor only for GET requests: a POST could remove the user's registered methods, which let the session through every page requiring the second factor, or register a method of its own (CVE-2026-145793). The registration page now requires the second factor for every request once the user has a registered method, and a code it emails can no longer pass validation. A user registered only for email, with mail turned off while ``email`` is still in ``MFA_SUPPORTED_METHODS``, can no longer log in or change their methods until an administrator turns mail on or removes ``email`` from that list. Reported by Joseph Harrison of The Hunter's Ledger.
  | `Issue #10961 <https://github.com/pgadmin-org/pgadmin4/issues/10961>`_ -  Fix a shared server disclosing its owner's secrets to its other users in server mode, where the owner's ``sslpassword``, ``oauth_client_secret`` and ``password`` connection parameters were copied into each user's record of the server: they were shown in its properties and connection string, and an ad hoc connection also copied the owner's SSH tunnel identity and password exec command (CVE-2026-145794). Other users now see only their own settings and the copies already made are removed, so users who relied on the owner's OAuth client secret, SSL key password or ``password`` parameter must enter their own. Reported by Hongwei Li (@3rdn4Li), Junmin Zhu (@wzunknown), Zhun Wang (@1chig0), Jiacheng Zhong (@superboy-zjc), Han Dai (@DennyDai), Suyue Guo (@SuyueGuo), Songyang Peng (@alexps9), Ziyue Pan (@ziyue-pan) and Joseph Harrison of The Hunter's Ledger.
  | `Issue #10962 <https://github.com/pgadmin-org/pgadmin4/issues/10962>`_ -  Fix OS command injection in the Import/Export Data tool, where psql tokenised the ``\copy`` command by the length of each character in the client encoding, which the server can change: under an encoding such as SJIS or GBK, the trailing byte of a UTF-8 character swallowed the closing quote, so a crafted query export reached a live ``TO PROGRAM`` that ran a command on the pgAdmin host (CVE-2026-145795). On POSIX psql is now given a plain ``COPY`` through ``--command``, which it does not parse; Windows still uses ``\copy``, so there the query, the schema, table and column names, and the file name (in desktop mode, its end) must now be ASCII. Reported by Yash Sancheti.
  | `Issue #10964 <https://github.com/pgadmin-org/pgadmin4/issues/10964>`_ -  Stop keeping copied text, including passwords, in the browser's localStorage, where the last value copied in pgAdmin was stored and never removed, not even at logout: on a shared browser profile the next person could read it, for example a database password generated by the pgEdge Starfleet dialog. The copied value is now held only in memory and cleared at logout, and the keys left by earlier versions are removed.
  | `Issue #10965 <https://github.com/pgadmin-org/pgadmin4/issues/10965>`_ -  Use a random key, created at each login, to encrypt the database passwords pgAdmin keeps for the session of OAuth2 and Kerberos users in server mode when ``MASTER_PASSWORD_REQUIRED`` is off, rather than the start of the OAuth2 access token or of the Kerberos token, which was much the same for every user. The key for Webserver users is now a longer random value, an empty login password is no longer used as a key, and anything encrypted under an old key is no longer decrypted, so pgAdmin prompts for the password again.
  | `Issue #10970 <https://github.com/pgadmin-org/pgadmin4/issues/10970>`_ -  Fix Restore, Maintenance, Import/Export Data and the materialized view refresh connecting as the owner's role instead of the user's own on a shared server in server mode, where a user whose role differed from the owner's sent their own password with the owner's role name and failed with a password authentication error. These tools now connect with the user's own role, as Backup already did.
