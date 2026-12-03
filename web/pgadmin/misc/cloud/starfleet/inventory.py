##########################################################################
#
# pgAdmin 4 - PostgreSQL Tools
#
# Copyright (C) 2013 - 2026, The pgAdmin Development Team
# This software is released under the PostgreSQL Licence
#
##########################################################################

"""List pgEdge Starfleet databases and branches, and whether pgAdmin's
address can reach each one, and import them as servers."""

import ipaddress

from flask import current_app
from flask_babel import gettext as _
from flask_security import current_user

from pgacloud.utils.starfleet_api import StarfleetError
from pgadmin.model import db, Server
from pgadmin.utils.crypto import encrypt
from pgadmin.utils.master_password import get_crypt_key
from pgadmin.utils.text_sanitize import sanitize_external_text

USER_TYPES = {'admin': 'admin', 'app': 'application',
              'read_only': 'application_read_only'}
CONNECTION_PARAMS = {'sslmode': 'require', 'gssencmode': 'disable',
                     'connect_timeout': 30}
# Raised when an upstream response is not the shape we expect.
MALFORMED = (KeyError, ValueError, TypeError, AttributeError)
DATABASES = '/managed/v1/databases'
CLIENT_IP = '/managed/v1/client-ip'
# The API accepts at most 100 branches per page.
PAGE_SIZE = 100
# Stops a listing that never ends, as one would if the API ignored the
# offset.
MAX_PAGES = 50
# The API refuses an allowlist with more rules than this.
MAX_RULES = 50


def is_reachable(ip_allowlist, ip):
    """True if a rule admits ip. An empty or missing list admits nobody,
    which is what the API reports as "closed"."""
    try:
        address = ipaddress.ip_address(ip)
    except ValueError:
        return False
    for rule in (ip_allowlist or {}).get('rules') or []:
        try:
            network = ipaddress.ip_network(rule['cidr'], strict=False)
        except (ValueError, KeyError, TypeError):
            continue
        # A different IP version is simply not a member.
        if address in network:
            return True
    return False


def _pages(client, path):
    for n in range(MAX_PAGES):
        page = client.get(path, {'limit': PAGE_SIZE,
                                 'offset': n * PAGE_SIZE})
        yield from page
        if len(page) < PAGE_SIZE:
            return
    current_app.logger.warning(
        'Stopped listing pgEdge Starfleet %s after %d pages.', path,
        MAX_PAGES)


def _item(entry, label, db_id, branch_id, ip):
    return {'db_id': db_id, 'branch_id': branch_id, 'label': label,
            'status': entry.get('status'), 'host': entry.get('domain'),
            'port': entry.get('port'),
            'reachable': is_reachable(entry.get('ip_allowlist'), ip),
            # Branch allowlists are fixed at creation.
            'can_allowlist': branch_id is None}


def _label(entry):
    return entry.get('display_name') or entry['name']


def list_inventory(client):
    """Databases, each followed by its branches. Built from named fields
    so connection details never reach the browser."""
    ip = client.get(CLIENT_IP)['ip_address']
    items = []
    for database in _pages(client, DATABASES):
        db_label = _label(database)
        items.append(_item(database, db_label, database['id'], None, ip))
        if not database.get('branch_count'):
            continue
        path = '{}/{}/branches'.format(DATABASES, database['id'])
        for branch in _pages(client, path):
            items.append(_item(
                branch, '{} › {}'.format(db_label, _label(branch)),
                database['id'], branch['id'], ip))
    return {'client_ip': ip, 'items': items}


def upsert_server(gid, name, conn):
    """Add or update the current user's server for conn, without
    committing. Returns (server, created)."""
    server = Server.for_user(
        host=conn['host'], port=conn['port'], username=conn['username'],
        is_adhoc=0).first()
    created = server is None
    if created:
        server = Server(user_id=current_user.id, servergroup_id=gid,
                        host=conn['host'], port=conn['port'],
                        username=conn['username'], shared=False,
                        save_password=0)
        server.name = name[:128]
        db.session.add(server)
    server.maintenance_db = conn['database']
    old = dict(server.connection_params or {})
    params = {**old, **CONNECTION_PARAMS}
    # Keep a stricter SSL mode the user chose.
    if old.get('sslmode') in ('verify-ca', 'verify-full'):
        params['sslmode'] = old['sslmode']
    server.connection_params = params
    db.session.flush()
    return server, created


def _fetch(client, item, user_type, labels):
    """(label, detail) for an item; the detail carries the connection."""
    params = {'user_type': user_type}
    path = '{}/{}'.format(DATABASES, item['db_id'])
    if item['branch_id'] is None:
        detail = client.get(path, params)
        labels[item['db_id']] = _label(detail)
        return labels[item['db_id']], detail
    detail = client.get('{}/branches/{}'.format(path, item['branch_id']),
                        params)
    if item['db_id'] not in labels:
        try:
            labels[item['db_id']] = _label(client.get(path))
        except StarfleetError as e:
            if e.status == 401:
                raise
            return _label(detail), detail
    return '{} › {}'.format(labels[item['db_id']], _label(detail)), detail


def _missing_connection(detail):
    """Why detail has no connection, or None if it has one. The API
    omits it for an item that is not available, and for a role the
    database predates."""
    if detail.get('connection'):
        return None
    status = detail.get('status')
    if status != 'available':
        return _('pgEdge Starfleet does not give connection details while '
                 'the status is {0}. Import it again once it is '
                 'available.').format(sanitize_external_text(status))
    return _('pgEdge Starfleet did not give connection details for the '
             'chosen Connect as role, which this database may not have.')


def _connection(detail):
    conn = detail['connection']
    return {'host': str(conn.get('host') or detail['domain']),
            'port': int(conn['port']), 'database': str(conn['database']),
            'username': str(conn['username']),
            'password': str(conn['password'])}


def _admit(client, item, detail, add_my_ip, ip):
    """Messages about whether ip can connect, adding it to a database's
    allowlist if asked and possible."""
    allowlist = detail.get('ip_allowlist')
    if is_reachable(allowlist, ip):
        return []
    if item['branch_id'] is not None:
        return [_('Branch allowlists cannot be changed, so recreate this '
                  'branch in pgEdge Starfleet with {0} allowed before '
                  'connecting to it.').format(ip)]
    if not add_my_ip:
        return [_("The database's allowlist does not include {0}, so "
                  "pgAdmin cannot connect to it yet.").format(ip)]
    try:
        is_v4 = ipaddress.ip_address(ip).version == 4
    except ValueError:
        is_v4 = False
    if not is_v4:
        return [_('pgEdge Starfleet allowlists accept IPv4 addresses only, '
                  'so {0} was not added.').format(ip)]
    # Rebuilt from named fields: the PATCH replaces every rule.
    rules = [{k: rule[k] for k in ('cidr', 'label') if k in rule}
             for rule in (allowlist or {}).get('rules') or []]
    if len(rules) >= MAX_RULES:
        return [_('The allowlist already has {0} rules, so {1} was not '
                  'added.').format(MAX_RULES, ip)]
    try:
        client.patch('{}/{}'.format(DATABASES, item['db_id']),
                     {'ip_allowlist': {'rules': rules + [
                         {'cidr': ip, 'label': 'pgAdmin'}]}})
    except StarfleetError as e:
        if e.status == 401:
            raise
        return [_("Could not add {0} to the database's allowlist: "
                  "{1}").format(ip, sanitize_external_text(str(e)))]
    return [_("Added {0} to the database's allowlist. It takes effect "
              "once the database is available again.").format(ip)]


def import_items(client, gid, role, items, save_password, add_my_ip,
                 client_ip, results):
    """Add or update a server per item, committing each one and appending
    its result to results. A 401 is raised before that item writes
    anything or joins results; other errors fail only their item."""
    user_type = USER_TYPES[role]
    crypt_key = get_crypt_key()[1] if save_password else None
    labels = {}
    for item in items:
        result = {'db_id': item['db_id'], 'branch_id': item['branch_id'],
                  'label': item['branch_id'] or item['db_id'],
                  'sid': None, 'outcome': 'error', 'messages': []}
        results.append(result)
        try:
            result['label'], detail = _fetch(client, item, user_type,
                                             labels)
            missing = _missing_connection(detail)
            if missing:
                result['messages'].append(missing)
                continue
            conn = _connection(detail)
            messages = _admit(client, item, detail, add_my_ip, client_ip)
        except StarfleetError as e:
            if e.status == 401:
                results.pop()
                raise
            result['messages'].append(sanitize_external_text(str(e)))
            continue
        except MALFORMED as e:
            current_app.logger.warning(
                'Unexpected pgEdge Starfleet response: %s',
                type(e).__name__)
            result['messages'].append(_(
                'Unexpected response from pgEdge Starfleet.'))
            continue

        # The allowlist change stands even if the save below fails.
        result['messages'] = messages
        notes = []
        try:
            server, created = upsert_server(gid, result['label'], conn)
            sid = server.id
            if server.servergroup_id != gid:
                notes.append(_('This server is in another server group '
                               'and was updated there.'))
            if save_password and crypt_key:
                server.password = encrypt(conn['password'], crypt_key)
                server.save_password = 1
            elif save_password:
                notes.append(_('The password was not saved because the '
                               'master password is not set.'))
            db.session.commit()
        except Exception as e:
            db.session.rollback()
            # The message could quote the row, password included.
            current_app.logger.warning(
                'Could not save a pgEdge Starfleet server: %s',
                type(e).__name__)
            result['messages'].append(_('Could not save the server.'))
            continue
        result.update(sid=sid, outcome='added' if created else 'updated',
                      messages=messages + notes)
