# pgAdmin macOS Builds

pgAdmin is built for Apple Silicon (arm64) Macs only, and the build must run
on one; it stops with an error on an Intel (x86_64) Mac.

## Required Packages

Either build the sources or get them from macports or similar:

1. Yarn & NodeJS

2. PostgreSQL 12 or above from http://www.postgresql.org/, or the pre-built
   dependencies from the
   [pgbuild project](https://github.com/pgadmin-org/pgbuild), which is what the
   release builds use. Five are needed, openssl, krb5, zstd, lz4 and
   postgresql-19, each published as a release of its own:

       https://github.com/pgadmin-org/pgbuild/releases/download/<tag>/<tag>.tar.gz

   where <tag> is the release tag named in *pkg/pgbuild-deps.lock*, on the
   *<pkg>-macos-arm64* line. Use those rather than the rolling *-latest* tags,
   so that what you build locally is what CI builds and what we ship. They
   unpack into subdirectories of a common prefix, /opt/pgbuild in CI, which is
   then given to the build as *PGADMIN_POSTGRES_DIR=/opt/pgbuild/postgresql*.

   These matter beyond convenience: they are built against each other with
   *--with-zstd* and *--with-lz4* and a consistent deployment target, which
   Homebrew's PostgreSQL is not. The build checks in *.github/workflows* fetch
   exactly these through the *install-pgbuild-deps* action, so a local build
   and a CI build work from the same binaries.

3. Python 3.9+ (required for running the build; the version that gets bundled
   is a separate thing, see below). The build environment should run this
   version of python in response to the *python* command.

4. syft, to generate the software bill of materials:

       brew install syft


## Pinned dependencies

*pkg/pgbuild-deps.lock* records, for every dependency the
*install-pgbuild-deps* action can fetch on either platform, the pgbuild
release tag to download and the SHA-256 the archive must hash to. The action
checks each download against it and refuses to unpack anything that does not
match, which matters because a macOS appbundle is Developer ID signed and
notarised and a Windows installer Authenticode signed, so without the lock
write access to pgbuild would be write access to what pgAdmin ships, and two
builds of the same commit would not contain the same binaries.

When pgbuild publishes a new build of something, the action says so as a
warning and carries on with the pinned version, since a dependency that
appeared overnight is not a reason to fail a build. To take the new one, run
the refresh tool, naming the package so that nothing else is disturbed, then
read the diff and commit it:

    tools/refresh_pgbuild_lock.py openssl

That diff, one line per dependency with the version visible in the tag, is
the record of a change to what we sign, and is the reason to bump
dependencies through the tool rather than by editing the lock by hand.

A checksum mismatch fails the build, and the message names the archive, the
expected digest and the one that arrived. Most such tags are per-version and
so never change, the exception being PostgreSQL, whose tag carries only the
major and is therefore rebuilt in place on every minor release. Satisfy
yourself that a rebuild is what happened before re-running, since this is also
what would catch a tampered dependency on its way into a signed build. An
archive with no entry in the lock fails the same way, rather than being
unpacked unverified.

pgbuild publishes a *.sha256* beside each archive. That is a convenience for
people, not a source of trust, since whoever rebuilds an archive rebuilds its
checksum too, so the action verifies against the lock instead.


## Application icon

*pgAdmin4.icon* is an Icon Composer document holding the layered icon that
macOS 26 and later use for the light, dark, clear and tinted appearances.
It is compiled ahead of time into *Assets.car*, which is committed so that the
build does not need Xcode 26; *pgAdmin4.icns* remains the icon for older
releases. After editing *pgAdmin4.icon*, regenerate *Assets.car* from this
directory with:

    mkdir -p /tmp/pgadmin-icon
    xcrun actool pgAdmin4.icon --compile /tmp/pgadmin-icon \
        --platform macosx --minimum-deployment-target 10.13 \
        --app-icon pgAdmin4 --output-partial-info-plist /tmp/pgadmin-icon/partial.plist
    cp /tmp/pgadmin-icon/Assets.car .


## Disk image layout

*dmg.DS_Store* is the Finder metadata that gives the disk image its
appearance, and is copied into the root of the volume as *.DS_Store* when the
image is built. It holds:

- the window settings: an 800 by 400 window at 200, 280, with the toolbar,
  sidebar, path bar and status bar hidden;
- the icon view settings: 128 pixel icons with 16 point labels underneath,
  no automatic arrangement, and a picture background given as an alias to
  */.background/dmg-background.png* on the volume;
- the icon positions: *pgAdmin 4.app* at 200, 220 and *Applications* at 600,
  220.

It is a binary file, made by hand in Finder in late 2020 against a pgAdmin
4.29 disk image from the NW.js runtime work, committed in January 2021 and
carried unchanged since. Nothing generates it during the build. The build
creates the image with *hdiutil create -srcfolder*, which never mounts a
volume, and so cannot have Finder write the layout itself.

What ties it to the rest of the build is the volume name, which is
*APP_NAME* from *web/branding.py*. The background alias records the volume
as */Volumes/pgAdmin 4*, and the icon positions are keyed by the file names
*pgAdmin 4.app* and *Applications*. Under any other name Finder silently
ignores the background and the positions, so *_create_dmg* in
*build-functions.sh* reads the volume name out of the file with *strings* and
fails the build if it differs from *APP_NAME*. The background must likewise
stay at *.background/dmg-background.png*. To see the name the file expects:

    strings -a pkg/mac/dmg.DS_Store | grep /Volumes/

If *APP_NAME* changes, regenerate the file on a Mac, in a logged-in session
since Finder does the work:

1. Create and attach a writable image with the new volume name. Keep it under
   */tmp* or similar, because the file records the path of the image it was
   made on, and anything personal in that path would be committed with it:

       hdiutil create -size 1g -fs HFS+ -volname "<APP_NAME>" /tmp/layout.dmg
       hdiutil attach /tmp/layout.dmg

2. Populate it as the build does: a built *<APP_NAME>.app*, a symlink to
   */Applications*, and *dmg-background.png* in a *.background* directory:

       cp -R "<path to the built bundle>/<APP_NAME>.app" "/Volumes/<APP_NAME>/"
       ln -s /Applications "/Volumes/<APP_NAME>/Applications"
       mkdir "/Volumes/<APP_NAME>/.background"
       cp pkg/mac/dmg-background.png "/Volumes/<APP_NAME>/.background/"

3. Open the volume in Finder and recreate the settings listed above: hide the
   toolbar, sidebar, path bar and status bar from the *View* menu; size and
   place the window; in *View > Show View Options* choose the icon size, text
   size, label position and *Picture* background, selecting
   *.background/dmg-background.png* (press *Cmd-Shift-.* in the file chooser
   to show hidden files); and drag the two icons into place.

4. Close the window, give Finder a few seconds to write *.DS_Store*, then copy
   it back and detach the image:

       cp "/Volumes/<APP_NAME>/.DS_Store" pkg/mac/dmg.DS_Store
       hdiutil detach "/Volumes/<APP_NAME>"

5. Check that *strings -a pkg/mac/dmg.DS_Store* shows */Volumes/<APP_NAME>*
   and nothing personal, then build the DMG and open it to confirm the
   background and icon positions.


## Building

1. The version of Python that gets bundled is read from
   *pkg/python-version.txt*, which the Windows packaging reads as well so that
   one commit cannot ship different interpreters on the two platforms that
   bundle one. To bundle a different version, edit that file.

2. If a path different from the default of /usr/local/pgsql for the PostgreSQL
   installation has been used, set the *PGADMIN_POSTGRES_DIR* environment variable
   appropriately, e.g:

       export PGADMIN_POSTGRES_DIR=/opt/local/pgsql

3. If you want to codesign the appbundle, copy *codesign.conf.in* to
   *codesign.conf* and set the values accordingly.

3. If you want to notarize the appbundle, copy *notarization.conf.in* to
   *notarization.conf* and set the values accordingly. Note that notarization
   will fail if the code isn't signed.
   
4. To build only DMG file, go to pgAdmin4 source root directory and execute:

       make appbundle

   To build both DMG and ZIP files, go to pgAdmin4 source root directory and execute:

       make appbundle BUILD_OPTS="--zip"
       
   This will create the python virtual environment and install all the required
   python modules mentioned in the requirements file using pip, build the
   runtime code and finally create the app bundle and the DMG and/or ZIP in *./dist*
   directory.
