import secrets

from django.contrib import messages
from django.contrib.auth import authenticate, login, logout
from django.contrib.auth.decorators import login_required
from django.core.paginator import Paginator
from django.db.models import Count, Q
from django.shortcuts import get_object_or_404, redirect, render
from django.utils import timezone

from .forms import (
    CompanySettingsForm,
    LoginForm,
    RoleForm,
    StyledPasswordChangeForm,
    UserForm,
)
from .models import ACTIONS, MODULES, AuditLog, CompanySettings, Role, User
from .permissions import perm_required
from .services import audit


def login_view(request):
    if request.user.is_authenticated:
        return redirect("dashboard")
    form = LoginForm(request.POST or None)
    if request.method == "POST" and form.is_valid():
        username = form.cleaned_data["username"].strip()
        password = form.cleaned_data["password"]
        candidate = User.objects.filter(username__iexact=username).first()
        if candidate and candidate.is_locked:
            messages.error(request, "هذا الحساب مقفل بعد محاولات دخول خاطئة. راجع مدير النظام.")
        elif candidate and not candidate.is_active:
            messages.error(request, "هذا الحساب موقوف. راجع مدير النظام.")
        else:
            user = authenticate(request, username=candidate.username if candidate else username, password=password)
            if user is not None:
                user.failed_login_attempts = 0
                user.save(update_fields=["failed_login_attempts"])
                login(request, user)
                request.session["_last_activity"] = timezone.now().timestamp()
                audit(user, "تسجيل دخول", details="دخول ناجح إلى النظام", request=request)
                messages.success(request, f"مرحباً {user.display_name}.")
                next_url = request.GET.get("next")
                if next_url and next_url.startswith("/"):
                    return redirect(next_url)
                return redirect("dashboard")
            if candidate and not candidate.is_superuser:
                candidate.failed_login_attempts += 1
                if candidate.failed_login_attempts >= 5:
                    candidate.is_locked = True
                    candidate.save(update_fields=["failed_login_attempts", "is_locked"])
                    audit(candidate, "قفل حساب", details="5 محاولات دخول فاشلة", request=request)
                    messages.error(request, "تم قفل الحساب بعد 5 محاولات خاطئة. راجع مدير النظام.")
                else:
                    candidate.save(update_fields=["failed_login_attempts"])
                    remaining = 5 - candidate.failed_login_attempts
                    messages.error(request, f"اسم المستخدم أو كلمة المرور غير صحيحة. المحاولات المتبقية: {remaining}.")
            else:
                messages.error(request, "اسم المستخدم أو كلمة المرور غير صحيحة.")
    return render(request, "login.html", {"form": form})


def logout_view(request):
    if request.user.is_authenticated:
        audit(request.user, "تسجيل خروج", request=request)
    logout(request)
    messages.info(request, "تم تسجيل الخروج بنجاح.")
    return redirect("core:login")


@login_required
def password_change(request):
    form = StyledPasswordChangeForm(request.user, request.POST or None)
    if request.method == "POST" and form.is_valid():
        form.save()
        audit(request.user, "تغيير كلمة المرور", request=request)
        messages.success(request, "تم تغيير كلمة المرور بنجاح.")
        return redirect("dashboard")
    return render(request, "core/password_change.html", {"form": form})


@perm_required("core", "view")
def user_list(request):
    qs = User.objects.select_related("role").order_by("-is_superuser", "first_name", "username")
    q = request.GET.get("q", "").strip()
    role_id = request.GET.get("role", "")
    if q:
        qs = qs.filter(
            Q(username__icontains=q)
            | Q(first_name__icontains=q)
            | Q(last_name__icontains=q)
            | Q(email__icontains=q)
        )
    if role_id:
        qs = qs.filter(role_id=role_id)
    page = Paginator(qs, 20).get_page(request.GET.get("page"))
    return render(
        request,
        "core/user_list.html",
        {"page_obj": page, "q": q, "roles": Role.objects.all(), "role_id": role_id},
    )


@perm_required("core", "create")
def user_create(request):
    form = UserForm(request.POST or None)
    if request.method == "POST" and form.is_valid():
        user = form.save()
        audit(request.user, "إنشاء مستخدم", user, f"إنشاء المستخدم {user.username}", request)
        messages.success(request, "تم إنشاء المستخدم بنجاح.")
        return redirect("core:user_list")
    return render(request, "core/user_form.html", {"form": form, "title": "إضافة مستخدم"})


@perm_required("core", "edit")
def user_edit(request, pk):
    user = get_object_or_404(User, pk=pk)
    form = UserForm(request.POST or None, instance=user)
    if request.method == "POST" and form.is_valid():
        obj = form.save()
        audit(request.user, "تعديل مستخدم", obj, f"تعديل المستخدم {obj.username}", request)
        messages.success(request, "تم تحديث بيانات المستخدم.")
        return redirect("core:user_list")
    return render(
        request,
        "core/user_form.html",
        {"form": form, "title": f"تعديل المستخدم {user.username}", "object": user},
    )


@perm_required("core", "edit")
def user_reset_password(request, pk):
    if request.method != "POST":
        return redirect("core:user_list")
    user = get_object_or_404(User, pk=pk)
    new_password = "Erp@ " + secrets.token_urlsafe(6)
    new_password = new_password.replace(" ", "")
    user.set_password(new_password)
    user.is_locked = False
    user.failed_login_attempts = 0
    user.save()
    audit(request.user, "إعادة تعيين كلمة مرور", user, f"إعادة تعيين كلمة مرور {user.username}", request)
    messages.success(request, f"تمت إعادة تعيين كلمة مرور {user.username} إلى: {new_password}")
    return redirect("core:user_list")


@perm_required("core", "edit")
def user_toggle(request, pk):
    if request.method != "POST":
        return redirect("core:user_list")
    user = get_object_or_404(User, pk=pk)
    if user.is_superuser:
        messages.error(request, "لا يمكن إيقاف حساب مدير النظام الأعلى.")
        return redirect("core:user_list")
    user.is_active = not user.is_active
    if user.is_active:
        user.is_locked = False
        user.failed_login_attempts = 0
    user.save()
    audit(request.user, "تغيير حالة مستخدم", user, f"الحالة الجديدة: {user.is_active}", request)
    messages.success(request, "تم تحديث حالة المستخدم. لا يتم حذف المستخدمين أبداً.")
    return redirect("core:user_list")


@perm_required("core", "view")
def role_list(request):
    roles = Role.objects.annotate(
        permission_count=Count("permissions", filter=Q(permissions__allowed=True), distinct=True),
        user_count=Count("users", distinct=True),
    )
    return render(request, "core/role_list.html", {"roles": roles})


@perm_required("core", "create")
def role_create(request):
    form = RoleForm(request.POST or None)
    if request.method == "POST" and form.is_valid():
        role = form.save()
        role.set_permissions(set())
        audit(request.user, "إنشاء دور", role, f"إنشاء الدور {role.name}", request)
        messages.success(request, "تم إنشاء الدور. حدّد الصلاحيات الآن.")
        return redirect("core:role_edit", pk=role.pk)
    return render(
        request,
        "core/role_form.html",
        {"form": form, "title": "إضافة دور", "modules": MODULES, "actions": ACTIONS},
    )


@perm_required("core", "edit")
def role_edit(request, pk):
    role = get_object_or_404(Role, pk=pk)
    form = RoleForm(request.POST or None, instance=role)
    if request.method == "POST" and form.is_valid():
        role = form.save()
        allowed = set(request.POST.getlist("perm"))
        role.set_permissions(allowed)
        audit(request.user, "تعديل صلاحيات دور", role, f"تعديل الدور {role.name}", request)
        messages.success(request, "تم حفظ الدور والصلاحيات.")
        return redirect("core:role_list")
    allowed = {f"{m}.{a}" for m, a in role.permissions.filter(allowed=True).values_list("module", "action")}
    matrix = []
    for module, module_label in MODULES:
        row = {"key": module, "label": module_label, "cells": []}
        for action, action_label in ACTIONS:
            row["cells"].append(
                {"code": f"{module}.{action}", "label": action_label, "checked": f"{module}.{action}" in allowed}
            )
        matrix.append(row)
    return render(
        request,
        "core/role_form.html",
        {
            "form": form,
            "role": role,
            "title": f"تعديل الدور: {role.name}",
            "matrix": matrix,
            "actions": ACTIONS,
        },
    )


@perm_required("core", "edit")
def settings_view(request):
    company = CompanySettings.get()
    form = CompanySettingsForm(request.POST or None, instance=company)
    if request.method == "POST" and form.is_valid():
        form.save()
        audit(request.user, "تعديل إعدادات الشركة", company, request=request)
        messages.success(request, "تم حفظ إعدادات الشركة.")
        return redirect("core:settings")
    return render(request, "core/settings.html", {"form": form})


@perm_required("core", "view")
def audit_log(request):
    qs = AuditLog.objects.select_related("user").all()
    q = request.GET.get("q", "").strip()
    action = request.GET.get("action", "")
    if q:
        qs = qs.filter(Q(details__icontains=q) | Q(user__username__icontains=q))
    if action:
        qs = qs.filter(action=action)
    actions = AuditLog.objects.values_list("action", flat=True).distinct().order_by("action")
    page = Paginator(qs, 30).get_page(request.GET.get("page"))
    return render(
        request,
        "core/audit_list.html",
        {"page_obj": page, "q": q, "action": action, "actions": actions},
    )
