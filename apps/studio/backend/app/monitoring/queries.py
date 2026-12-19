"""Predefined read-only Oracle monitoring queries.

Every statement here is a constant reviewed for the observability center.
No user-supplied SQL ever reaches Oracle through this module. All queries
are plain SELECTs against dynamic performance / data dictionary views and
require only the SELECT grants listed in docs/THREAT_MODEL.md.
"""
from __future__ import annotations

# --- Health ---------------------------------------------------------------
# V$INSTANCE: instance identity, status, open mode, startup time.
# V$DATABASE: database role, open mode, name.
Q_HEALTH = """
SELECT i.instance_name,
       i.host_name,
       i.status        AS instance_status,
       i.database_status,
       i.startup_time,
       i.version,
       d.name          AS db_name,
       d.open_mode,
       d.database_role,
       d.log_mode
FROM   v$instance i, v$database d
WHERE  d.name = (SELECT name FROM v$database)
"""

# Lightweight connectivity probe run on its own connection each cycle.
Q_PING = "SELECT 1 AS ok FROM dual"

# --- Sessions ---------------------------------------------------------------
# Aggregate session counters. USER vs BACKGROUND is derived from v$session.type
# plus username so a connected OS user without a schema still counts as user.
Q_SESSIONS_COUNTS = """
SELECT COUNT(*)                                            AS total,
       SUM(CASE WHEN type = 'BACKGROUND' THEN 1 ELSE 0 END) AS background,
       SUM(CASE WHEN type <> 'BACKGROUND' THEN 1 ELSE 0 END) AS user_sessions,
       SUM(CASE WHEN status = 'ACTIVE' AND type <> 'BACKGROUND'
                THEN 1 ELSE 0 END)                          AS active,
       SUM(CASE WHEN status = 'INACTIVE' AND type <> 'BACKGROUND'
                THEN 1 ELSE 0 END)                          AS inactive,
       SUM(CASE WHEN blocking_session IS NOT NULL
                THEN 1 ELSE 0 END)                          AS blocked,
       SUM(CASE WHEN status = 'ACTIVE' AND type <> 'BACKGROUND'
                     AND last_call_et >= :long_warn
                THEN 1 ELSE 0 END)                          AS long_running
FROM   v$session
"""

# Session rows for the explorer. Capped in SQL; the API paginates the
# already-collected snapshot so Oracle is never queried per page view.
Q_SESSIONS = """
SELECT sid,
       serial#        AS serial,
       username,
       status,
       type,
       machine,
       program,
       sql_id,
       last_call_et,
       event,
       blocking_session,
       logon_time
FROM   v$session
ORDER  BY last_call_et DESC NULLS LAST
FETCH FIRST 500 ROWS ONLY
"""

# Single-session detail (by SID + SERIAL# supplied as bind params).
Q_SESSION_DETAIL = """
SELECT sid, serial# AS serial, username, status, type, machine, program,
       sql_id, last_call_et, event, blocking_session, blocking_instance,
       logon_time, prev_sql_id, row_wait_obj#
FROM   v$session
WHERE  sid = :sid AND serial# = :serial
"""

# --- Tablespaces -------------------------------------------------------------
# Permanent tablespaces: allocated (datafiles) vs used vs free, with
# autoextend/maxsize information. Temporary tablespaces are handled by
# Q_TEMP_TABLESPACES. DBA_* views require SELECT ANY DICTIONARY or an
# explicit grant; the monitoring user gets explicit grants on the views.
Q_TABLESPACES = """
SELECT ts.tablespace_name,
       ts.status,
       ts.contents,
       ROUND(SUM(df.bytes) / 1073741824, 3)                 AS allocated_gb,
       ROUND(SUM(df.bytes) / 1048576, 1)                    AS allocated_mb,
       ROUND(SUM(df.bytes) / 1048576 -
             NVL((SELECT SUM(fs.bytes)
                   FROM   dba_free_space fs
                   WHERE  fs.tablespace_name = ts.tablespace_name), 0)
             / 1048576, 1)                                  AS used_mb,
       ROUND(NVL((SELECT SUM(fs.bytes)
                   FROM   dba_free_space fs
                   WHERE  fs.tablespace_name = ts.tablespace_name), 0)
             / 1048576, 1)                                  AS free_mb,
       SUM(CASE WHEN df.autoextensible = 'YES' THEN 1 ELSE 0 END)
                                                         AS autoext_count,
       ROUND(SUM(df.maxbytes) / 1073741824, 3)              AS max_gb,
       SUM(df.maxbytes)                                     AS max_bytes,
       SUM(df.bytes)                                        AS allocated_bytes,
       NVL((SELECT SUM(fs.bytes)
             FROM   dba_free_space fs
             WHERE  fs.tablespace_name = ts.tablespace_name), 0)
                                                         AS free_bytes
FROM   dba_tablespaces ts
JOIN   dba_data_files df
  ON   df.tablespace_name = ts.tablespace_name
WHERE  ts.contents = 'PERMANENT'
GROUP  BY ts.tablespace_name, ts.status, ts.contents
ORDER  BY ts.tablespace_name
"""

Q_TEMP_TABLESPACES = """
SELECT ts.tablespace_name,
       ts.status,
       ROUND(SUM(tf.bytes) / 1073741824, 3)                 AS allocated_gb,
       ROUND(SUM(tf.bytes) / 1048576, 1)                    AS allocated_mb,
       ROUND(NVL((SELECT SUM(tfs.free_space)
                   FROM   dba_temp_free_space tfs
                   WHERE  tfs.tablespace_name = ts.tablespace_name), 0)
             / 1048576, 1)                                  AS free_mb
FROM   dba_tablespaces ts
JOIN   dba_temp_files tf
  ON   tf.tablespace_name = ts.tablespace_name
WHERE  ts.contents = 'TEMPORARY'
GROUP  BY ts.tablespace_name, ts.status
ORDER  BY ts.tablespace_name
"""

# --- Resources (Oracle side) -------------------------------------------------
# DB CPU from V$SYS_TIME_MODEL (value is microseconds). We store the raw
# counter and compute utilisation in the collector from successive samples.
Q_SYS_TIME_MODEL = """
SELECT stat_name, value
FROM   v$sys_time_model
WHERE  stat_name IN ('DB CPU', 'background cpu time')
"""

Q_RESOURCE_LIMIT = """
SELECT resource_name, current_utilization, max_utilization, limit_value
FROM   v$resource_limit
WHERE  resource_name IN ('processes', 'sessions')
"""

Q_SGAINFO = """
SELECT name, ROUND(bytes / 1073741824, 3) AS gb, ROUND(bytes / 1048576, 1) AS mb
FROM   v$sgainfo
WHERE  name IN ('Maximum SGA Size', 'Startup overhead', 'Dictionary Cache',
                'Redo Buffers', 'Shared Pool', 'Large Pool', 'Java Pool',
                'Streams Pool', 'SGA Pool', 'Fixed SGA Size', 'Log Buffer')
"""

Q_PGASTAT = """
SELECT name, ROUND(value / 1048576, 1) AS mb
FROM   v$pgastat
WHERE  name IN ('aggregate PGA target parameter', 'aggregate PGA auto target',
                'total PGA allocated', 'total PGA inuse',
                'total freeable PGA allocated', 'over allocation count')
"""

# --- Uptime -------------------------------------------------------------------
Q_UPTIME = """
SELECT startup_time, instance_name, host_name
FROM   v$instance
"""

# --- Invalid objects ------------------------------------------------------------
Q_INVALID_OBJECTS = """
SELECT owner, object_name, object_type, status, last_ddl_time
FROM   dba_objects
WHERE  status = 'INVALID'
  AND  object_type IN ('TABLE','VIEW','PROCEDURE','FUNCTION','PACKAGE',
                       'PACKAGE BODY','TRIGGER','TYPE','TYPE BODY',
                       'SYNONYM','SEQUENCE','INDEX')
ORDER  BY owner, object_type, object_name
FETCH FIRST 2000 ROWS ONLY
"""

# --- Long-running queries --------------------------------------------------------
# Active sessions whose current call has run longer than the warning
# threshold. SQL text is truncated server-side and carries no bind values.
Q_LONG_QUERIES = """
SELECT s.sid, s.serial# AS serial, s.username, s.status, s.type,
       s.sql_id, s.last_call_et, s.event, s.machine, s.program,
       SUBSTR(sq.sql_text, 1, 500) AS sql_text_snippet
FROM   v$session s
LEFT   JOIN v$sql sq
  ON   sq.sql_id = s.sql_id
WHERE  s.status = 'ACTIVE'
  AND  s.type <> 'BACKGROUND'
  AND  s.last_call_et >= :warn_seconds
ORDER  BY s.last_call_et DESC
FETCH FIRST 500 ROWS ONLY
"""
