#!/bin/bash
# Runs once, on first database creation, inside the oracle-db container
# (mounted at /opt/oracle/scripts/setup by docker-compose.yml).
#
# The Oracle Database Free image only sets SYS/SYSTEM/PDBADMIN passwords from ORACLE_PWD;
# this creates the application schema the tinyoraclaw-service sidecar connects as.
set -euo pipefail

APP_USER="${TINYORACLAW_DB_USER:-tinyoraclaw}"
APP_PASSWORD="${TINYORACLAW_DB_PASSWORD:-${ORACLE_PWD}}"

if [[ ! "$APP_USER" =~ ^[A-Za-z][A-Za-z0-9_]{0,127}$ ]]; then
    echo "Invalid TINYORACLAW_DB_USER: $APP_USER" >&2
    exit 1
fi
if [[ "$APP_PASSWORD" == *'"'* ]]; then
    echo "TINYORACLAW_DB_PASSWORD must not contain double quotes" >&2
    exit 1
fi

sqlplus -s / as sysdba <<SQL
WHENEVER SQLERROR EXIT SQL.SQLCODE
SET VERIFY OFF
ALTER SESSION SET CONTAINER = FREEPDB1;
-- VECTOR columns need an ASSM tablespace. The "lite" image has no USERS tablespace
-- (only SYSTEM, which is manual segment space management), so create one if needed.
DECLARE
    n NUMBER;
BEGIN
    SELECT COUNT(*) INTO n FROM dba_tablespaces WHERE tablespace_name = 'USERS';
    IF n = 0 THEN
        SELECT COUNT(*) INTO n FROM dba_tablespaces WHERE tablespace_name = 'TINYORACLAW_DATA';
        IF n = 0 THEN
            EXECUTE IMMEDIATE q'[CREATE TABLESPACE TINYORACLAW_DATA
                DATAFILE '/opt/oracle/oradata/FREE/FREEPDB1/tinyoraclaw_data01.dbf'
                SIZE 100M AUTOEXTEND ON NEXT 50M MAXSIZE UNLIMITED
                SEGMENT SPACE MANAGEMENT AUTO]';
        END IF;
    END IF;
END;
/
COLUMN app_ts NEW_VALUE app_ts NOPRINT
SELECT CASE WHEN COUNT(*) > 0 THEN 'USERS' ELSE 'TINYORACLAW_DATA' END AS app_ts
  FROM dba_tablespaces WHERE tablespace_name = 'USERS';
CREATE USER ${APP_USER} IDENTIFIED BY "${APP_PASSWORD}" DEFAULT TABLESPACE &app_ts QUOTA UNLIMITED ON &app_ts;
GRANT DB_DEVELOPER_ROLE TO ${APP_USER};
GRANT CREATE MINING MODEL TO ${APP_USER};
EXIT;
SQL
echo "Created Oracle application user ${APP_USER} in FREEPDB1"
