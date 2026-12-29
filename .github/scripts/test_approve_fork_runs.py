import unittest

from approve_fork_runs import MAX_FILES, hold_reason, waiting_runs


def comparison(*paths):
    return {'files': [{'filename': path} for path in paths]}


class HoldReasonTest(unittest.TestCase):
    def test_ordinary_changes_are_not_held(self):
        for path in ('web/pgadmin/__init__.py', 'docs/en_US/login.rst',
                     'web/regression/javascript/a.spec.js', 'web/setup.py',
                     'web/pgadmin/tools/backup/__init__.py',
                     'web/pgadmin/static/js/Makefiles/a.js'):
            with self.subTest(path=path):
                self.assertIsNone(hold_reason(comparison(path)))

    def test_held_paths(self):
        for path in ('.github/workflows/new.yml', '.github', '.GitHub/a',
                     '.github/actions/x/action.yml', '.github/a\nb.yml',
                     'requirements.txt', 'web/regression/requirements.txt',
                     'web/package.json', 'runtime/yarn.lock',
                     'web/.yarnrc.yml', 'web/.yarn/releases/yarn.cjs',
                     '.npmrc', 'Makefile', 'docs/en_US/Makefile.sphinx',
                     'Make.bat', 'Dockerfile', 'pkg/docker/entrypoint.sh',
                     'tools/get_chromedriver.py', 'web/webpack.config.js',
                     'web/webpack.shim.js', 'web/babel.config.json',
                     'web/jest.config.js', 'docs/en_US/conf.py'):
            with self.subTest(path=path):
                self.assertIsNotNone(
                    hold_reason(comparison('web/config.py', path)))

    def test_rename_out_of_a_held_path_is_held(self):
        self.assertIsNotNone(hold_reason({'files': [
            {'filename': 'a.yml',
             'previous_filename': '.github/workflows/a.yml'}]}))

    def test_a_list_that_may_be_incomplete_is_held(self):
        self.assertIsNotNone(hold_reason({}))
        self.assertIsNotNone(hold_reason(comparison()))
        self.assertIsNotNone(hold_reason(comparison(*['a.py'] * MAX_FILES)))

    def test_file_names_cannot_start_a_new_line(self):
        self.assertNotIn(
            '\n', hold_reason(comparison('.github/a\n::error::b')))


class WaitingRunsTest(unittest.TestCase):
    def runs_for(self, pull=None, run=None):
        pulls = [{'number': 1, 'base': {'ref': 'master'},
                  'head': {'sha': 'aaa', 'repo': {'full_name': 'fork/x'}},
                  **(pull or {})}]
        runs = [{'id': 7, 'event': 'pull_request', 'head_sha': 'aaa',
                 'conclusion': 'action_required',
                 'head_repository': {'full_name': 'fork/x'}, **(run or {})}]
        return [ids for _, ids in waiting_runs('org/x', 'master', pulls, runs)]

    def test_current_head_is_included(self):
        self.assertEqual(self.runs_for(), [[7]])

    def test_everything_else_is_left_out(self):
        for case in ({'run': {'head_sha': 'old'}},
                     {'run': {'event': 'push'}},
                     {'run': {'conclusion': 'success'}},
                     {'run': {'head_repository': None}},
                     {'run': {'head_repository': {'full_name': 'other/x'}}},
                     {'pull': {'base': {'ref': 'another'}}},
                     {'pull': {'head': {'sha': 'aaa', 'repo': None}}}):
            with self.subTest(case=case):
                self.assertEqual(self.runs_for(**case), [])


if __name__ == '__main__':
    unittest.main()
