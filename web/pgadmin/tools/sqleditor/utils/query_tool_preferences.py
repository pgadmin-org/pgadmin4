##########################################################################
#
# pgAdmin 4 - PostgreSQL Tools
#
# Copyright (C) 2013 - 2026, The pgAdmin Development Team
# This software is released under the PostgreSQL Licence
#
##########################################################################

"""Register preferences for query tool"""
import config
from flask_babel import gettext
from pgadmin.utils.constants import PREF_LABEL_DISPLAY, \
    PREF_LABEL_KEYBOARD_SHORTCUTS, PREF_LABEL_EXPLAIN, PREF_LABEL_OPTIONS, \
    PREF_LABEL_CSV_TXT, PREF_LABEL_RESULTS_GRID, \
    PREF_LABEL_GRAPH_VISUALISER, PREF_LABEL_GEOMETRY_VIEWER
from pgadmin.utils import SHORTCUT_FIELDS as shortcut_fields
from config import DATA_RESULT_ROWS_PER_PAGE

GEOMETRY_VIEWER_CRS_CHOICES = ('EPSG:3857', 'EPSG:4326', 'EPSG:3395')

# Range of the 'Maximum result sets' preference; 0 means that there is no
# limit.
MIN_RESULT_SETS = 0
MAX_RESULT_SETS = 1000


def get_display_bytea_as_hex():
    """Return the current user's 'Show binary data as hex?' preference."""
    from pgadmin.utils.preferences import Preferences
    return bool(Preferences.module('sqleditor').preference(
        'display_bytea_as_hex').get())


def get_max_result_sets():
    """
    Return the number of result sets to keep when a script returns several,
    0 to keep them all, or None if only the last one is to be shown.
    """
    from pgadmin.utils.preferences import Preferences
    preferences = Preferences.module('sqleditor')
    if not preferences.preference('multi_result_sets').get():
        return None
    return min(max(int(preferences.preference('max_result_sets').get()),
                   MIN_RESULT_SETS), MAX_RESULT_SETS)


def are_multi_result_sets_editable():
    """
    Return whether each result set of a script that returns several can be
    edited.
    """
    from pgadmin.utils.preferences import Preferences
    preferences = Preferences.module('sqleditor')
    return bool(
        preferences.preference('multi_result_sets').get() and
        preferences.preference('multi_result_sets_editable').get())


def resolve_geometry_viewer_provider_defaults():
    """Resolve config.DEFAULT_GEOMETRY_VIEWER_PROVIDER into safe defaults
    for the geometry_viewer preferences.

    config_local.py/config_distro.py/PGADMIN_CONFIG_* replace this single
    config.py variable wholesale rather than merging individual keys, so
    an administrator overriding only some fields, or setting the wrong
    type entirely (e.g. a string instead of a dict), must not crash
    preference registration for the rest, and an out-of-range/unsupported
    value must not silently reach the frontend unvalidated.
    """
    provider = config.DEFAULT_GEOMETRY_VIEWER_PROVIDER
    if not isinstance(provider, dict):
        provider = {}

    def _str_default(key, fallback):
        value = provider.get(key, fallback)
        return value if isinstance(value, str) else fallback

    crs = provider.get('crs', 'EPSG:3857')
    if crs not in GEOMETRY_VIEWER_CRS_CHOICES:
        crs = 'EPSG:3857'

    max_zoom = provider.get('max_zoom', 18)
    if not isinstance(max_zoom, int) or isinstance(max_zoom, bool) or \
            not 0 <= max_zoom <= 25:
        max_zoom = 18

    return {
        'url': _str_default('url', ''),
        'name': _str_default('name', 'Custom'),
        'crs': crs,
        'attribution': _str_default('attribution', ''),
        'max_zoom': max_zoom,
    }


def register_query_tool_preferences(self):
    geometry_viewer_defaults = resolve_geometry_viewer_provider_defaults()

    self.explain_verbose = self.preference.register(
        'Explain', 'explain_verbose',
        gettext("Verbose output?"), 'boolean', False,
        category_label=PREF_LABEL_EXPLAIN
    )

    self.explain_costs = self.preference.register(
        'Explain', 'explain_costs',
        gettext("Show costs?"), 'boolean', False,
        category_label=PREF_LABEL_EXPLAIN
    )

    self.explain_buffers = self.preference.register(
        'Explain', 'explain_buffers',
        gettext("Show buffers?"), 'boolean', False,
        category_label=PREF_LABEL_EXPLAIN
    )

    self.explain_timing = self.preference.register(
        'Explain', 'explain_timing',
        gettext("Show timing?"), 'boolean', False,
        category_label=PREF_LABEL_EXPLAIN
    )

    self.explain_summary = self.preference.register(
        'Explain', 'explain_summary',
        gettext("Show summary?"), 'boolean', False,
        category_label=PREF_LABEL_EXPLAIN
    )

    self.explain_settings = self.preference.register(
        'Explain', 'explain_settings',
        gettext("Show settings?"), 'boolean', False,
        category_label=PREF_LABEL_EXPLAIN
    )

    self.explain_wal = self.preference.register(
        'Explain', 'explain_wal',
        gettext("Show WAL?"), 'boolean', False,
        category_label=PREF_LABEL_EXPLAIN
    )

    self.explain_generic_plan = self.preference.register(
        'Explain', 'explain_generic_plan',
        gettext("Show generic plan?"), 'boolean', False,
        category_label=PREF_LABEL_EXPLAIN
    )

    self.explain_memory = self.preference.register(
        'Explain', 'explain_memory',
        gettext("Show memory?"), 'boolean', False,
        category_label=PREF_LABEL_EXPLAIN
    )

    self.auto_commit = self.preference.register(
        'Options', 'auto_commit',
        gettext("Auto commit?"), 'boolean', True,
        category_label=PREF_LABEL_OPTIONS,
        help_str=gettext('Set auto commit on or off by default in new Query '
                         'Tool tabs.')
    )

    self.auto_rollback = self.preference.register(
        'Options', 'auto_rollback',
        gettext("Auto rollback on error?"), 'boolean', False,
        category_label=PREF_LABEL_OPTIONS,
        help_str=gettext('Set auto rollback on or off by default in new Query '
                         'Tool tabs.')
    )

    self.server_cursor = self.preference.register(
        'Options', 'server_cursor',
        gettext("Use server cursor?"), 'boolean', False,
        category_label=PREF_LABEL_OPTIONS,
        help_str=gettext('If set to True, the dataset will be fetched using a'
                         ' server-side cursor after the query is executed.'
                         ' This allows controlled data transfer to the client,'
                         ' enabling examination of large datasets without'
                         ' loading them entirely into memory.')
    )

    self.show_prompt_save_query_changes = self.preference.register(
        'Options', 'prompt_save_query_changes',
        gettext("Prompt to save unsaved query changes?"), 'boolean', True,
        category_label=PREF_LABEL_OPTIONS,
        help_str=gettext(
            'Specifies whether or not to prompt the user to save unsaved '
            'queries on Query Tool exit.'
        )
    )

    self.table_view_data_by_pk = self.preference.register(
        'Options', 'table_view_data_by_pk',
        gettext("Sort View Data results by primary key columns?"),
        'boolean', True,
        category_label=PREF_LABEL_OPTIONS,
        help_str=gettext("If set to True, data returned when using the "
                         "View/Edit Data - All Rows option will be sorted by "
                         "the Primary Key columns by default. When using the "
                         "First/Last 100 Rows options, data is always sorted.")
    )

    self.view_data_default_row_limit = self.preference.register(
        'Options', 'view_data_default_row_limit',
        gettext("Default row limit for View Data"), 'integer', 0,
        min_val=0,
        category_label=PREF_LABEL_OPTIONS,
        help_str=gettext(
            "Specify the maximum number of rows to fetch when using the "
            "View/Edit Data - All Rows option. This appends a LIMIT clause "
            "to the generated query, which can significantly improve "
            "performance on very large tables. Set to 0 (the default) to "
            "fetch all rows with no limit (the existing behavior). This "
            "does not affect the First/Last 100 Rows options."
        )
    )

    self.show_prompt_save_data_changes = self.preference.register(
        'Options', 'prompt_save_data_changes',
        gettext("Prompt to save unsaved data changes?"), 'boolean', True,
        category_label=PREF_LABEL_OPTIONS,
        help_str=gettext(
            'Specifies whether or not to prompt the user to save unsaved '
            'data on data grid exit.'
        )
    )

    self.show_prompt_commit_transaction = self.preference.register(
        'Options', 'prompt_commit_transaction',
        gettext("Prompt to commit/rollback active transactions?"), 'boolean',
        True,
        category_label=PREF_LABEL_OPTIONS,
        help_str=gettext(
            'Specifies whether or not to prompt the user to commit or '
            'rollback an active transaction on Query Tool exit.'
        )
    )

    self.copy_sql_to_query_tool = self.preference.register(
        'Options', 'copy_sql_to_query_tool',
        gettext("Copy SQL from main window to query tool?"), 'boolean',
        False,
        category_label=PREF_LABEL_OPTIONS,
        help_str=gettext(
            'Specifies whether or not to copy SQL to the Query Tool from '
            'the main window.'
        )
    )

    self.open_file_in_new_tab = self.preference.register(
        'Options', 'open_in_new_tab',
        gettext("Open the file in a new tab?"), 'boolean',
        False,
        category_label=PREF_LABEL_OPTIONS,
        help_str=gettext(
            'Specifies whether or not to open the file in a new tab.'
        )
    )

    self.sql_file_drop_action = self.preference.register(
        'Options', 'sql_file_drop_action',
        gettext("On SQL file drop"), 'options', 'replace',
        category_label=PREF_LABEL_OPTIONS,
        options=[{'label': gettext('Always replace content'),
                  'value': 'replace'},
                 {'label': gettext('Always merge content'),
                  'value': 'merge'},
                 {'label': gettext('Ask'), 'value': 'ask'}],
        control_props={
            'allowClear': False,
            'tags': False
        },
        help_str=gettext(
            'Controls what happens when a SQL file is dropped onto the '
            'Query Tool editor. Replace clears the editor and loads the '
            'file content. Merge inserts the file content at the current '
            'cursor position. Ask prompts when the editor already has '
            'content. Dropping a file does not change the file associated '
            'with the tab; Save still targets the previously opened path.'
        )
    )

    self.view_edit_promotion_warning = self.preference.register(
        'Options', 'view_edit_promotion_warning',
        gettext("Show View/Edit Data Promotion Warning?"),
        'boolean', True,
        category_label=PREF_LABEL_OPTIONS,
        help_str=gettext(
            'If set to True, the View/Edit Data tool will show a confirmation '
            'dialog to promote to Query Tool when the query is edited.'
        )
    )

    self.underline_query_cursor = self.preference.register(
        'Options', 'underline_query_cursor',
        gettext("Underline query at cursor?"),
        'boolean', False,
        category_label=PREF_LABEL_OPTIONS,
        help_str=gettext(
            'If set to True, the Query Tool will parse and underline '
            'the query at the cursor position.'
        )
    )

    self.underlined_query_execute_warning = self.preference.register(
        'Options', 'underlined_query_execute_warning',
        gettext("Underlined query execute warning?"),
        'boolean', True,
        category_label=PREF_LABEL_OPTIONS,
        help_str=gettext(
            'If set to True, the Query Tool will display a warning when '
            'clicking the Execute Query button. The warning will appear '
            'only if "Underline query at cursor?" is set to False.'
        )
    )

    self.csv_quoting = self.preference.register(
        'CSV_output', 'csv_quoting',
        gettext("CSV quoting"), 'options', 'strings',
        category_label=PREF_LABEL_CSV_TXT,
        options=[{'label': gettext('None'), 'value': 'none'},
                 {'label': gettext('All'), 'value': 'all'},
                 {'label': gettext('Strings'), 'value': 'strings'}],
        control_props={
            'allowClear': False,
            'tags': False
        }
    )

    self.csv_quote_char = self.preference.register(
        'CSV_output', 'csv_quote_char',
        gettext("CSV quote character"), 'options', '"',
        category_label=PREF_LABEL_CSV_TXT,
        options=[{'label': '"', 'value': '"'},
                 {'label': '\'', 'value': '\''}],
        control_props={
            'allowClear': False,
            'tags': False,
            'creatable': True,
            'maxLength': 1
        }
    )

    self.csv_field_separator = self.preference.register(
        'CSV_output', 'csv_field_separator',
        gettext("CSV field separator"), 'options', ',',
        category_label=PREF_LABEL_CSV_TXT,
        options=[{'label': ';', 'value': ';'},
                 {'label': ',', 'value': ','},
                 {'label': '|', 'value': '|'},
                 {'label': gettext('Tab'), 'value': '\t'}],
        control_props={
            'allowClear': False,
            'tags': False,
            'creatable': True,
            'maxLength': 1
        }
    )

    self.replace_nulls_with = self.preference.register(
        'CSV_output', 'csv_replace_nulls_with',
        gettext("Replace null values with"), 'text', 'NULL',
        category_label=PREF_LABEL_CSV_TXT,
        help_str=gettext('Specifies the string that represents a null value '
                         'while downloading query results as CSV. You can '
                         'specify any arbitrary string to represent a '
                         'null value, with quotes if desired.'),
        allow_blanks=True
    )

    self.csv_output_encoding = self.preference.register(
        'CSV_output', 'csv_output_encoding',
        gettext("Output file encoding"), 'options', 'utf-8',
        category_label=PREF_LABEL_CSV_TXT,
        options=[{'label': 'utf-8', 'value': 'utf-8'},
                 {'label': 'utf-16', 'value': 'utf-16'},
                 {'label': 'latin-1', 'value': 'latin-1'},
                 {'label': 'windows-1252', 'value': 'windows-1252'}],
        control_props={
            'allowClear': False,
            'tags': False,
            'creatable': True
        },
        help_str=gettext('The character encoding used when saving query '
                         'results to a file. Defaults to utf-8. A different '
                         'encoding can be typed in if it is not listed. '
                         'Any character that the chosen encoding cannot '
                         'represent is written as a question mark (?).')
    )

    self.csv_add_bom = self.preference.register(
        'CSV_output', 'csv_add_bom',
        gettext("Add byte order mark (BOM)?"), 'boolean',
        False, category_label=PREF_LABEL_CSV_TXT,
        help_str=gettext('If set to True, a byte order mark (BOM) is added at '
                         'the start of the saved file when a UTF encoding is '
                         'used. This helps applications such as Microsoft '
                         'Excel detect the encoding correctly. The utf-16, '
                         'utf-32 and utf-8-sig encodings always include a '
                         'BOM, whatever this is set to.')
    )

    self.results_grid_quoting = self.preference.register(
        'Results_grid', 'results_grid_quoting',
        gettext("Result copy quoting"), 'options', 'strings',
        category_label=PREF_LABEL_RESULTS_GRID,
        options=[{'label': gettext('None'), 'value': 'none'},
                 {'label': gettext('All'), 'value': 'all'},
                 {'label': gettext('Strings'), 'value': 'strings'}],
        control_props={
            'allowClear': False,
            'tags': False
        }
    )

    self.results_grid_quote_char = self.preference.register(
        'Results_grid', 'results_grid_quote_char',
        gettext("Result copy quote character"), 'options', '"',
        category_label=PREF_LABEL_RESULTS_GRID,
        help_str=gettext('The quote character used when copying data. It is '
                         'not applied when copying a single cell unless '
                         'Quote single cell copies? is set to True.'),
        options=[{'label': '"', 'value': '"'},
                 {'label': '\'', 'value': '\''}],
        control_props={
            'allowClear': False,
            'tags': False
        }
    )

    self.results_grid_field_separator = self.preference.register(
        'Results_grid', 'results_grid_field_separator',
        gettext("Result copy field separator"), 'options', '\t',
        category_label=PREF_LABEL_RESULTS_GRID,
        options=[{'label': ';', 'value': ';'},
                 {'label': ',', 'value': ','},
                 {'label': '|', 'value': '|'},
                 {'label': gettext('Tab'), 'value': '\t'}],
        control_props={
            'allowClear': False,
            'tags': False
        }
    )

    self.results_grid_quote_single_cell = self.preference.register(
        'Results_grid', 'results_grid_quote_single_cell',
        gettext("Quote single cell copies?"), 'boolean',
        False, category_label=PREF_LABEL_RESULTS_GRID,
        help_str=gettext('If set to True, copying a single cell quotes the '
                         'value according to the Result copy quoting and '
                         'Result copy quote character settings, as when '
                         'copying multiple cells. If set to False, a single '
                         'cell is copied without quotes.')
    )

    self.copy_column_headers = self.preference.register(
        'Results_grid', 'copy_column_headers',
        gettext("Copy with headers?"), 'boolean',
        False, category_label=PREF_LABEL_RESULTS_GRID,
        help_str=gettext('If set to True, the column headers are included by '
                         'default when copying data from the results grid. '
                         'This can still be toggled per-copy from the results '
                         'grid copy menu.')
    )

    self.column_data_auto_resize = self.preference.register(
        'Results_grid', 'column_data_auto_resize',
        gettext("Columns sized by"), 'radioModern', 'by_data',
        options=[{'label': gettext('Column data'), 'value': 'by_data'},
                 {'label': gettext('Column name'), 'value': 'by_name'}],
        category_label=PREF_LABEL_RESULTS_GRID,
        help_str=gettext(
            'If set to \'Column data\', columns will auto-size to the maximum '
            'width of the data in the column as loaded in the first batch. If '
            'set to \'Column name\', the column will be sized to the widest '
            'of the data type or column name.'
        ),
        dependents=['column_data_max_width']
    )

    self.column_data_max_width = self.preference.register(
        'Results_grid', 'column_data_max_width',
        gettext("Maximum column width"), 'integer', 0,
        category_label=PREF_LABEL_RESULTS_GRID,
        help_str=gettext(
            'Specify the maximum width of the column in pixels when '
            '\'Columns sized by\' is set to \'Column data\'.'
        ),
    )

    self.data_result_rows_per_page = self.preference.register(
        'Results_grid', 'data_result_rows_per_page',
        gettext("Data result rows per page"), 'integer',
        DATA_RESULT_ROWS_PER_PAGE, min_val=10,
        category_label=PREF_LABEL_RESULTS_GRID,
        help_str=gettext('Specify the number of records to fetch in one '
                         'batch. Changing this value will override the '
                         'DATA_RESULT_ROWS_PER_PAGE setting from the config '
                         'file.')
    )

    self.multi_result_sets = self.preference.register(
        'Results_grid', 'multi_result_sets',
        gettext("Show all result sets?"), 'boolean',
        False, category_label=PREF_LABEL_RESULTS_GRID,
        help_str=gettext('If set to True, every result set returned by a '
                         'script with several statements can be shown. If '
                         'set to False, only the result of the last '
                         'statement is shown. Not used with a server cursor. '
                         'Takes effect the next time a query is run.')
    )

    self.multi_result_sets_editable = self.preference.register(
        'Results_grid', 'multi_result_sets_editable',
        gettext("Allow editing in multiple result sets?"), 'boolean',
        False, category_label=PREF_LABEL_RESULTS_GRID,
        help_str=gettext('If set to True, each result set of a script that '
                         'returns several can be edited, if it could be '
                         'when its query is run alone. If set to False, '
                         'they are read-only. Only used if all result sets '
                         'are shown.')
    )

    self.max_result_sets = self.preference.register(
        'Results_grid', 'max_result_sets',
        gettext("Maximum result sets"), 'integer', 0,
        min_val=MIN_RESULT_SETS, max_val=MAX_RESULT_SETS,
        category_label=PREF_LABEL_RESULTS_GRID,
        help_str=gettext('The number of result sets to keep when a script '
                         'returns several. The most recent ones are kept. '
                         'Set to 0 to keep them all. All the rows of the '
                         'result sets kept stay in the memory of the pgAdmin '
                         'server until the next query is run or the Query '
                         'Tool is closed.')
    )

    self.results_grid_font_size = self.preference.register(
        'Results_grid', 'results_grid_font_size',
        gettext("Font size"), 'numeric', 1,
        min_val=0.1,
        max_val=10,
        category_label=PREF_LABEL_RESULTS_GRID,
        help_str=gettext(
            'The font size to use for the cells and column headers of the '
            'results grid; row heights scale with it. The value specified '
            'is a multiple of the default size, in which 1 is the default. '
            'For example, to increase the font size by 20 percent use a '
            'value of 1.2, or to reduce by 20 percent, use a value of 0.8. '
            'Minimum 0.1, maximum 10.'
        )
    )

    self.stripped_rows = self.preference.register(
        'Results_grid', 'striped_rows',
        gettext("Striped rows?"), 'boolean',
        True, category_label=PREF_LABEL_RESULTS_GRID,
        help_str=gettext('If set to True, the result grid will display'
                         ' rows with alternating background colors.')
    )

    self.max_column_data_display_length = self.preference.register(
        'Results_grid', 'max_column_data_display_length',
        gettext("Max column data display length"), 'integer',
        200, category_label=PREF_LABEL_RESULTS_GRID,
        help_str=gettext('Maximum number of characters to display in a '
                         'data cell.')
    )

    self.display_bytea_as_hex = self.preference.register(
        'Results_grid', 'display_bytea_as_hex',
        gettext("Show binary data as hex?"), 'boolean',
        False, category_label=PREF_LABEL_RESULTS_GRID,
        help_str=gettext('If set to True, bytea values are shown in the '
                         'results grid in PostgreSQL\'s hex format (\\x...) '
                         'rather than as [binary data]. The values are '
                         'fetched in full, so this may be slow for large '
                         'binary values. Binary data still cannot be '
                         'edited in the results grid. Takes effect the '
                         'next time a query is run.')
    )

    self.display_connection_status = self.preference.register(
        'display', 'connection_status',
        gettext("Connection status"), 'boolean', True,
        category_label=PREF_LABEL_DISPLAY,
        help_str=gettext('If set to True, the Query Tool '
                         'will monitor and display the connection and '
                         'transaction status.')
    )

    self.connection_status = self.preference.register(
        'display', 'connection_status_fetch_time',
        gettext("Connection status refresh rate"), 'integer', 2,
        min_val=1, max_val=600,
        category_label=PREF_LABEL_DISPLAY,
        help_str=gettext(
            'The number of seconds between connection/transaction '
            'status polls.'
        )
    )

    self.query_success_notification = self.preference.register(
        'display', 'query_success_notification',
        gettext("Show query success notification?"), 'boolean', True,
        category_label=PREF_LABEL_DISPLAY,
        help_str=gettext('If set to True, the Query Tool '
                         'will show notifications on successful query '
                         'execution.')
    )

    self.preference.register(
        'keyboard_shortcuts',
        'execute_script',
        gettext('Execute script'),
        'keyboardshortcut',
        {
            'alt': False,
            'shift': False,
            'control': False,
            'key': {
                'key_code': 116,
                'char': 'F5'
            }
        },
        category_label=PREF_LABEL_KEYBOARD_SHORTCUTS,
        fields=shortcut_fields
    )

    self.preference.register(
        'keyboard_shortcuts',
        'execute_cursor',
        gettext('Execute query'),
        'keyboardshortcut',
        {
            'alt': True,
            'shift': False,
            'control': False,
            'ctrl_is_meta': False,
            'key': {
                'key_code': 116,
                'char': 'F5'
            }
        },
        category_label=PREF_LABEL_KEYBOARD_SHORTCUTS,
        fields=shortcut_fields
    )

    self.preference.register(
        'keyboard_shortcuts',
        'save_data',
        gettext('Save data changes'),
        'keyboardshortcut',
        {
            'alt': False,
            'shift': False,
            'control': False,
            'key': {
                'key_code': 117,
                'char': 'F6'
            }
        },
        category_label=PREF_LABEL_KEYBOARD_SHORTCUTS,
        fields=shortcut_fields
    )

    self.preference.register(
        'keyboard_shortcuts',
        'explain_query',
        gettext('EXPLAIN query'),
        'keyboardshortcut',
        {
            'alt': False,
            'shift': False,
            'control': False,
            'key': {
                'key_code': 118,
                'char': 'F7'
            }
        },
        category_label=PREF_LABEL_KEYBOARD_SHORTCUTS,
        fields=shortcut_fields
    )

    self.preference.register(
        'keyboard_shortcuts',
        'explain_analyze_query',
        gettext('EXPLAIN ANALYZE query'),
        'keyboardshortcut',
        {
            'alt': False,
            'shift': True,
            'control': False,
            'key': {
                'key_code': 118,
                'char': 'F7'
            }
        },
        category_label=PREF_LABEL_KEYBOARD_SHORTCUTS,
        fields=shortcut_fields
    )

    self.preference.register(
        'keyboard_shortcuts',
        'clear_query',
        gettext('Clear query'),
        'keyboardshortcut',
        {
            'alt': True,
            'shift': False,
            'control': True,
            'key': {
                'key_code': 76,
                'char': 'l'
            }
        },
        category_label=PREF_LABEL_KEYBOARD_SHORTCUTS,
        fields=shortcut_fields
    )

    self.preference.register(
        'keyboard_shortcuts',
        'download_results',
        gettext('Download results'),
        'keyboardshortcut',
        {
            'alt': False,
            'shift': False,
            'control': False,
            'key': {
                'key_code': 119,
                'char': 'F8'
            }
        },
        category_label=PREF_LABEL_KEYBOARD_SHORTCUTS,
        fields=shortcut_fields
    )

    self.preference.register(
        'keyboard_shortcuts',
        'move_previous',
        gettext('Previous tab'),
        'keyboardshortcut',
        {
            'alt': True,
            'shift': True,
            'control': False,
            'key': {
                'key_code': 219,
                'char': '['
            }
        },
        category_label=PREF_LABEL_KEYBOARD_SHORTCUTS,
        fields=shortcut_fields
    )

    self.preference.register(
        'keyboard_shortcuts',
        'move_next',
        gettext('Next tab'),
        'keyboardshortcut',
        {
            'alt': True,
            'shift': True,
            'control': False,
            'key': {
                'key_code': 221,
                'char': ']'
            }
        },
        category_label=PREF_LABEL_KEYBOARD_SHORTCUTS,
        fields=shortcut_fields
    )

    self.preference.register(
        'keyboard_shortcuts',
        'switch_panel',
        gettext('Switch panel'),
        'keyboardshortcut',
        {
            'alt': True,
            'shift': True,
            'control': False,
            'key': {
                'key_code': 9,
                'char': 'Tab'
            }
        },
        category_label=PREF_LABEL_KEYBOARD_SHORTCUTS,
        fields=shortcut_fields
    )

    # All about access keys
    self.preference.register(
        'keyboard_shortcuts', 'btn_open_file',
        gettext('Open file'), 'keyboardshortcut',
        {
            'alt': False,
            'shift': False,
            'control': True,
            'ctrl_is_meta': True,
            'key': {
                'key_code': 79,
                'char': 'o'
            },
        },
        category_label=PREF_LABEL_KEYBOARD_SHORTCUTS,
        fields=shortcut_fields
    )

    self.preference.register(
        'keyboard_shortcuts', 'btn_save_file',
        gettext('Save file'), 'keyboardshortcut',
        {
            'alt': False,
            'shift': False,
            'control': True,
            'ctrl_is_meta': True,
            'key': {
                'key_code': 83,
                'char': 's'
            }
        },
        category_label=PREF_LABEL_KEYBOARD_SHORTCUTS,
        fields=shortcut_fields
    )

    self.preference.register(
        'keyboard_shortcuts', 'btn_add_row',
        gettext('Add row'), 'keyboardshortcut',
        {
            'alt': True,
            'shift': True,
            'control': False,
            'ctrl_is_meta': False,
            'key': {
                'key_code': 65,
                'char': 'a'
            }
        },
        category_label=PREF_LABEL_KEYBOARD_SHORTCUTS,
        fields=shortcut_fields
    )

    self.preference.register(
        'keyboard_shortcuts', 'btn_paste_row',
        gettext('Paste rows'), 'keyboardshortcut',
        {
            'alt': True,
            'shift': True,
            'control': False,
            'ctrl_is_meta': False,
            'key': {
                'key_code': 80,
                'char': 'p'
            }
        },
        category_label=PREF_LABEL_KEYBOARD_SHORTCUTS,
        fields=shortcut_fields
    )

    self.preference.register(
        'keyboard_shortcuts', 'btn_delete_row',
        gettext('Delete rows'), 'keyboardshortcut',
        {
            'alt': True,
            'shift': True,
            'control': False,
            'ctrl_is_meta': False,
            'key': {
                'key_code': 68,
                'char': 'd'
            }
        },
        category_label=PREF_LABEL_KEYBOARD_SHORTCUTS,
        fields=shortcut_fields
    )

    self.preference.register(
        'keyboard_shortcuts', 'btn_filter_dialog',
        gettext('Filter dialog'), 'keyboardshortcut',
        {
            'alt': True,
            'shift': True,
            'control': False,
            'ctrl_is_meta': False,
            'key': {
                'key_code': 70,
                'char': 'f'
            }
        },
        category_label=PREF_LABEL_KEYBOARD_SHORTCUTS,
        fields=shortcut_fields
    )

    self.preference.register(
        'keyboard_shortcuts', 'btn_filter_options',
        gettext('Filter options'), 'keyboardshortcut',
        {
            'alt': True,
            'shift': True,
            'control': False,
            'ctrl_is_meta': False,
            'key': {
                'key_code': 73,
                'char': 'i'
            }
        },
        category_label=PREF_LABEL_KEYBOARD_SHORTCUTS,
        fields=shortcut_fields
    )

    self.preference.register(
        'keyboard_shortcuts', 'btn_execute_options',
        gettext('Execute options'), 'keyboardshortcut',
        {
            'alt': True,
            'shift': True,
            'control': False,
            'ctrl_is_meta': False,
            'key': {
                'key_code': 88,
                'char': 'x'
            }
        },
        category_label=PREF_LABEL_KEYBOARD_SHORTCUTS,
        fields=shortcut_fields
    )

    self.preference.register(
        'keyboard_shortcuts', 'btn_cancel_query',
        gettext('Cancel query'), 'keyboardshortcut',
        {
            'alt': True,
            'shift': True,
            'control': False,
            'ctrl_is_meta': False,
            'key': {
                'key_code': 67,
                'char': 'c'
            }
        },
        category_label=PREF_LABEL_KEYBOARD_SHORTCUTS,
        fields=shortcut_fields
    )

    self.preference.register(
        'keyboard_shortcuts', 'btn_edit_options',
        gettext('Edit options'), 'keyboardshortcut',
        {
            'alt': True,
            'shift': True,
            'control': False,
            'ctrl_is_meta': False,
            'key': {
                'key_code': 78,
                'char': 'n'
            }
        },
        category_label=PREF_LABEL_KEYBOARD_SHORTCUTS,
        fields=shortcut_fields
    )

    self.preference.register(
        'keyboard_shortcuts',
        'toggle_case',
        gettext('Toggle case of selected text'),
        'keyboardshortcut',
        {
            'alt': False,
            'shift': True,
            'control': True,
            'key': {
                'key_code': 85,
                'char': 'u'
            }
        },
        category_label=PREF_LABEL_KEYBOARD_SHORTCUTS,
        fields=shortcut_fields
    )

    self.preference.register(
        'auto_completion', 'keywords_in_uppercase',
        gettext("Keywords in uppercase"), 'boolean', True,
        category_label=gettext('Auto completion'),
        help_str=gettext('If set to True, keywords will be displayed '
                         'in upper case for autocomplete.')
    )

    self.preference.register(
        'auto_completion', 'autocomplete_on_key_press',
        gettext("Autocomplete on key press"), 'boolean', False,
        category_label=gettext('Auto completion'),
        help_str=gettext('If set to True, autocomplete will be available on '
                         'key press along with CTRL/CMD + Space. If set to '
                         'False, autocomplete is only activated when CTRL/CMD '
                         '+ Space is pressed.')
    )

    self.preference.register(
        'keyboard_shortcuts',
        'commit_transaction',
        gettext('Commit'),
        'keyboardshortcut',
        {
            'alt': False,
            'shift': True,
            'control': True,
            'key': {
                'key_code': 77,
                'char': 'm'
            }
        },
        category_label=PREF_LABEL_KEYBOARD_SHORTCUTS,
        fields=shortcut_fields
    )

    self.preference.register(
        'keyboard_shortcuts',
        'rollback_transaction',
        gettext('Rollback'),
        'keyboardshortcut',
        {
            'alt': False,
            'shift': True,
            'control': True,
            'key': {
                'key_code': 82,
                'char': 'r'
            }
        },
        category_label=PREF_LABEL_KEYBOARD_SHORTCUTS,
        fields=shortcut_fields
    )

    self.preference.register(
        'keyboard_shortcuts',
        'auto_complete',
        gettext('Auto complete'),
        'keyboardshortcut',
        {
            'alt': False,
            'shift': False,
            'control': True,
            'ctrl_is_meta': False,
            'key': {
                'key_code': 32,
                'char': 'Space'
            }
        },
        category_label=PREF_LABEL_KEYBOARD_SHORTCUTS,
        fields=shortcut_fields
    )

    self.row_limit = self.preference.register(
        'graph_visualiser', 'row_limit',
        gettext("Row Limit"), 'integer',
        10000, min_val=1, category_label=PREF_LABEL_GRAPH_VISUALISER,
        help_str=gettext('This setting specifies the maximum number of rows '
                         'that will be plotted on a chart. Increasing this '
                         'limit may impact performance if charts are plotted '
                         'with very high numbers of rows.')
    )

    self.custom_tile_url = self.preference.register(
        'geometry_viewer', 'custom_tile_url',
        gettext("Custom tile provider URL"), 'text',
        geometry_viewer_defaults['url'],
        category_label=PREF_LABEL_GEOMETRY_VIEWER,
        control_props={
            'placeholder': 'https://{s}.tile.example.com/{z}/{x}/{y}.png',
            'maxLength': 1024
        },
        help_str=gettext('URL template of a custom XYZ tile provider used '
                         'as a base layer in the Geometry Viewer, e.g. '
                         'https://myserver.example.com/tiles/{z}/{x}/{y}'
                         '.png. The template must contain the {x}, {y} and '
                         '{z} placeholders, and may contain {s} for '
                         'subdomains (a, b, c). Leave empty to disable the '
                         'custom tile provider. Defaults to the '
                         'administrator-configured '
                         'DEFAULT_GEOMETRY_VIEWER_PROVIDER, if any.'),
        allow_blanks=True
    )

    self.custom_tile_name = self.preference.register(
        'geometry_viewer', 'custom_tile_name',
        gettext("Custom tile provider name"), 'text',
        geometry_viewer_defaults['name'],
        category_label=PREF_LABEL_GEOMETRY_VIEWER,
        help_str=gettext('Display name of the custom tile provider in the '
                         'layer selector of the Geometry Viewer.'),
        allow_blanks=True
    )

    self.custom_tile_crs = self.preference.register(
        'geometry_viewer', 'custom_tile_crs',
        gettext("Custom tile provider CRS"), 'options',
        geometry_viewer_defaults['crs'],
        category_label=PREF_LABEL_GEOMETRY_VIEWER,
        options=[{'label': gettext('EPSG:3857 (Web Mercator)'),
                  'value': 'EPSG:3857'},
                 {'label': gettext('EPSG:4326'), 'value': 'EPSG:4326'},
                 {'label': gettext('EPSG:3395'), 'value': 'EPSG:3395'}],
        control_props={
            'allowClear': False,
            'tags': False
        },
        help_str=gettext('Coordinate reference system of the custom tile '
                         'provider. If it is not EPSG:3857 (Web Mercator), '
                         'the built-in tile layers will be hidden as they '
                         'cannot be mixed with other coordinate systems.')
    )

    self.custom_tile_attribution = self.preference.register(
        'geometry_viewer', 'custom_tile_attribution',
        gettext("Custom tile provider attribution"), 'text',
        geometry_viewer_defaults['attribution'],
        category_label=PREF_LABEL_GEOMETRY_VIEWER,
        help_str=gettext('Attribution text shown on the map for the custom '
                         'tile provider. May contain HTML links.'),
        allow_blanks=True
    )

    self.custom_tile_max_zoom = self.preference.register(
        'geometry_viewer', 'custom_tile_max_zoom',
        gettext("Custom tile provider max zoom"), 'integer',
        geometry_viewer_defaults['max_zoom'],
        min_val=0, max_val=25,
        category_label=PREF_LABEL_GEOMETRY_VIEWER,
        help_str=gettext('Maximum zoom level of the custom tile provider.')
    )
