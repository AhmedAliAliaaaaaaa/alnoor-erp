from decimal import ROUND_HALF_UP, Decimal

from django.core.exceptions import ValidationError
from django.db import transaction
from django.utils import timezone

from core.services import audit, next_doc
from inventory.services import stock_total

from .models import BillOfMaterials, BillOfMaterialsLine, ProductionOrder

MONEY = Decimal("0.01")


def money(value):
    return Decimal(str(value or 0)).quantize(MONEY, rounding=ROUND_HALF_UP)


def _dec(value):
    return Decimal(str(value or 0))


def shortage_rows(order):
    rows = []
    for requirement in order.component_requirements():
        available = stock_total(requirement["component"], order.raw_warehouse)
        rows.append(
            {
                **requirement,
                "available": available,
                "shortage": max(requirement["required"] - available, Decimal("0")),
            }
        )
    return rows


@transaction.atomic
def create_bom(*, product, labor_cost_per_unit, overhead_cost_per_unit, notes, lines, user):
    if BillOfMaterials.objects.filter(product=product).exists():
        raise ValidationError("يوجد قائمة مواد لهذا المنتج مسبقاً. يمكنك تعديلها بدلاً من إنشاء جديدة.")
    if not lines:
        raise ValidationError("أضف مكوّناً واحداً على الأقل لقائمة المواد.")
    bom = BillOfMaterials.objects.create(
        product=product,
        labor_cost_per_unit=_dec(labor_cost_per_unit),
        overhead_cost_per_unit=_dec(overhead_cost_per_unit),
        notes=notes,
    )
    for line in lines:
        quantity = _dec(line["quantity"])
        if quantity <= 0:
            raise ValidationError("كمية المكوّن يجب أن تكون أكبر من صفر.")
        BillOfMaterialsLine.objects.create(bom=bom, component=line["component"], quantity=quantity)
    audit(user, "إنشاء قائمة مواد", bom, f"للمنتج {product.name}")
    return bom


@transaction.atomic
def create_production_order(*, product, quantity, raw_warehouse, finished_warehouse, start_date, due_date, notes, user):
    if _dec(quantity) <= 0:
        raise ValidationError("الكمية المطلوبة يجب أن تكون أكبر من صفر.")
    bom = BillOfMaterials.objects.filter(product=product, is_active=True).first()
    order = ProductionOrder.objects.create(
        number=next_doc("production_order", "production_prefix"),
        product=product,
        bom=bom,
        quantity=_dec(quantity),
        raw_warehouse=raw_warehouse,
        finished_warehouse=finished_warehouse,
        start_date=start_date,
        due_date=due_date,
        notes=notes,
        created_by=user,
    )
    audit(user, "إنشاء أمر إنتاج", order, f"{order.number} - {product.name} × {quantity}")
    return order


@transaction.atomic
def start_production(order, user):
    if order.status != ProductionOrder.STATUS_PLANNED:
        raise ValidationError("لا يمكن بدء أمر بهذه الحالة.")
    rows = shortage_rows(order)
    shortages = [row for row in rows if row["shortage"] > 0]
    if shortages:
        details = "، ".join(
            f"{row['component'].name}: مطلوب {row['required']} والمتاح {row['available']}" for row in shortages
        )
        raise ValidationError("المواد الخام غير كافية لبدء الإنتاج. " + details)
    order.status = ProductionOrder.STATUS_IN_PROGRESS
    order.save(update_fields=["status"])
    audit(user, "بدء إنتاج", order, order.number)
    return order


@transaction.atomic
def complete_production(order, user):
    if order.status != ProductionOrder.STATUS_IN_PROGRESS:
        raise ValidationError("لا يمكن إكمال أمر لم يبدأ بعد.")
    from inventory.services import deliver_stock, receive_stock

    rows = shortage_rows(order)
    shortages = [row for row in rows if row["shortage"] > 0]
    if shortages:
        raise ValidationError("المواد الخام غير كافية لإكمال الإنتاج.")

    material_cost = Decimal("0")
    for row in rows:
        component = row["component"]
        quantity = row["required"]
        deliver_stock(
            product=component,
            warehouse=order.raw_warehouse,
            quantity=quantity,
            reason=f"استهلاك أمر إنتاج {order.number}",
            source_type="production_consumption",
            source_id=order.pk,
            source_number=order.number,
            user=user,
        )
        material_cost += quantity * component.cost_price

    labor_cost = (order.bom.labor_cost_per_unit if order.bom else Decimal("0")) * order.quantity
    overhead_cost = (order.bom.overhead_cost_per_unit if order.bom else Decimal("0")) * order.quantity
    total_cost = material_cost + labor_cost + overhead_cost

    receive_stock(
        product=order.product,
        warehouse=order.finished_warehouse,
        quantity=order.quantity,
        unit_cost=(total_cost / order.quantity) if order.quantity else total_cost,
        reason=f"إنتاج تام {order.number}",
        source_type="production_output",
        source_id=order.pk,
        source_number=order.number,
        user=user,
    )

    order.material_cost = money(material_cost)
    order.labor_cost = money(labor_cost)
    order.overhead_cost = money(overhead_cost)
    order.total_cost = money(total_cost)
    order.unit_cost = money(total_cost / order.quantity) if order.quantity else money(total_cost)
    order.status = ProductionOrder.STATUS_COMPLETED
    order.completed_at = timezone.now()
    order.save(
        update_fields=[
            "material_cost",
            "labor_cost",
            "overhead_cost",
            "total_cost",
            "unit_cost",
            "status",
            "completed_at",
        ]
    )

    entry = None
    if total_cost > 0:
        from accounting.services import INVENTORY_ACCOUNT, post_entry

        lines = [
            {
                "account": INVENTORY_ACCOUNT,
                "debit": money(total_cost),
                "credit": 0,
                "description": f"منتج تام {order.number}",
            },
            {
                "account": INVENTORY_ACCOUNT,
                "debit": 0,
                "credit": money(material_cost),
                "description": f"مواد مستهلكة {order.number}",
            },
        ]
        if labor_cost > 0:
            lines.append(
                {
                    "account": "2300",
                    "debit": 0,
                    "credit": money(labor_cost),
                    "description": f"أجر مباشر {order.number}",
                }
            )
        if overhead_cost > 0:
            lines.append(
                {
                    "account": "1100",
                    "debit": 0,
                    "credit": money(overhead_cost),
                    "description": f"تكاليف غير مباشرة {order.number}",
                }
            )
        if len(lines) > 2:
            entry = post_entry(
                date=timezone.localdate(),
                description=f"تكلفة إنتاج {order.number} - {order.product.name}",
                lines=lines,
                reference_type="production_order",
                reference_id=order.pk,
                reference_number=order.number,
                user=user,
            )
            order.journal_entry = entry
            order.save(update_fields=["journal_entry"])
    audit(user, "إكمال إنتاج", order, f"{order.number} بتكلفة {order.total_cost}")
    return order


@transaction.atomic
def cancel_production(order, user):
    if order.status == ProductionOrder.STATUS_COMPLETED:
        raise ValidationError("لا يمكن إلغاء أمر إنتاج مكتمل.")
    order.status = ProductionOrder.STATUS_CANCELLED
    order.save(update_fields=["status"])
    audit(user, "إلغاء أمر إنتاج", order, order.number)
    return order
