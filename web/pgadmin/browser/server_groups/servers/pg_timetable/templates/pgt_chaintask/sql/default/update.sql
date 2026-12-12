{% import 'macros/pgt_chaintask.macros' as TASK %}
{{ TASK.UPDATE(chain_id, task_id, data, conn, has_task_live) }}
