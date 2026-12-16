.. _restore_dialog:

***********************
`Restore Dialog`:index:
***********************

The *Restore* dialog provides an easy way to use a Custom, tar, or Directory
format backup taken with the pgAdmin *Backup* dialog to recreate a database or
database object.  The *Backup* dialog invokes options of the pg_dump client
utility; the *Restore* dialog invokes options of the pg_restore client utility.

You can use the *Query Tool* to play back the script created during a plain-text
backup made with the *Backup* dialog.  For more information about backing up or
restoring, please refer to the documentation for
`pg_dump <https://www.postgresql.org/docs/current/app-pgdump.html>`_ or
`pg_restore <https://www.postgresql.org/docs/current/app-pgrestore.html>`_.

.. image:: images/restore_general.png
    :alt: Restore dialog general tab
    :align: center

Use the fields on the *General* tab to specify general information about the
restore process:

* Use the drop-down listbox in the *Format* field to select the format of your
  backup file.

   * Select *Custom or tar* to restore from a custom archive file to create a
     copy of the backed-up object.
   * Select *Plain* to restore a plain SQL backup. When selecting this option
     all the other options will not be applicable.
     **Note:** The plain SQL restore process is executed in the backend using
     the psql command with the \restrict option. The purpose of \restrict is to
     enhance security by preventing dangerous commands embedded in a plain text
     dump file from being executed on a PostgreSQL server.
   * Select *Directory* to restore from a compressed directory-format archive.

* Enter the complete path to the backup file in the *Filename* field.
  Optionally, select the *Browse* icon (ellipsis) to the right to navigate
  into a directory and select the file that contains the archive.
* Use the *Number of Jobs* field to specify if pg_restore should use multiple
  (concurrent) jobs to process the restore.  Each job uses a separate connection
  to the server.
* Use the drop-down listbox next to *Rolename* to specify the role that will be
  used to authenticate with the server during the restore process.

Click the *Data Options* tab to continue. Use the fields in the *Data Options*
tab to provide options related to data or pgAdmin objects that correspond to *pg_restore*.

.. image:: images/restore_sections.png
    :alt: Restore dialog options section
    :align: center

* Move switches in the **Sections** field box to specify the content that will be
  restored:

   * Move the switch next to *Pre-data* to the *Yes* position to restore all
     data definition items not included in the data or post-data item lists.

   * Move the switch next to *Data* to the *Yes* position to restore actual
     table data, large-object contents, and sequence values.

   * Move the switch next to *Post-data* to the *Yes* position to restore
     definitions of indexes, triggers, rules, and constraints (other than
     validated check constraints).

.. image:: images/restore_objects.png
    :alt: Restore dialog sections section
    :align: center

* Move switches in the **Type of objects** field box to specify the objects that
  will be restored:

   * Move the switch next to *Only data* to the *Yes* position to limit the
     restoration to data.

   * Move the switch next to *Only schema* to limit the restoration to
     schema-level database objects.

   * Move the switch next to *Only statistics* to the *Yes* position to limit
     the restoration to optimizer statistics. **Note:** This option is visible
     only for database server greater than or equal to 18.

.. image:: images/restore_do_not_save.png
    :alt: Restore dialog do not save section
    :align: center

* Move switches in the **Do not save** box to specify which objects will not
  be restored:

   * Move the switch next to *Owner* to the *Yes* position to exclude commands
     that set object ownership.

   * Move the switch next to *Privileges* to the *Yes* position to exclude
     commands that create access privileges.

   * Move the switch next to *Tablespaces* to the *Yes* position to exclude
     tablespaces.

   * Move the switch next to *Comments* to the *Yes* position to exclude
     commands that set the comments. **Note:** This option is visible only for
     database server greater than or equal to 11.

   * Move the switch next to *Publications* to the *Yes* position to exclude
     publications.

   * Move the switch next to *Subscriptions* to the *Yes* position to exclude
     subscriptions.

   * Move the switch next to *Security labels* to the *Yes* position to exclude
     Security labels.

   * Move the switch next to *Table access methods* to the *Yes* position to exclude
     Table access methods. **Note:** This option is visible only for
     database server greater than or equal to 15.

   * Move the switch next to *Row security policies* to the *Yes* position to
     exclude row security policies. **Note:** This option is visible only for
     database server greater than or equal to 18.

   * Move the switch next to *Data* to the *Yes* position to exclude data from
     the restore. **Note:** This option is visible only for database server
     greater than or equal to 18.

   * Move the switch next to *Schema* to the *Yes* position to exclude schema
     (the data definitions) from the restore. **Note:** This option is visible
     only for database server greater than or equal to 18.

   * Move the switch next to *Statistics* to the *Yes* position to exclude
     optimizer statistics from the restore. **Note:** This option is visible
     only for database server greater than or equal to 18.

.. image:: images/restore_queries.png
    :alt: Restore dialog queries section
    :align: center

Click the *Query Options* tab to continue. Use these additional fields to specify
the type of statements that should be included in the restore:


   * Move the switch next to *Include CREATE DATABASE statement* to the *Yes* position
     to include a command that creates a new database before performing the restore.

   * Move the switch next to *Clean before restore* to the *Yes* position to
     drop each existing database object (and data) before restoring.

   * Move the switch next to *Include IF EXISTS clause* to the *Yes*
     position to add an IF EXISTS clause to drop databases and other objects.
     This option is not valid unless *Clean before restore* is also set.

   * Move the switch next to *Single transaction* to the *Yes* position to
     execute the restore as a single transaction (that is, wrap the emitted
     commands in *BEGIN/COMMIT*). This ensures that either all the commands
     complete successfully, or no changes are applied. This option implies
     *--exit-on-error*.

.. image:: images/restore_table.png
    :alt: Restore dialog tables section
    :align: center

Click the *Table Options* tab to continue. Use the fields in the *Table Options*
tab related to tables that should be included in the backup.

   * Move the switch next to *Enable row security* to the *Yes* position to
     set row_security to on instead, allowing the user to dump the parts of the
     contents of the table that they have access to. This option is relevant
     only when dumping the contents of a table which has row security.

   * Move the switch next to *No data for failed tables* to the *Yes* position
     to ignore data that fails a trigger.

Click the *Options* tab to continue. Use the fields in the *Options*
tab to provide other restore options.

.. image:: images/restore_miscellaneous.png
    :alt: Restore dialog miscellaneous section
    :align: center

* Move switches in the **Disable** box to specify the type of statements that
  should be excluded from the restore:

   * Move the switch next to *Triggers* (active when creating a data-only
     restore) to the *Yes* position to include commands that will disable
     triggers on the target table while the data is being loaded.

* Move switches in the **Miscellaneous/Behavior** box to specify
  miscellaneous restore options:

   * Move the switch next to *Verbose messages* to the *No* position to instruct
     *pg_restore* to exclude verbose messages.

   * Move the switch next to *Use SET SESSION AUTHORIZATION* to the *Yes* position
     to include a statement that will use a SET SESSION AUTHORIZATION
     command to determine object ownership (instead of an ALTER OWNER command).

   * Move the switch next to *Exit on error* to the *Yes* position to instruct
     *pg_restore* to exit restore if there is an error in sending SQL commands.
     The default is to continue and to display a count of errors at the end of
     the restore.

   * Use the *Exclude schema* field to not dump schemas whose name matches
     pattern.

When you’ve specified the details that will be incorporated into the pg_restore
command, click the *Restore* button to start the process, or click the *Cancel*
button to exit without saving your work. A popup will confirm if the restore is
successful.

pgAdmin will run the restore process in the background. You can view all the background
processes with their running status and logs on the :ref:`Processes <processes>`
tab.

Restoring into a New Database
*****************************

To restore a backup into a database that does not exist yet, right-click the
*Databases* node of a server in the *Object Explorer* tree and select
*Restore...*. The dialog is titled *Restore to New Database (Server: <name>)*
and has the same tabs as above, plus a *Target* group on the *General* tab:

.. image:: images/restore_new_database.png
    :alt: Restore to New Database dialog Target group
    :align: center

* Use the *Database name* field to specify the database to restore into. This
  field is required. When you choose a Custom, tar or Directory format backup,
  pgAdmin fills it with the name of the database the backup was made from;
  you can change it. For a Plain format file, enter the name yourself.
* Move the switch next to *Replace existing database* to the *Yes* position to
  restore over a database that already exists. If the database exists and this
  switch is set to *No*, the restore is refused.
* The role pgAdmin connects with must have the *CREATEDB* privilege or be a
  superuser; otherwise the restore is refused before anything runs.
  pg_restore logs in as the server's *Username* and ignores its *Role*
  setting. If you set *Role name*, that user must be able to SET ROLE to
  it. When pg_restore creates the database (see below), the user needs
  *CREATEDB* too, or, if *Role name* is set, the role does instead. When
  pgAdmin creates the database, the *Username* must inherit the server's
  *Role*, which will own it. Setting *Role name* removes this requirement
  and makes that role the owner instead, except for a Plain format file.

**Database settings**

* When you restore a Custom, tar or Directory format backup under the name of
  the database it was made from, pgAdmin uses pg_restore with the *--create*
  option, so database-level settings (owner, encoding, locale, privileges,
  comment and configuration) are restored. *Owner*, *Privileges* and
  *Comments* under *Do not save* still leave those settings out.
* When you restore under a different name, or from a Plain format file,
  pgAdmin creates the database first and those settings are not restored. The
  dialog shows a note when this applies.
* A Plain format file that creates, drops or connects to a database, such as
  one made with *Include CREATE DATABASE statement* or by *Backup Server*, is
  refused before anything runs when such a command is in the first megabyte of
  the file. pgAdmin does not check the rest, so a later command is passed to
  psql and can run if the login has permission. Inspect a Plain file before
  you restore it. To restore such a file, use psql, or make the backup without
  *Include CREATE DATABASE statement*.

**Options**

* *Only data*, *Only statistics* and *Schema* under *Do not save* are not
  available, and the *Data* and *Post-data* sections need *Pre-data*, because
  the new database starts empty.
* A tar format backup cannot be restored with more than one job, and *Single
  transaction* cannot be combined with more than one job. pgAdmin refuses
  these combinations before anything runs.

**Replacing a database**

When *Replace existing database* is set to *Yes*, pgAdmin asks you to confirm
before anything is dropped. The confirmation names the database, the server
and the backup file; click *Drop and Restore* to continue. Click *Cancel* to
return to the dialog with your input unchanged.

pgAdmin drops the existing database before the restore starts. If the restore
then fails, for example because the server lacks the locale, encoding or
tablespace the backup uses, the original database is gone: you are left with a
partly restored database, or with none if the database itself could not be
created. Take a fresh backup of the database before replacing it.

* The maintenance database and template databases cannot be replaced.
* If other sessions are connected to the database, including open *Query Tool*
  or *View Data* tabs, the restore is refused until they are closed. pgAdmin
  does not disconnect other sessions for you.

pgAdmin refreshes the *Databases* node when the restore job finishes, fails or
is stopped.
