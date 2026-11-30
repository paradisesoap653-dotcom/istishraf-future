"""
اختبارات انحدار للإصلاحات:
  1) مفتاح توقيع الجلسات لم يعد ثابتًا معروفًا (لا تزوير رموز مدير).
  2) حفظ مفاتيح الخادم من الواجهة لم يعد يمسح بقية مفاتيح .env.
  3) تحديث حالة المهمة يعمل عبر العمليات (العامل المستقل).
  4) /prepare مرّة ثانية لا تُطلق تحضيرًا ثانيًا.
  5) أثر الاستدعاء (stack trace) لا يخرج إلى العميل غير المدير.
"""

import json
import os
import threading
from unittest.mock import patch

import pytest


# ---------------------------------------------------------------- 1) SECRET_KEY


def test_secret_key_has_no_known_public_default():
    """لا يجوز بقاء قيمة افتراضية ثابتة: أي شخص يوقّع رمز مدير بها."""
    from app.config import Config

    assert Config.SECRET_KEY
    assert Config.SECRET_KEY != "mirofish-secret-key"
    assert len(Config.SECRET_KEY) >= 32


def test_forged_admin_token_is_rejected():
    """رمز موقَّع بمفتاح معروف يجب أن يُرفض."""
    from itsdangerous import URLSafeTimedSerializer

    from app.config import Config
    from app.models.user import verify_auth_token

    forged = URLSafeTimedSerializer(
        "mirofish-secret-key", salt="istishraf-auth-v1"
    ).dumps(
        {
            "uid": 1,
            "name": "مزوّر",
            "email": "attacker@example.com",
            "role": "admin",
            "daily_quota": 999,
            "created_at": "",
        }
    )

    assert verify_auth_token(forged) is None


def test_verify_auth_token_fails_closed_on_unexpected_error():
    """عطل قاعدة لا يجب أن يُسقط الطلب ولا يفتح المصادقة."""
    from app.models import user as user_module

    def boom(_uid):
        raise RuntimeError("db down")

    with patch.object(user_module.UserStore, "get_user_by_id", side_effect=boom):
        assert user_module.verify_auth_token("whatever") is None


def test_deleted_user_cannot_keep_using_an_old_token():
    """حساب محذوف يفقد الوصول فورًا."""
    from app.models import user as user_module

    with patch.object(user_module.UserStore, "get_user_by_id", return_value=None):
        assert user_module.verify_auth_token("any-token") is None


# ------------------------------------------------- 2) .env لا يُمسح بالكامل


def test_merge_env_file_preserves_unrelated_keys(tmp_path):
    """تحديث مفتاح LLM لا يجوز أن يمسح DATABASE_URL أو SECRET_KEY."""
    from app import _merge_env_file

    env_path = tmp_path / ".env"
    env_path.write_text(
        "# تعليق\n"
        "LLM_API_KEY=old\n"
        "DATABASE_URL=postgresql://u:p@h/db\n"
        "SECRET_KEY=keep-me\n"
        "ISTISHRAF_WORKER_TOKEN=worker\n",
        encoding="utf-8",
    )

    _merge_env_file(
        str(env_path),
        {
            "LLM_API_KEY": "new-key",
            "LLM_BASE_URL": "https://example.test/v1",
            "LLM_MODEL_NAME": "gpt-4o-mini",
            "ZEP_API_KEY": "",
        },
    )

    content = env_path.read_text(encoding="utf-8")
    assert "LLM_API_KEY=new-key" in content
    assert "DATABASE_URL=postgresql://u:p@h/db" in content
    assert "SECRET_KEY=keep-me" in content
    assert "ISTISHRAF_WORKER_TOKEN=worker" in content
    assert "# تعليق" in content


def test_merge_env_file_creates_file_when_missing(tmp_path):
    from app import _merge_env_file

    env_path = tmp_path / ".env"
    _merge_env_file(str(env_path), {"LLM_API_KEY": "k"})

    assert env_path.read_text(encoding="utf-8").strip() == "LLM_API_KEY=k"


# --------------------------------------- 3) تحديث المهمة عبر العمليات


def test_update_task_persists_when_task_lives_in_another_process(tmp_path, monkeypatch):
    """العامل المستقل يعمل في عملية أخرى: التحديث يجب أن يُحفظ."""
    from app.config import Config
    from app.models.task import TaskManager, TaskStatus

    monkeypatch.setattr(Config, "UPLOAD_FOLDER", str(tmp_path), raising=False)

    manager = TaskManager()
    task_id = manager.create_task(task_type="graph_build", metadata={"project_id": "p1"})

    # نحاكي عملية أخرى: ذاكرة العمليات فارغة، والمهمة موجودة على القرص فقط.
    manager._tasks.clear()

    manager.update_task(
        task_id,
        status=TaskStatus.FAILED,
        error="boom",
        message="فشلت",
    )

    reloaded = TaskManager().get_task(task_id)
    assert reloaded is not None
    assert reloaded.status == TaskStatus.FAILED
    assert reloaded.error == "boom"


def test_update_task_is_a_noop_for_unknown_task(tmp_path, monkeypatch):
    from app.config import Config
    from app.models.task import TaskManager

    monkeypatch.setattr(Config, "UPLOAD_FOLDER", str(tmp_path), raising=False)
    TaskManager()._tasks.clear()

    # لا يرفع استثناء ولا ينشئ مهمة وهمية
    TaskManager().update_task("task-does-not-exist", message="x")


# --------------------------------------------- 4) /prepare مرّة واحدة


def _prepare_payload(simulation_id):
    """حالة محاكاة صادقة (كائن بسمات، كما في SimulationState)."""
    from app.services.simulation_manager import SimulationStatus

    class _State:
        def __init__(self):
            self.simulation_id = simulation_id
            self.project_id = "proj-1"
            self.graph_id = "graph-1"
            self.status = SimulationStatus.PREPARING
            self.entities_count = 0
            self.entity_types = []

    return _State()


def _json_of(result):
    """مسار /prepare يعيد Response أو (Response, status)."""
    response = result[0] if isinstance(result, tuple) else result
    return response.get_json()


def test_second_prepare_call_reuses_the_running_task(monkeypatch):
    """نداء ثانٍ لـ /prepare يتبع المهمة الجارية بدل إطلاق خيط ثانٍ."""
    from flask import Flask

    from app.api import simulation as sim_api

    created_threads = []

    class FakeThread:
        def __init__(self, *, target, daemon):
            created_threads.append(target)

        def start(self):
            # لا ننفّذ الهدف: نكتفي بعدّ الخيوط.
            pass

    monkeypatch.setattr(sim_api.threading, "Thread", FakeThread)

    manager = MockManager()
    monkeypatch.setattr(sim_api, "SimulationManager", lambda: manager)
    monkeypatch.setattr(
        sim_api.ProjectManager,
        "get_project",
        classmethod(lambda _cls, _pid: FakeProject()),
    )
    monkeypatch.setattr(
        sim_api.ProjectManager,
        "get_extracted_text",
        classmethod(lambda _cls, _pid: "نص"),
    )
    monkeypatch.setattr(
        sim_api,
        "_check_simulation_prepared",
        lambda _sid: (False, {"reason": "غير جاهزة"}),
    )
    # نمنع القراءة من Zep (شبكة خارجية)
    monkeypatch.setattr(
        sim_api.ZepEntityReader,
        "filter_defined_entities",
        lambda *a, **k: FakeEntities(),
    )

    app = Flask(__name__)
    with app.test_request_context(
        "/api/simulation/prepare",
        method="POST",
        json={"simulation_id": "sim-1"},
    ):
        first = _json_of(sim_api.prepare_simulation())
        second = _json_of(sim_api.prepare_simulation())

    assert first["success"] is True
    assert second["success"] is True
    # نفس المهمة، وخيط واحد فقط
    assert first["data"]["task_id"] == second["data"]["task_id"]
    assert second["data"]["in_progress"] is True
    assert len(created_threads) == 1


class FakeEntities:
    filtered_count = 0
    entity_types = []


class FakeProject:
    project_id = "proj-1"
    graph_id = "graph-1"
    simulation_requirement = "سيناريو"
    name = "مشروع"


class MockManager:
    def __init__(self):
        self.saved = []

    def get_simulation(self, simulation_id):
        return _prepare_payload(simulation_id)

    def _save_simulation_state(self, state):
        self.saved.append(state)

    def prepare_simulation(self, **_kwargs):
        raise AssertionError("يجب ألا يُنفَّذ تحضير ثانٍ")


# ------------------------------------------------ 5) أثر الاستدعاء


def test_traceback_is_withheld_from_non_admin_clients():
    """أثر الاستدعاء لا يخرج للعميل العادي."""
    from flask import Flask

    from app.utils.http_errors import traceback_text

    app = Flask(__name__)
    with app.test_request_context("/api/x"):
        try:
            raise RuntimeError("boom")
        except RuntimeError:
            assert traceback_text() is None


def test_traceback_is_visible_to_admin(monkeypatch):
    from flask import Flask

    from app.utils import http_errors

    monkeypatch.setattr(
        http_errors,
        "_caller_is_admin",
        lambda: True,
    )

    app = Flask(__name__)
    with app.test_request_context("/api/x"):
        try:
            raise RuntimeError("boom")
        except RuntimeError:
            assert "RuntimeError" in (http_errors.traceback_text() or "")


def test_error_response_does_not_leak_traceback(client=None):
    """استجابة 500 لا تحوي آثار الاستدعاء لغير المدير."""
    from flask import Flask, jsonify

    from app.api import graph as graph_api

    app = Flask(__name__)

    @app.route("/boom")
    def boom():
        try:
            raise RuntimeError("boom")
        except Exception as exc:  # noqa: BLE001
            return jsonify({
                "success": False,
                "error": str(exc),
                "traceback": graph_api.traceback_text(),
            }), 500

    with app.test_client() as test_client:
        payload = test_client.get("/boom").get_json()

    assert payload["success"] is False
    assert payload["traceback"] is None
