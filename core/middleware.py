import time

from django.conf import settings
from django.contrib import messages
from django.contrib.auth import logout
from django.shortcuts import redirect


class IdleTimeoutMiddleware:
    """ينهي الجلسة بعد 30 دقيقة من عدم النشاط (متطلب غير وظيفي للنواة)."""

    def __init__(self, get_response):
        self.get_response = get_response

    def __call__(self, request):
        user = getattr(request, "user", None)
        if user is not None and user.is_authenticated:
            now = time.time()
            last = request.session.get("_last_activity")
            if last and now - float(last) > settings.SESSION_COOKIE_AGE:
                logout(request)
                messages.info(request, "انتهت الجلسة لعدم النشاط. الرجاء تسجيل الدخول من جديد.")
                return redirect(settings.LOGIN_URL)
            request.session["_last_activity"] = now
        return self.get_response(request)
