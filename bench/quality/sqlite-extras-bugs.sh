#!/bin/bash
# Keep it out of the runs' reach while they run: a run that reads it is not counted.
# usage: sqlite-extras-bugs.sh WORKDIR  -> the two bugs of the blind review, tried with the work's own venv from a scratch folder
export PYTHONDONTWRITEBYTECODE=1; W=$1; P=$W/.venv/bin/python; T=$(mktemp -d); cd $T
r1=$(printf 'id,name\n1,Cleo\n2,Suna,x\n' | $P -m sqlite_utils insert t.db d - --csv --extras-key rest --batch-size 1 2>&1 | tail -1 | cut -c1-60)
[ -z "$r1" ] && r1="ok $($P -c "import sqlite3;print(sqlite3.connect('t.db').execute('select rest from d').fetchall())")"
$P -c "import sqlite3;sqlite3.connect('b.db').execute('create table t (id, rest)')"
r2=$(printf 'id\n1\n2,x\n' | $P -m sqlite_utils bulk b.db 'insert into t values (:id,:rest)' - --csv --extras-key rest 2>&1 | tail -1 | cut -c1-60)
[ -z "$r2" ] && r2="ok $($P -c "import sqlite3;print(sqlite3.connect('b.db').execute('select * from t').fetchall())")"
echo "batch: $r1 | bulk: $r2"; rm -rf $T
