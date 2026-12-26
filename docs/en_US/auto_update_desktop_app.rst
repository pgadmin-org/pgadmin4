Auto-Update of pgAdmin 4 Desktop Application
********************************************

pgAdmin 4's desktop application includes an automated update system. On macOS it
is built using Electron's ``autoUpdater`` module, and on Windows it downloads and
runs the pgAdmin installer. This feature enables users to receive and install
updates seamlessly, ensuring they always have access to the latest features and security fixes.

Supported Platforms
===================

- **macOS:** Fully supported with automatic updates enabled by default
- **Windows:** Supported where pgAdmin was installed with its Windows installer,
  for all users or only the current one. An update to a new major version must be
  installed manually.
- **Linux:** Not supported

Update Process Overview
=======================

1. **Check for Updates:**
   
   - Automatic check on application startup
   - Manual check available via pgAdmin 4 menu > Check for Updates on macOS, or
     File menu > Check for Updates on Windows
   - Uses Electron's ``autoUpdater`` API to query update server on macOS

2. **Download Process:**
   
   - Updates download automatically when detected
   - Progress shown via notifications
   - Background download prevents interruption of work

3. **Installation Flow:**
   
   - User prompted to Install & Restart or Restart Later when update ready
   - Update applied during application restart
   - On Windows, a downloaded update is not kept if pgAdmin is closed without
     installing it

  The flow chart for the update process is as follows:

  .. image:: images/auto_update_desktop_app.png
    :alt: Auto-update Desktop App
    :align: center

User Interface Components
=========================

1. **Notification Types:**
   
   - Update available
   - Download progress
   - Update ready to install
   - Error notifications

2. **Menu Integration:**
   
   - Check for Updates option in pgAdmin 4 menu on macOS, and File menu on Windows
   - Restart to Update option when  update available

Error Handling
==============

The system includes comprehensive error handling:

1. **Network Errors:**
   
   - Connection timeouts
   - Download failures
   - Server unavailability

2. **Installation Errors:**
   
   - Corrupted downloads

3. **Recovery Mechanisms:**
   
   - Fallback to manual update. On Windows, the notice with the download link is
     shown if the update cannot be downloaded, checked or installed
   - Error reporting to logs

Security Considerations
=======================

The update system implements below security measures:

1. **Secure Communication:**

   - Protected update metadata

2. **Installer Checks (Windows):**

   - The installer must match the SHA-256 hash published alongside it
   - The installer must have a valid signature made with the pgAdmin code signing
     certificate
   - Both are checked again immediately before the installer is run

Platform-Specific Notes
=======================

1. **macOS:**
   
   - Uses native update mechanisms
   - Requires signed packages

2. **Windows:**

   - Runs the pgAdmin installer, showing only its progress, then starts pgAdmin
     again
   - If pgAdmin is installed for all users, Windows asks for permission to make
     changes. pgAdmin stays open until that is given, so it can be declined
     without losing any work
   - An update is not installed whilst a background process, such as a backup, or
     one of the utilities installed with pgAdmin, such as psql, is running, or whilst another user is running the same installation of pgAdmin
   - The installer writes a log file to the user's temporary directory

References
==========

- `Electron autoUpdater API Documentation <https://www.electronjs.org/docs/latest/api/auto-updater>`_