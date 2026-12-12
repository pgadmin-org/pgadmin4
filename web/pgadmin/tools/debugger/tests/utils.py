import os
import sys
import json
import threading
import time
import uuid


CURRENT_PATH = os.path.dirname(os.path.realpath(__file__))
with open(CURRENT_PATH + "/debugger_test_data.json") as data_file:
    test_cases = json.load(data_file)


def delete_function(self, utils):
    response = self.tester.delete(
        '/browser/function/obj/' + str(utils.SERVER_GROUP) + '/' +
        str(self.server_id) + '/' +
        str(self.db_id) + '/' +
        str(self.schema_id) + '/' + str(self.func_id),
        content_type='html/json'
    )

    self.assertEqual(response.status_code, 200)


def create_function(self, utils):
    self.test_data['pronamespace'] = self.schema_id
    self.test_data['name'] = self.test_data['name'] + str(uuid.uuid4())[1:8]

    function_url = 'browser/function/obj/{0}/{1}/{2}/{3}/'.format(
        str(utils.SERVER_GROUP), str(self.server_id), str(self.db_id),
        str(self.schema_id))

    response = self.tester.post(
        function_url,
        data=json.dumps(self.test_data),
        content_type='html/json'
    )
    return response


# How long to wait for the debugger to reach a state a test depends on.
DEBUGGER_TIMEOUT = 30


def wait_for(condition, timeout=DEBUGGER_TIMEOUT, interval=0.1):
    """
    Call condition() until it returns a truthy value, which is returned, or
    the timeout expires, in which case None is returned.
    """
    deadline = time.monotonic() + timeout
    while True:
        result = condition()
        if result or time.monotonic() >= deadline:
            return result or None
        time.sleep(interval)


def close_debugger(self):
    response = self.tester.delete(
        'debugger/close/' + str(self.trans_id),
        content_type='application/json')

    self.assertEqual(response.status_code, 200)

    # Closing the debugger cancels the query start_listener is blocked on,
    # so its request should now finish.
    listener = getattr(self, 'listener_thread', None)
    if listener is not None:
        listener.join(DEBUGGER_TIMEOUT)
        self.listener_thread = None
        self.assertFalse(listener.is_alive(),
                         'start_listener did not return after the '
                         'debugger was closed.')


def abort_debugger(self):
    response = self.tester.get(
        'debugger/execute_query/' + str(self.trans_id) + '/abort_target',
        content_type='application/json')

    self.assertEqual(response.status_code, 200)


def add_extension(self, utils, del_function=True, db_utils=None):
    extension_url = '/browser/extension/obj/{0}/{1}/{2}/'.format(
        str(utils.SERVER_GROUP), str(self.server_id), str(self.db_id))
    extension_data = {
        "name": "pldbgapi",
        "relocatable": True,
        "schema": self.schema_name,
        "version": "1.1"
    }
    try:
        connection = utils.get_db_connection(self.db_name,
                                             self.server['username'],
                                             self.server['db_password'],
                                             self.server['host'],
                                             self.server['port'],
                                             self.server['sslmode'])
        pg_cursor = connection.cursor()
        # Drop existing extension.
        pg_cursor.execute('''DROP EXTENSION IF EXISTS "%s" ''' % 'pldbgapi')

        # Create pldbgapi extension if not exist.
        pg_cursor.execute('''CREATE EXTENSION IF NOT EXISTS
        "%s" WITH SCHEMA "%s" VERSION
        "%s" ''' % ('pldbgapi', self.schema_name, '1.1')
        )

        connection.commit()
        connection.close()
    except Exception as e:
        print(
            "============================================================="
            "=========\n",
            file=sys.stderr
        )
        if del_function:
            delete_function(self, utils)
        connection.close()
        db_utils.disconnect_database(self, self.server_id, self.db_id)
        self.skipTest('The debugger plugin is not installed.')


def init_debugger_function(self):
    function_url = '/debugger/init/function/'
    response = self.tester.get(
        function_url + str(self.server_id) + '/' + str(self.db_id) +
        '/' + str(self.schema_id) + '/' + str(self.func_id),
        content_type='application/json')

    self.assertEqual(response.status_code, 200)
    return response


def initialize_target(self, utils, close_debugger_instance=True):
    target_url = '/debugger/initialize_target/{0}/'.format(self.type)
    response = self.tester.post(
        target_url + str(self.trans_id) + '/' + str(self.server_id) +
        '/' + str(self.db_id) + '/' + str(self.schema_id) +
        '/' + str(self.func_id),
        content_type='application/json')

    if response.status_code == 200:
        return response
    else:
        if close_debugger_instance:
            close_debugger(self)

        delete_function(self, utils)
        self.skipTest('The debugger plugin is not enabled. Please add the '
                      'plugin to the shared_preload_libraries setting in the '
                      'postgresql.conf file and restart the database server '
                      'for indirect debugging.')


def _abort_waiting_target(self, utils):
    """
    A target that has reported its port waits until a debugger attaches,
    and cancelling the listener does not stop it, so if start_execution
    failed, attach to it directly and abort it; otherwise it keeps running
    and the test database cannot be dropped.
    """
    connection = None
    try:
        connection = utils.get_db_connection(self.db_name,
                                             self.server['username'],
                                             self.server['db_password'],
                                             self.server['host'],
                                             self.server['port'],
                                             self.server['sslmode'])
        connection.autocommit = True
        pg_cursor = connection.cursor()
        pg_cursor.execute(
            'SELECT {0}.pldbg_abort_target({0}.pldbg_attach_to_port(%s))'
            .format(self.schema_name), (int(self.port_no),))
    except Exception as e:
        print('Failed to abort the debugger target: {0}'.format(e),
              file=sys.stderr)
    finally:
        if connection is not None:
            connection.close()


def _cleanup_and_fail(self, utils, db_utils, msg):
    close_debugger(self)
    delete_function(self, utils)
    db_utils.disconnect_database(self, self.server_id, self.db_id)
    self.fail(msg)


# Returned by a wait_for() condition when the start_listener request has
# finished, which means it failed.
LISTENER_FAILED = object()


def _listener_failed(self):
    """
    Return True if the start_listener request has already finished, which
    means it failed: on success it only returns once debugging ends.
    """
    return not self.listener_thread.is_alive()


def _listener_error(self):
    response = self.listener_response
    if response is None:
        return 'start_listener did not return a response.'
    return 'start_listener failed ({0}): {1}'.format(
        response.status_code, response.data.decode('utf-8', 'replace'))


def start_listener(self, utils, db_utils):
    """
    Start the debugger listener.

    For direct debugging the start_listener request executes the target
    function, and for indirect debugging it waits for another session to
    call it, so in both cases it does not return until debugging ends. The
    browser fires it without waiting for the response, and so must we, so
    run it in a background thread; close_debugger() waits for it to finish.
    """
    self.listener_response = None

    def _post():
        self.listener_response = self.tester.post(
            'debugger/start_listener/' + str(self.trans_id),
            content_type='application/json')

    self.listener_thread = threading.Thread(target=_post, daemon=True)
    self.listener_thread.start()

    if self.type == 'indirect':
        # Wait until the listener is waiting for a target.
        connection = None
        error = None
        try:
            connection = utils.get_db_connection(self.db_name,
                                                 self.server['username'],
                                                 self.server['db_password'],
                                                 self.server['host'],
                                                 self.server['port'],
                                                 self.server['sslmode'])
            connection.autocommit = True
            pg_cursor = connection.cursor()

            def _waiting():
                if _listener_failed(self):
                    return LISTENER_FAILED
                pg_cursor.execute(
                    "SELECT count(*) FROM pg_catalog.pg_stat_activity "
                    "WHERE datname = %s AND state = 'active' "
                    "AND query LIKE '%%pldbg_wait_for_target%%' "
                    "AND pid <> pg_catalog.pg_backend_pid()",
                    (self.db_name,))
                return int(pg_cursor.fetchone()[0]) > 0

            ready = wait_for(_waiting)
        except Exception as e:
            ready = None
            error = 'Failed to check the debugger listener: {0}'.format(e)
        finally:
            if connection is not None:
                connection.close()

        if ready is LISTENER_FAILED:
            _cleanup_and_fail(self, utils, db_utils, _listener_error(self))
        if ready is None:
            _cleanup_and_fail(
                self, utils, db_utils,
                error or 'Timed out waiting for the debugger listener.')


def create_trigger(self, utils):
    response = self.tester.post(
        "{0}{1}/{2}/{3}/{4}/{5}/".format('/browser/trigger/obj/',
                                         utils.SERVER_GROUP,
                                         self.server_id, self.db_id,
                                         self.schema_id, self.table_id),
        data=json.dumps(self.test_data),
        content_type='html/json'
    )

    self.assertEqual(response.status_code, 200)
    return json.loads(response.data)['node']['_id']


def messages(self, utils, db_utils):
    """
    Poll the debugger messages until the target reports the port to attach
    to, as the browser does, and return it.
    """
    def _port():
        if _listener_failed(self):
            return LISTENER_FAILED
        response = self.tester.get(
            'debugger/messages/' + str(self.trans_id) + '/',
            content_type='application/json')
        self.assertEqual(response.status_code, 200)
        # The port is a string such as '0' (a valid port), or '' until the
        # target has reported it.
        return json.loads(response.data)['data']['result']

    port = wait_for(_port)
    if port is LISTENER_FAILED:
        _cleanup_and_fail(self, utils, db_utils, _listener_error(self))
    if port is None:
        _cleanup_and_fail(self, utils, db_utils,
                          'Timed out waiting for the debugger target port.')
    return port


def start_execution(self, utils, db_utils):
    """
    Attach to the target's debugging port, retrying whilst the server
    reports Busy, as the browser does.
    """
    def _attach():
        response = self.tester.get(
            'debugger/start_execution/' + str(self.trans_id) + '/' + str(
                self.port_no), content_type='application/json')
        if response.status_code == 200 and \
                json.loads(response.data)['data']['status'] == 'Busy':
            return None
        return response

    response = wait_for(_attach)
    if response is None or response.status_code != 200:
        _abort_waiting_target(self, utils)
        _cleanup_and_fail(
            self, utils, db_utils,
            'Timed out attaching to the debugger target.'
            if response is None else
            'start_execution failed ({0}): {1}'.format(
                response.status_code,
                response.data.decode('utf-8', 'replace')))


def set_breakpoint(self):
    response = self.tester.get(
        "debugger/set_breakpoint/" + str(self.trans_id) + '/3/1',
        content_type='application/json')

    self.assertEqual(response.status_code, 200)
    return response
