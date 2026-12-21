"""ApiResponse 通用响应模型单测"""

import pytest
from pydantic import ValidationError

from app.common.response import ApiResponse


def test_defaults():
    resp = ApiResponse()
    assert resp.code == 0
    assert resp.message == "ok"
    assert resp.data is None


def test_json_keys_contract():
    payload = ApiResponse().model_dump()
    assert list(payload.keys()) == ["code", "message", "data"]
    assert set(payload.keys()) == {"code", "message", "data"}


def test_success_default():
    resp = ApiResponse.success()
    assert resp.model_dump() == {"code": 0, "message": "ok", "data": None}


def test_success_with_data_and_message():
    resp = ApiResponse.success(data={"quiz_id": "q_1"}, message="created")
    assert resp.code == 0
    assert resp.message == "created"
    assert resp.data == {"quiz_id": "q_1"}


def test_error():
    resp = ApiResponse.error(code=40001, message="参数错误")
    assert resp.code == 40001
    assert resp.message == "参数错误"
    assert resp.data is None


def test_extra_fields_ignored():
    resp = ApiResponse(code=1, message="x", data=None, unknown="ignored")
    assert not hasattr(resp, "unknown")
    assert set(resp.model_dump().keys()) == {"code", "message", "data"}


def test_code_type_validated():
    with pytest.raises(ValidationError):
        ApiResponse(code="not-an-int")


def test_generic_data_validated_and_serialized():
    resp = ApiResponse[dict[str, int]].success(data={"count": 1})
    assert resp.model_dump() == {"code": 0, "message": "ok", "data": {"count": 1}}

    with pytest.raises(ValidationError):
        ApiResponse[dict[str, int]](data={"count": "not-an-int"})
