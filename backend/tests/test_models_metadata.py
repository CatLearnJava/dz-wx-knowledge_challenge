"""ORM 模型 metadata 烟测：不需要数据库，锁定 8 表/关键类型/约束/索引映射。"""

from __future__ import annotations

from sqlalchemy import BigInteger, Integer, Numeric, String
from sqlalchemy.dialects.postgresql import JSONB

import app.db.models  # noqa: F401  # 导入即把全部模型注册到 Base.metadata
from app.db.base import Base

EXPECTED_TABLES = {
    "users",
    "admin_users",
    "quiz_sessions",
    "answer_records",
    "reports",
    "quiz_tasks",
    "kb_documents",
    "image_generation_logs",
}


def test_all_eight_tables_registered() -> None:
    assert set(Base.metadata.tables.keys()) == EXPECTED_TABLES


def test_users_key_mapping() -> None:
    users = Base.metadata.tables["users"]
    assert isinstance(users.c.id.type, BigInteger)
    assert isinstance(users.c.openid.type, String)
    assert users.c.openid.type.length == 64
    assert users.c.nickname.type.length == 100
    assert isinstance(users.c.total_xp.type, Integer)
    constraint_names = {c.name for c in users.constraints}
    assert "uk_users_openid" in constraint_names
    assert "uk_users_username" in constraint_names
    assert users.c.username.nullable is True
    assert users.c.password_hash.nullable is True
    assert users.c.is_active.nullable is False


def test_admin_users_key_mapping() -> None:
    admin_users = Base.metadata.tables["admin_users"]
    assert isinstance(admin_users.c.id.type, BigInteger)
    assert admin_users.c.username.type.length == 64
    assert admin_users.c.password_hash.type.length == 255
    assert admin_users.c.username.nullable is False
    assert admin_users.c.password_hash.nullable is False
    assert admin_users.c.is_active.nullable is False
    assert "uk_admin_users_username" in {c.name for c in admin_users.constraints}


def test_jsonb_columns_mapped() -> None:
    assert isinstance(
        Base.metadata.tables["quiz_sessions"].c.questions_json.type, JSONB
    )
    assert isinstance(
        Base.metadata.tables["answer_records"].c.records_json.type, JSONB
    )
    assert isinstance(Base.metadata.tables["reports"].c.report_json.type, JSONB)
    assert isinstance(Base.metadata.tables["quiz_tasks"].c.result_json.type, JSONB)


def test_answer_records_accuracy_and_fk() -> None:
    answer_records = Base.metadata.tables["answer_records"]
    accuracy = answer_records.c.accuracy.type
    assert isinstance(accuracy, Numeric)
    assert accuracy.precision == 5
    assert accuracy.scale == 2

    quiz_fk_targets = {
        fk.target_fullname for fk in answer_records.c.quiz_id.foreign_keys
    }
    assert quiz_fk_targets == {"quiz_sessions.quiz_id"}


def test_quiz_session_indexes() -> None:
    quiz_sessions = Base.metadata.tables["quiz_sessions"]
    index_names = {index.name for index in quiz_sessions.indexes}
    assert {
        "idx_quiz_sessions_user_id",
        "idx_quiz_sessions_created_at",
    }.issubset(index_names)


def test_quiz_tasks_idempotency_key_mapping() -> None:
    quiz_tasks = Base.metadata.tables["quiz_tasks"]
    assert isinstance(quiz_tasks.c.idempotency_key.type, String)
    assert quiz_tasks.c.idempotency_key.type.length == 64
    assert quiz_tasks.c.idempotency_key.nullable is True
    constraint_names = {c.name for c in quiz_tasks.constraints}
    assert "uk_quiz_tasks_user_idempotency_key" in constraint_names


def test_status_check_constraints_present() -> None:
    task_checks = {
        c.name
        for c in Base.metadata.tables["quiz_tasks"].constraints
        if c.__class__.__name__ == "CheckConstraint"
    }
    doc_checks = {
        c.name
        for c in Base.metadata.tables["kb_documents"].constraints
        if c.__class__.__name__ == "CheckConstraint"
    }
    assert "ck_quiz_tasks_status" in task_checks
    assert "ck_kb_documents_status" in doc_checks
