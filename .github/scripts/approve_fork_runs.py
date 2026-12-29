#!/usr/bin/env python3
"""Approve the waiting workflow runs of fork pull requests that change
nothing which needs a person to look at it first.

GitHub's own setting for this only considers who the contributor is, so the
repository keeps that on its strictest value and this decides by path instead.

The path that matters most is .github/: a pull request can change its own
workflows, and a changed one could ask for one of the project's self-hosted
runners. The dependency and build files are held so that somebody sees them,
not because the rest of a pull request can't run code: any test file can.

Anything unexpected leaves the run waiting. The pull request's code is never
checked out. File names come from the contributor, so they are only printed
JSON-encoded: a line break in one could otherwise write a workflow command.
"""

import json
import os
import re
import subprocess
import sys

# Matched without regard to case, against the whole path.
HELD_PATHS = re.compile(
    r'''
    \.github(/.*)?
    | (pkg|tools)(/.*)?
    | (.*/)?\.yarn(/.*)?
    | (.*/)?(
        requirements[^/]*\.txt
        | package\.json
        | yarn\.lock
        | \.yarnrc[^/]*
        | \.npmrc
        | Makefile[^/]*
        | Make\.bat
        | Dockerfile[^/]*
        | (webpack|babel|jest)\.(config|shim)\.[^/]*
    )
    | docs/(.*/)?conf\.py
    ''', re.VERBOSE | re.IGNORECASE | re.DOTALL)

# The compare API lists no more files than this, and doesn't say when it has
# left some out.
MAX_FILES = 300


def gh_api(*args):
    result = subprocess.run(['gh', 'api', *args], check=True, text=True,
                            stdout=subprocess.PIPE)
    return json.loads(result.stdout) if result.stdout.strip() else None


def hold_reason(comparison):
    """Return why this comparison needs a person, or None if it doesn't."""
    files = comparison.get('files')
    if not files:
        return 'no changed files were listed'
    if len(files) >= MAX_FILES:
        return 'too many changed files to be sure of seeing them all'

    held = set()
    for file in files:
        # A rename out of a held path is a change to that path too.
        for path in (file['filename'], file.get('previous_filename')):
            if path is not None and HELD_PATHS.fullmatch(path):
                held.add(path)
    return 'changes ' + json.dumps(sorted(held)) if held else None


def waiting_runs(repo, branch, pulls, runs):
    """Yield each pull request that has runs waiting, with their ids.

    Only runs of a pull request's current head are included: those of older
    commits are of no use to anybody.
    """
    for pull in pulls:
        head_repo = pull['head']['repo']
        if (head_repo is None or head_repo['full_name'] == repo or
                pull['base']['ref'] != branch):
            continue
        ids = [run['id'] for run in runs
               if run['event'] == 'pull_request' and
               run['conclusion'] == 'action_required' and
               run['head_sha'] == pull['head']['sha'] and
               (run['head_repository'] or {}).get('full_name') ==
               head_repo['full_name']]
        if ids:
            yield pull, ids


def main():
    repo = os.environ['GITHUB_REPOSITORY']
    branch = os.environ['BASE_BRANCH']
    if not branch:
        sys.exit('BASE_BRANCH is empty.')
    # Only an explicit 'false' approves anything.
    dry_run = os.environ.get('DRY_RUN') != 'false'

    pulls = [pull for page in gh_api(
        '--paginate', '--slurp', f'repos/{repo}/pulls?state=open&per_page=100')
        for pull in page]
    runs = [run for page in gh_api(
        '--paginate', '--slurp',
        f'repos/{repo}/actions/runs?status=action_required&per_page=100')
        for run in page['workflow_runs']]

    waiting = list(waiting_runs(repo, branch, pulls, runs))
    print(f'{len(pulls)} open pull requests, {len(waiting)} with runs waiting')

    failed = False
    for pull, ids in waiting:
        number, sha = pull['number'], pull['head']['sha']
        try:
            # Compare the commit the runs are for, not the pull request, which
            # may have been pushed to since. A run never changes its commit.
            reason = hold_reason(
                gh_api(f'repos/{repo}/compare/{branch}...{sha}'))
            if reason:
                print(f'#{number} {sha[:9]}: '
                      f'left {len(ids)} waiting, {reason}')
                continue
            if not dry_run:
                for run_id in ids:
                    gh_api('--method', 'POST',
                           f'repos/{repo}/actions/runs/{run_id}/approve')
            print(f'#{number} {sha[:9]}: '
                  f'{"would approve" if dry_run else "approved"} {len(ids)}')
        except (subprocess.CalledProcessError, KeyError, TypeError,
                ValueError) as e:
            failed = True
            print(f'#{number} {sha[:9]}: failed, {json.dumps(repr(e))}')
    return 1 if failed else 0


if __name__ == '__main__':
    sys.exit(main())
