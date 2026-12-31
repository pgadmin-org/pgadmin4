##########################################################################
#
# pgAdmin 4 - PostgreSQL Tools
#
# Copyright (C) 2013 - 2026, The pgAdmin Development Team
# This software is released under the PostgreSQL Licence
#
##########################################################################

"""Implements Search Object feature"""

from flask import request
from flask_babel import gettext
from flask_security import permissions_required
from pgadmin.user_login_check import pga_login_required

from pgadmin.utils import PgAdminModule
from pgadmin.utils.ajax import make_json_response, bad_request,\
    internal_server_error
from pgadmin.utils.preferences import Preferences
from pgadmin.tools.search_objects.utils import SearchObjectsHelper, \
    ALL_NODE_TYPES, get_node_blueprint, get_node_type_label
from pgadmin.utils.constants import PREF_LABEL_OPTIONS
from pgadmin.tools.user_management.PgAdminPermissions import AllPermissionTypes

MODULE_NAME = 'search_objects'


class SearchObjectsModule(PgAdminModule):
    LABEL = gettext('Search objects')

    def get_exposed_url_endpoints(self):
        """
        Returns:
            list: URL endpoints for search_object module
        """
        return ['search_objects.search', 'search_objects.types']

    def show_system_objects(self):
        """
        return system preference objects
        """
        return self.pref_show_system_objects.get()

    def register_preferences(self):
        """
        Get show_system_objects preference
        """
        browser_preference = Preferences.module('browser')
        self.pref_show_system_objects =\
            browser_preference.preference('show_system_objects')

        # Offer every type the dialog can search for. The dialog itself
        # falls back to all types when the connected server does not
        # support the chosen one (EDB Advanced Server only types, say).
        type_options = []
        for node_type in ALL_NODE_TYPES:
            blueprint = get_node_blueprint(node_type)
            if blueprint is not None:
                type_options.append({
                    'label': get_node_type_label(node_type, blueprint),
                    'value': node_type
                })
        type_options.sort(key=lambda opt: opt['label'].lower())

        self.preference.register(
            'options', 'default_object_type',
            gettext('Default object type'), 'options', 'all',
            category_label=PREF_LABEL_OPTIONS,
            options=[{'label': gettext('All types'), 'value': 'all'}] +
            type_options,
            control_props={'allowClear': False},
            help_str=gettext(
                'The object type selected in the object type drop-down when '
                'the Search Objects dialog is opened unless a remembered '
                'type takes precedence. If the database server '
                'does not support the chosen type, All types is selected '
                'instead.'
            )
        )


# Create blueprint for BackupModule class
blueprint = SearchObjectsModule(
    MODULE_NAME, __name__, static_url_path=''
)


@blueprint.route("/", endpoint='index')
@pga_login_required
def index():
    return bad_request(errormsg=gettext("This URL cannot be called directly."))


@blueprint.route("types/<int:sid>/<int:did>", endpoint='types')
@permissions_required(AllPermissionTypes.tools_search_objects)
@pga_login_required
def types(sid, did):
    so_obj = SearchObjectsHelper(sid, did, blueprint.show_system_objects())
    return make_json_response(data=so_obj.get_supported_types())


@blueprint.route("search/<int:sid>/<int:did>", endpoint='search')
@permissions_required(AllPermissionTypes.tools_search_objects)
@pga_login_required
def search(sid, did):
    """
    URL args:
        text <required>: search text
        type <optional>: type of object to be searched.
    """
    text = request.args.get('text', None)
    obj_type = request.args.get('type', None)

    so_obj = SearchObjectsHelper(sid, did, blueprint.show_system_objects())

    status, res = so_obj.search(text, obj_type)

    if not status:
        return internal_server_error(errormsg=res)

    return make_json_response(data=res)
