"""
أخطاء HTTP: أثر الاستدعاء لا يخرج إلى العميل إلا للمدير.

كانت كل استجابة 500 تُعيد ``traceback.format_exc()`` كاملًا في JSON، فيصل إلى
المتصفح مسارات الخادم الداخلية وسطور الكود وأسماء الوحدات — تسريب معلومات
يعطي المهاجم خريطة للتطبيق. القاعدة الآن:

  - المدير (أو وضع التطوير ``FLASK_DEBUG=1``) يرى الأثر كاملًا، لأنه يحتاجه
    لتشخيص أعطال من الهاتف.
  - بقية المستخدمين لا يرون شيئًا، ويبقى الأثر كاملًا في سجلّ الخادم.

الأثر لا يضيع: يُسجَّل في السجلّ بدل إرساله.
"""

from __future__ import annotations

import traceback
from typing import Optional

from ..config import Config
from .logger import get_logger

logger = get_logger('mirofish.http')


def _caller_is_admin() -> bool:
    """هل صاحب الطلب مدير؟ (قراءة مصادقة داخل سياق الطلب)."""
    try:
        from flask import has_request_context

        if not has_request_context():
            return False

        from ..models.user import get_current_user

        user = get_current_user()
        return bool(user and user.get('role') == 'admin')
    except Exception:  # noqa: BLE001 - أي عطل هنا = لا نكشف الأثر
        return False


def traceback_text() -> Optional[str]:
    """أثر الاستدعاء الحالي: للمدير/التطوير فقط، وإلا يُسجَّل ويُخفى."""
    try:
        detail = traceback.format_exc()
    except Exception:  # pragma: no cover
        return None

    if not detail or detail.strip() in ('NoneType: None', ''):
        return None

    if Config.DEBUG or _caller_is_admin():
        return detail

    # الخادم يبقي الأثر كاملًا في سجلّه؛ العميل لا يحصل على شيء.
    logger.error('HTTP 500 (trace withheld from client):\n%s', detail)
    return None
