##########################################################################
#
# pgAdmin 4 - PostgreSQL Tools
#
# Copyright (C) 2013 - 2026, The pgAdmin Development Team
# This software is released under the PostgreSQL Licence
#
##########################################################################

""" Implements Utility class for Table and Partitioned Table. """

import copy

from pgadmin.utils.ajax import internal_server_error
from pgadmin.tools.schema_diff.directory_compare import compare_dictionaries,\
    are_dictionaries_identical
from pgadmin.tools.schema_diff.compare import SchemaDiffObjectCompare
from pgadmin.tools.schema_diff.node_registry import SchemaDiffRegistry


class SchemaDiffTableCompare(SchemaDiffObjectCompare):
    # Tablespace OIDs are local to a cluster. Compare their names instead.
    table_keys_to_ignore = ['oid', 'schema', 'edit_types', 'attnum',
                            'col_type', 'references', 'reltuples', 'oid-2',
                            'rows_cnt', 'hastoasttable', 'relhassubclass',
                            'relacl_str', 'setting', 'spcoid']

    # 'seqrelid' (the sequence a column owns) and 'defseqrelid' (the
    # sequence referenced by the column's nextval() DEFAULT) are compared
    # against EACH OTHER by get_formatted_columns() to reproject a column
    # as SERIAL/BIGSERIAL/SMALLSERIAL (see columns/utils.py, #9896/#10100/
    # #10101) -- but the resulting raw sequence OIDs are otherwise
    # meaningless across two independently-created databases, even when
    # both sides have an identical SERIAL column. Without ignoring
    # 'defseqrelid' here too, Schema Diff falsely reports such columns (and
    # therefore their whole table) as different, and generates an invalid
    # `ALTER COLUMN ... TYPE bigserial` statement despite both sides having
    # the exact same reprojected cltype.
    column_keys_to_ignore = ['atttypid', 'edit_types', 'elemoid', 'seqrelid',
                             'indkey', 'seqtypid', 'defseqrelid']

    # 'serial_defval' keeps the nextval() default that reprojecting a
    # column as SERIAL empties (#10292). It names the sequence with its
    # schema, so it differs whenever schemas with different names are
    # compared, even though the columns are the same. Whether a column is
    # SERIAL is already compared through its type. It cannot go in
    # column_keys_to_ignore, as compare_target_cols() deletes those keys,
    # and the SQL for converting a column to SERIAL needs this one.
    serial_keys_to_ignore = ['serial_defval']

    # 'notnull_conname' (the name of a column's NOT NULL constraint) and
    # 'notnull_inherited' serve the column dialog, and the SQL for a
    # constraint that cannot be made NO INHERIT inline. Whether the
    # constraint is NO INHERIT is compared through 'notnull_noinherit'.
    # They stay in the column for the SQL, as serial_keys_to_ignore do.
    notnull_keys_to_ignore = ['notnull_conname', 'notnull_inherited']

    # 'conkey' and 'confkey' are attribute numbers, which differ between
    # databases whenever a column has been dropped from one of the tables,
    # even though the columns they name are the same. The columns are
    # compared by name through each constraint's 'columns' list instead
    # (#10446), and a foreign key whose columns differ is recreated (see
    # table_constraint_comp()).
    constraint_keys_to_ignore = ['relname', 'nspname', 'parent_tbl',
                                 'attrelid', 'adrelid', 'fknsp', 'confrelid',
                                 'references', 'refnsp', 'remote_schema',
                                 'conkey', 'confkey', 'indkey',
                                 'references_table_name', 'refnspoid']

    trigger_keys_to_ignore = ['xmin', 'tgrelid', 'tgfoid', 'tgqual',
                              'tgconstraint']
    index_keys_to_ignore = ['indrelid', 'indclass']

    keys_to_ignore = table_keys_to_ignore + column_keys_to_ignore + \
        serial_keys_to_ignore + notnull_keys_to_ignore + \
        constraint_keys_to_ignore + \
        trigger_keys_to_ignore + index_keys_to_ignore

    def compare(self, **kwargs):
        """
        This function is used to compare all the table objects
        from two different schemas.

        :param kwargs:
        :return:
        """
        source_params = {'sid': kwargs.get('source_sid'),
                         'did': kwargs.get('source_did'),
                         'scid': kwargs.get('source_scid')}
        target_params = {'sid': kwargs.get('target_sid'),
                         'did': kwargs.get('target_did'),
                         'scid': kwargs.get('target_scid')}
        ignore_owner = kwargs.get('ignore_owner')
        ignore_whitespaces = kwargs.get('ignore_whitespaces')
        ignore_tablespace = kwargs.get('ignore_tablespace')
        ignore_grants = kwargs.get('ignore_grants')

        group_name = kwargs.get('group_name')
        source_schema_name = kwargs.get('source_schema_name', None)
        source_tables = {}
        target_tables = {}

        status, target_schema = self.get_schema(**target_params)
        if not status:
            return internal_server_error(errormsg=target_schema)

        if 'scid' in source_params and source_params['scid'] is not None:
            source_tables = self.fetch_tables(**source_params,
                                              with_serial_cols=True)

        if 'scid' in target_params and target_params['scid'] is not None:
            target_tables = self.fetch_tables(**target_params,
                                              with_serial_cols=True)

        self._add_fk_referenced_schema(source_tables, target_schema)
        self._add_fk_referenced_schema(target_tables)
        self._clear_trigger_target_schema(source_tables, target_schema)
        self._sort_storage_options(source_tables)
        self._sort_storage_options(target_tables)
        self._use_target_local_values(source_tables, target_tables)

        # If both the dict have no items then return None.
        if not (source_tables or target_tables) or (
                len(source_tables) <= 0 and len(target_tables) <= 0):
            return None

        return compare_dictionaries(view_object=self,
                                    source_params=source_params,
                                    target_params=target_params,
                                    target_schema=target_schema,
                                    source_dict=source_tables,
                                    target_dict=target_tables,
                                    node=self.node_type,
                                    node_label=self.blueprint.collection_label,
                                    group_name=group_name,
                                    ignore_keys=self.keys_to_ignore,
                                    source_schema_name=source_schema_name,
                                    ignore_owner=ignore_owner,
                                    ignore_whitespaces=ignore_whitespaces,
                                    ignore_tablespace=ignore_tablespace,
                                    ignore_grants=ignore_grants)

    def ddl_compare(self, **kwargs):
        """
        This function will compare properties of 2 tables and
        return the source DDL, target DDL and Difference of them.

        :param kwargs:
        :return:
        """
        source_params = {'sid': kwargs.get('source_sid'),
                         'did': kwargs.get('source_did'),
                         'scid': kwargs.get('source_scid'),
                         'tid': kwargs.get('source_oid'),
                         'json_resp': False
                         }

        target_params = {'sid': kwargs.get('target_sid'),
                         'did': kwargs.get('target_did'),
                         'scid': kwargs.get('target_scid'),
                         'tid': kwargs.get('target_oid'),
                         'json_resp': False
                         }

        source = self.get_sql_from_table_diff(**source_params)
        target = self.get_sql_from_table_diff(**target_params)

        return {'source_ddl': source,
                'target_ddl': target,
                'diff_ddl': ''
                }

    @staticmethod
    def table_col_comp(source, target):
        """
        Table Column comparison
        :param source: Source columns
        :param target: Target columns
        :return: Difference of the columns
        """
        source_cols = source['columns']
        target_cols = copy.deepcopy(target['columns'])
        added = []
        updated = []
        different = {'columns': {}}

        for source in source_cols:
            if 'name' in source:
                if isinstance(target_cols, list) and target_cols:
                    SchemaDiffTableCompare.compare_target_cols(source,
                                                               target_cols,
                                                               added, updated)
                else:
                    added.append(source)
            different['columns']['added'] = added
            different['columns']['changed'] = updated

        if target_cols and len(target_cols) > 0:
            different['columns']['deleted'] = target_cols

        return different

    @staticmethod
    def _compared_column(column):
        """
        Return the properties of a column that decide whether it differs,
        leaving out serial_keys_to_ignore and notnull_keys_to_ignore. Those
        stay in the column itself for generating the SQL.
        """
        ignored = SchemaDiffTableCompare.serial_keys_to_ignore + \
            SchemaDiffTableCompare.notnull_keys_to_ignore
        return {key: value for key, value in column.items()
                if key not in ignored}

    @staticmethod
    def compare_target_cols(source, target_cols, added, updated):
        """
        Compare target col with source.
        :param source:
        :param target_cols:
        :param added:
        :param updated:
        :return:
        """
        tmp = None
        for item in target_cols:
            # ignore keys from the columns list
            for ig_key in SchemaDiffTableCompare.column_keys_to_ignore:
                if ig_key in source:
                    del source[ig_key]
                if ig_key in item:
                    del item[ig_key]

            if item['name'] == source['name']:
                tmp = copy.deepcopy(item)
                source['attnum'] = tmp['attnum']

        compared = SchemaDiffTableCompare._compared_column
        if tmp and compared(source) != compared(tmp):
            # check column level grants
            acl_dict = dict()
            if 'attacl' in source and 'attacl' in tmp and \
                    source['attacl'] != tmp['attacl']:
                if len(source['attacl']) > 0 and len(tmp['attacl']) < 1:
                    acl_dict['added'] = source['attacl'].copy()
                    source['attacl'] = acl_dict
                elif len(source['attacl']) < 1 and len(tmp['attacl']) > 0:
                    acl_dict['deleted'] = tmp['attacl'].copy()
                    source['attacl'] = acl_dict
                else:
                    acl_dict['changed'] = source['attacl'].copy()
                    source['attacl'] = acl_dict

            # A column with no comment in the source has a description of
            # None, which the column update template skips, so a comment
            # present only in the target would never be removed. Send an
            # empty string instead, as the column dialog does when a
            # comment is cleared, so that COMMENT ON COLUMN ... IS '' is
            # generated (#10549).
            if source.get('description') is None and \
                    tmp.get('description') is not None:
                source['description'] = ''

            updated.append(source)
            target_cols.remove(tmp)
        elif tmp:
            target_cols.remove(tmp)
        elif tmp is None:
            added.append(source)

    @staticmethod
    def _fk_column_pairs(foreign_key):
        """
        Return the (local column, referenced column) name pairs of a
        foreign key, in order.
        """
        return [(col.get('local_column'), col.get('referenced'))
                for col in foreign_key.get('columns', [])]

    @staticmethod
    def _fk_referenced_schema(foreign_key, target_schema=None):
        """
        Return the schema of a foreign key's referenced table, or None when
        it is the schema of the foreign key's own table.

        Schemas with different names can be compared, so a foreign key to a
        table in its own schema must compare equal on both sides even
        though the schema names differ (#10762). A reference to any other
        schema is still compared by name.

        For a source foreign key, target_schema is the target table's
        schema. A reference to it is also returned as None, because adding
        the foreign key to the target makes it a reference to the target
        table's own schema, which must then compare equal to the source.
        """
        refnsp = foreign_key.get('refnsp')
        if refnsp is not None and (refnsp == foreign_key.get('fknsp') or
                                   refnsp == target_schema):
            return None
        return refnsp

    @staticmethod
    def _add_fk_referenced_schema(tables, target_schema=None):
        """
        Add 'referenced_schema' to each foreign key of the given tables,
        holding _fk_referenced_schema() of it. target_schema is the target
        schema's name when the tables are the source's.

        'refnsp', 'remote_schema' and 'references_table_name' are in
        keys_to_ignore, so that a foreign key to a table in its own schema
        does not make tables in schemas with different names compare as
        different. Without this key, two foreign keys referencing tables of
        the same name in different schemas would not be told apart, and the
        tables would be reported as identical (#10786).
        """
        if not isinstance(tables, dict):
            return
        for table in tables.values():
            if not isinstance(table, dict):
                continue
            for foreign_key in table.get('foreign_key', []):
                foreign_key['referenced_schema'] = \
                    SchemaDiffTableCompare._fk_referenced_schema(
                        foreign_key, target_schema)

    @staticmethod
    def _sort_storage_options(tables):
        """
        Sort the storage options of the given tables and their indexes.

        PostgreSQL keeps them in the order they were set, which has no
        meaning. They cannot be ignored, as some options are not shown
        anywhere else.
        """
        if not isinstance(tables, dict):
            return
        for table in tables.values():
            for key in ('reloptions', 'toast_reloptions'):
                if table.get(key):
                    table[key] = sorted(table[key])
            if table.get('vacuum_settings_str'):
                table['vacuum_settings_str'] = '\n'.join(
                    sorted(table['vacuum_settings_str'].split('\n')))
            # False if the indexes could not be fetched.
            for index in (table.get('index') or {}).values():
                if index.get('reloptions'):
                    index['reloptions'] = sorted(index['reloptions'])

    @staticmethod
    def _use_target_local_values(source_tables, target_tables):
        """
        Give each source table the target's value of the properties that
        only have a meaning within one database, so that equal tables are
        not reported as different because of them (#11175).

        What they stand for is compared through other properties: a type or
        a parent table by its name, and a covering index as an index or a
        constraint of the table. They are not in keys_to_ignore, as that
        would also skip an index or a trigger of the same name, and they are
        not removed, as generating the SQL needs some of them.
        """
        if not isinstance(source_tables, dict) or \
                not isinstance(target_tables, dict):
            return

        def _copy(source, target, keys):
            for key in keys:
                if key in source and key in target:
                    source[key] = target[key]

        def _by_name(table, collection):
            return {item.get('name'): item
                    for item in table.get(collection) or []}

        for name, source in source_tables.items():
            target = target_tables.get(name)
            if target is None:
                continue
            _copy(source, target, ('reloftype', 'typoid', 'default_amname'))
            for collection, keys in (
                    # 'isdup' is whether another schema has a type of the
                    # same name.
                    ('columns', ('isdup', 'inheritedid')),
                    ('foreign_key',
                     ('coveringindex', 'autoindex', 'hasindex'))):
                target_items = _by_name(target, collection)
                for item in source.get(collection) or []:
                    if item.get('name') in target_items:
                        _copy(item, target_items[item['name']], keys)

    @staticmethod
    def _fk_for_target(foreign_key, target_table):
        """
        Return a source foreign key that is to be added to the target table.

        get_sql() looks the referenced table up by the OID in each column's
        'references', but that OID belongs to the source database, and on
        the target it may name another table or none at all. It is removed,
        so that the referenced table is named by 'remote_schema' and
        'remote_table', which hold its schema and name in the source. A
        foreign key to a table in its own schema must reference the target
        table's schema instead.
        """
        if foreign_key.get('remote_schema') is None or \
                foreign_key.get('remote_table') is None:
            return foreign_key

        foreign_key = copy.deepcopy(foreign_key)
        target_schema = target_table.get('schema')
        if target_schema is not None and \
                SchemaDiffTableCompare._fk_referenced_schema(
                    foreign_key) is None:
            foreign_key['remote_schema'] = target_schema
        for column in foreign_key.get('columns', []):
            column.pop('references', None)
        return foreign_key

    @staticmethod
    def table_constraint_comp(source_table, target_table):
        """
        Table Constraint DDL comparison
        :param source_table: Source Table
        :param target_table: Target Table
        :return: Difference of constraints
        """
        different = {}
        non_editable_keys = {'primary_key': ['col_count',
                                             'condeferrable',
                                             'condeferred',
                                             'columns',
                                             'conperiod'],
                             'unique_constraint': ['col_count',
                                                   'condeferrable',
                                                   'condeferred',
                                                   'columns',
                                                   'indnullsnotdistinct',
                                                   'conperiod'],
                             # PostgreSQL 18 cannot alter whether a check
                             # constraint is enforced.
                             'check_constraint': ['consrc', 'conenforced'],
                             'exclude_constraint': ['amname',
                                                    'indconstraint',
                                                    'columns'],
                             'foreign_key': ['condeferrable', 'condeferred',
                                             'confupdtype', 'confdeltype',
                                             'confdelsetcols',
                                             'confmatchtype', 'convalidated',
                                             'conperiod', 'conislocal',
                                             'refnsp', 'reftab']
                             }

        for constraint in ['primary_key', 'unique_constraint',
                           'check_constraint',
                           'exclude_constraint', 'foreign_key']:
            source_cols = source_table[constraint] if \
                constraint in source_table else []
            target_cols = copy.deepcopy(target_table[constraint]) if\
                constraint in target_table else []
            added = []
            updated = []
            deleted = []

            different[constraint] = {}
            for source in source_cols:
                if 'name' in source:
                    if isinstance(target_cols, list) and target_cols:
                        tmp_src = copy.deepcopy(source)
                        if 'oid' in tmp_src:
                            tmp_src.pop('oid')
                        tmp_tar = None
                        tmp = None
                        for item in target_cols:
                            if item['name'] == source['name']:
                                tmp_tar = copy.deepcopy(item)
                                tmp = copy.deepcopy(item)
                                if 'oid' in tmp_tar:
                                    tmp_tar.pop('oid')
                        if tmp_tar and tmp_src != tmp_tar:
                            tmp_updated = copy.deepcopy(source)
                            ref_schema = \
                                SchemaDiffTableCompare._fk_referenced_schema
                            for key in non_editable_keys[constraint]:
                                if key not in tmp_updated:
                                    continue
                                src_val = tmp_updated[key]
                                tar_val = tmp_tar[key]
                                if constraint == 'foreign_key' and \
                                        key == 'refnsp':
                                    src_val = ref_schema(
                                        tmp_updated,
                                        target_table.get('schema'))
                                    tar_val = ref_schema(tmp_tar)
                                if src_val != tar_val:
                                    added.append(source)
                                    deleted.append(tmp_updated)
                                    tmp_updated = None
                                    break
                            # A foreign key's columns cannot be altered, so
                            # it must be recreated if they differ. Only the
                            # column names are compared, as 'references'
                            # holds the referenced table's OID.
                            pairs = SchemaDiffTableCompare._fk_column_pairs
                            if tmp_updated and constraint == 'foreign_key' \
                                    and pairs(tmp_updated) != pairs(tmp_tar):
                                added.append(source)
                                deleted.append(tmp_updated)
                                tmp_updated = None
                            if tmp_updated:
                                if 'oid' in tmp:
                                    tmp_updated['oid'] = tmp['oid']
                                updated.append(tmp_updated)
                            target_cols.remove(tmp)
                        elif tmp_tar and tmp_src == tmp_tar:
                            target_cols.remove(tmp)
                        elif tmp_tar is None:
                            added.append(source)
                    else:
                        added.append(source)
                different[constraint]['added'] = added
                different[constraint]['changed'] = updated
                different[constraint]['deleted'] = deleted

            if constraint == 'foreign_key' and \
                    different[constraint].get('added'):
                different[constraint]['added'] = [
                    SchemaDiffTableCompare._fk_for_target(fk, target_table)
                    for fk in different[constraint]['added']]

            # Keep the drops recorded above for recreated constraints, and
            # add the constraints that are only in the target.
            if target_cols and len(target_cols) > 0:
                different[constraint]['deleted'] = deleted + target_cols

        return different

    def get_sql_from_submodule_diff(self, **kwargs):
        """
        This function returns the DDL/DML statements of the
        submodules of table based on the comparison status.

        :param kwargs:
        :return:
        """
        source_params = kwargs.get('source_params')
        target_params = kwargs.get('target_params')
        target_schema = kwargs.get('target_schema')
        source = kwargs.get('source')
        target = kwargs.get('target')
        diff_dict = kwargs.get('diff_dict')
        ignore_whitespaces = kwargs.get('ignore_whitespaces')
        ignore_tablespace = kwargs.get('ignore_tablespace')

        # Get the difference result for source and target columns
        col_diff = self.table_col_comp(source, target)
        diff_dict.update(col_diff)

        # Get the difference result for source and target constraints
        pk_diff = self.table_constraint_comp(source, target)
        diff_dict.update(pk_diff)

        # When both the source and target tables are partitioned and
        # their partitioning differs, the 'partition' submodule branch
        # below rebuilds the whole table (and every one of its
        # partitions) from scratch, handling any added, removed or
        # bound-changed partition itself. The generic
        # partition add/remove handling in get_sql_from_table_diff (via
        # _check_for_partitions_in_sql) must not also run in that case:
        # it would detach/recreate the same partitions using their real
        # names ahead of the rebuild script, so the rebuild's row-copy
        # step (which reads from the original table) would miss rows
        # already detached out from under it, silently losing data.
        both_partitioned = bool(source.get('is_partitioned') and
                                target.get('is_partitioned'))
        if 'partitions' in diff_dict and both_partitioned:
            del diff_dict['partitions']

        # The rebuild copies the table with LIKE ... INCLUDING ALL and
        # drops the original, losing everything LIKE does not copy
        # (foreign keys, triggers, policies, grants, comments) and failing
        # outright if another table references it. Only rebuild when the
        # partitioning itself differs; any other difference is handled by
        # the ALTER statements generated for the table and its other
        # submodules (#10816).
        rebuild_partitions = both_partitioned and \
            self._partitioning_differs(source, target)

        # Get the difference DDL/DML statements for table
        target_params['diff_data'] = diff_dict
        diff = self.get_sql_from_table_diff(**target_params)

        ignore_sub_modules = ['column', 'constraints']
        if self.manager.version < 100000:
            ignore_sub_modules.append('partition')
        if self.manager.server_type == 'pg' or self.manager.version < 120000:
            ignore_sub_modules.append('compound_trigger')

        # Iterate through all the sub modules of the table
        for module in self.blueprint.submodules:
            if module.node_type not in ignore_sub_modules:
                module_view = \
                    SchemaDiffRegistry.get_node_view(module.node_type)

                if module.node_type == 'partition' and rebuild_partitions:
                    target_ddl = module_view.ddl_compare(
                        target_params=target_params,
                        parent_source_data=source,
                        parent_target_data=target
                    )

                    diff += '\n' + target_ddl
                elif module.node_type != 'partition':
                    dict1 = copy.deepcopy(source[module.node_type])
                    dict2 = copy.deepcopy(target[module.node_type])

                    # Find the duplicate keys in both the dictionaries
                    dict1_keys = set(dict1.keys())
                    dict2_keys = set(dict2.keys())
                    intersect_keys = dict1_keys.intersection(dict2_keys)

                    # Keys that are available in source and missing in target.
                    added = dict1_keys - dict2_keys
                    diff = SchemaDiffTableCompare._compare_source_only(
                        added, module_view, source_params, target_params,
                        dict1, diff, target_schema)

                    # Keys that are available in target and missing in source.
                    removed = dict2_keys - dict1_keys
                    diff = SchemaDiffTableCompare._compare_target_only(
                        removed, module_view, source_params, target_params,
                        dict2, diff, target_schema)

                    # Keys that are available in both source and target.
                    other_param = {
                        "dict1": dict1,
                        "dict2": dict2,
                        "source": source,
                        "target": target,
                        "target_schema": target_schema,
                        "ignore_whitespaces": ignore_whitespaces,
                        "ignore_tablespace": ignore_tablespace
                    }
                    diff = self._compare_source_and_target(
                        intersect_keys, module_view, source_params,
                        target_params, diff, **other_param)

        return diff

    @staticmethod
    def _partitioning_differs(source, target):
        """
        Return True if the partition scheme or the set of partitions
        (names and bounds) of two partitioned tables differ.

        :param source: Source table properties
        :param target: Target table properties
        :return: True if the partitioning differs
        """
        if source.get('partition_scheme') != target.get('partition_scheme'):
            return True

        def _partitions(table):
            # A partition's OID differs between databases even when the
            # partitions are the same, so leave it out of the comparison.
            return sorted(
                ({k: v for k, v in partition.items() if k != 'oid'}
                 for partition in table.get('partitions') or []),
                key=lambda partition: str(partition.get('partition_name')))

        return _partitions(source) != _partitions(target)

    @staticmethod
    def _compare_source_only(added, module_view, source_params, target_params,
                             dict1, diff, target_schema):
        for item in added:
            source_ddl = module_view.ddl_compare(
                source_params=source_params,
                target_params=target_params,
                target_schema=target_schema,
                source=dict1[item],
                target=None,
                comp_status='source_only'
            )

            diff += '\n' + source_ddl
        return diff

    @staticmethod
    def _compare_target_only(removed, module_view, source_params,
                             target_params, dict2, diff, target_schema):
        for item in removed:
            target_ddl = module_view.ddl_compare(
                source_params=source_params,
                target_params=target_params,
                target_schema=target_schema,
                source=None,
                target=dict2[item],
                comp_status='target_only'
            )

            diff += '\n' + target_ddl
        return diff

    def _compare_source_and_target(self, intersect_keys, module_view,
                                   source_params, target_params, diff,
                                   **kwargs):
        dict1 = kwargs['dict1']
        dict2 = kwargs['dict2']
        source = kwargs['source']
        target = kwargs['target']
        target_schema = kwargs['target_schema']
        ignore_whitespaces = kwargs.get('ignore_whitespaces')
        ignore_tablespace = kwargs.get('ignore_tablespace')
        temp_ignore_key = self.keys_to_ignore
        # if ignore_tablespace is True then add all the possible tablespace
        # keys to the ignore keys.
        if ignore_tablespace:
            temp_ignore_key = temp_ignore_key + ['spcname', 'spcoid']

        for key in intersect_keys:
            # Recursively Compare the two dictionary
            if not are_dictionaries_identical(
                    dict1[key], dict2[key], temp_ignore_key,
                    ignore_whitespaces):
                diff_ddl = module_view.ddl_compare(
                    source_params=source_params,
                    target_params=target_params,
                    target_schema=target_schema,
                    source=dict1[key],
                    target=dict2[key],
                    comp_status='different',
                    parent_source_data=source,
                    parent_target_data=target
                )

                diff += '\n' + diff_ddl
        return diff
