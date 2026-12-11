"""IT-DB-01: DDL applies; constraint violations are rejected; cascades work."""

import pytest
from sqlalchemy import text
from sqlalchemy.exc import IntegrityError

from app.db.base import init_schema, make_engine


@pytest.fixture
def engine(tmp_path):
    e = make_engine(f"sqlite:///{tmp_path / 't.sqlite3'}")
    init_schema(e)
    return e


def test_seven_tables(engine):
    with engine.connect() as c:
        names = {r[0] for r in c.execute(text("select name from sqlite_master where type='table'"))}
    assert {"users", "reference_routines", "analysis_sessions", "metric_scores", "feedback",
            "joint_stats", "session_warnings"} <= names


def _seed(c):
    c.execute(text("insert into users(display_name,is_guest) values ('g',1)"))
    c.execute(text("insert into reference_routines(slug,title,style,difficulty,duration_s,ingest_status) "
                   "values ('r1','R','pop','beginner',3,'ready')"))
    c.execute(text("insert into analysis_sessions(id,user_id,routine_id,difficulty,scoring_version) "
                   "values ('00000000-0000-4000-8000-000000000000',1,1,'pro','v1')"))


@pytest.mark.parametrize("bad_sql", [
    "insert into users(display_name,is_guest,email) values ('x',1,'a@b.c')",          # guest with email
    "insert into metric_scores(session_id,metric,score,weight) values ('00000000-0000-4000-8000-000000000000','posture',120,1)",
    "update analysis_sessions set status='failed'",                                     # failed without code
    "update analysis_sessions set status='done'",                                       # done without 100%/finished
    "insert into joint_stats values ('00000000-0000-4000-8000-000000000000','left_elbow',5,3,0,0)",  # max<mean
])
def test_constraints_reject(engine, bad_sql):
    with engine.begin() as c:
        _seed(c)
    with pytest.raises(IntegrityError):
        with engine.begin() as c:
            c.execute(text(bad_sql))


def test_cascade_and_restrict(engine):
    with engine.begin() as c:
        _seed(c)
        c.execute(text("insert into metric_scores(session_id,metric,score,weight) values "
                       "('00000000-0000-4000-8000-000000000000','overall',50,NULL)"))
    with pytest.raises(IntegrityError):
        with engine.begin() as c:
            c.execute(text("delete from reference_routines where id=1"))
    with engine.begin() as c:
        c.execute(text("delete from analysis_sessions"))
        assert c.execute(text("select count(*) from metric_scores")).scalar() == 0
