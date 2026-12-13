from functools import wraps

from django.contrib import messages
from django.contrib.auth.decorators import login_required
from django.shortcuts import redirect


def any_perm_required(*pairs):
    """يسمح بالوصول إذا تحققت أي صلاحية من الأزواج الممررة، مثل: ('sales','edit'), ('inventory','edit')."""

    def decorator(view_func):
        @wraps(view_func)
        @login_required
        def wrapper(request, *args, **kwargs):
            if not any(request.user.can(module, action) for module, action in pairs):
                messages.error(request, "لا تملك الصلاحية للوصول إلى هذه الصفحة أو تنفيذ هذا الإجراء.")
                return redirect("dashboard")
            return view_func(request, *args, **kwargs)

        return wrapper

    return decorator


def perm_required(module, action):
    """دالة واحدة قابلة لإعادة الاستخدام للتحقق من الصلاحية في كل الوحدات."""

    def decorator(view_func):
        @wraps(view_func)
        @login_required
        def wrapper(request, *args, **kwargs):
            if not request.user.can(module, action):
                messages.error(request, "لا تملك الصلاحية للوصول إلى هذه الصفحة أو تنفيذ هذا الإجراء.")
                return redirect("dashboard")
            return view_func(request, *args, **kwargs)

        return wrapper

    return decorator
