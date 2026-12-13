from decimal import Decimal

from django.core.exceptions import ValidationError
from django.db import transaction
from django.db.models import Sum
from django.utils import timezone

from .models import Product, StockLevel, StockMovement

INVENTORY_ACCOUNT = "1300"
ADJUSTMENT_EXPENSE_ACCOUNT = "5200"


class StockError(ValidationError):
    pass


def _to_decimal(value):
    return Decimal(str(value or 0))


def get_level(product, warehouse):
    level, _ = StockLevel.objects.get_or_create(
        product=product, warehouse=warehouse, defaults={"quantity": Decimal("0.00")}
    )
    return level


@transaction.atomic
def record_movement(
    *,
    product,
    warehouse,
    movement_type,
    direction,
    quantity,
    reason="",
    unit_cost=None,
    source_type="",
    source_id="",
    source_number="",
    user=None,
):
    """تسجل الحركة وتحدّث الرصيد في معاملة واحدة، وترفض النزول تحت الصفر."""
    quantity = _to_decimal(quantity)
    if quantity <= 0:
        raise StockError("الكمية يجب أن تكون أكبر من صفر.")
    if product.is_service:
        return None
    level = get_level(product, warehouse)
    level = StockLevel.objects.select_for_update().get(pk=level.pk)
    delta = quantity if direction == 1 else -quantity
    new_quantity = level.quantity + delta
    if new_quantity < 0:
        raise StockError(
            f"المخزون غير كافٍ للمنتج «{product.name}» في {warehouse.name}. "
            f"المتاح: {level.quantity}، المطلوب: {quantity}."
        )
    level.quantity = new_quantity
    level.save(update_fields=["quantity", "updated_at"])
    return StockMovement.objects.create(
        product=product,
        warehouse=warehouse,
        movement_type=movement_type,
        direction=direction,
        quantity=quantity,
        unit_cost=unit_cost if unit_cost is not None else product.cost_price,
        reason=reason,
        source_type=source_type,
        source_id=str(source_id or ""),
        source_number=source_number or "",
        created_by=user,
    )


def receive_stock(*, product, warehouse, quantity, unit_cost=None, reason="", source_type="", source_id="", source_number="", user=None):
    return record_movement(
        product=product,
        warehouse=warehouse,
        movement_type=StockMovement.TYPE_RECEIPT,
        direction=1,
        quantity=quantity,
        unit_cost=unit_cost,
        reason=reason or "استلام بضاعة",
        source_type=source_type,
        source_id=source_id,
        source_number=source_number,
        user=user,
    )


def deliver_stock(*, product, warehouse, quantity, reason="", source_type="", source_id="", source_number="", user=None):
    return record_movement(
        product=product,
        warehouse=warehouse,
        movement_type=StockMovement.TYPE_DELIVERY,
        direction=-1,
        quantity=quantity,
        reason=reason or "تسليم بضاعة",
        source_type=source_type,
        source_id=source_id,
        source_number=source_number,
        user=user,
    )


@transaction.atomic
def transfer_stock(*, product, from_warehouse, to_warehouse, quantity, reason="", user=None):
    if from_warehouse.pk == to_warehouse.pk:
        raise StockError("لا يمكن التحويل إلى نفس المستودع.")
    record_movement(
        product=product,
        warehouse=from_warehouse,
        movement_type=StockMovement.TYPE_TRANSFER,
        direction=-1,
        quantity=quantity,
        reason=reason or f"تحويل إلى {to_warehouse.name}",
        user=user,
    )
    record_movement(
        product=product,
        warehouse=to_warehouse,
        movement_type=StockMovement.TYPE_TRANSFER,
        direction=1,
        quantity=quantity,
        reason=reason or f"تحويل من {from_warehouse.name}",
        user=user,
    )


@transaction.atomic
def adjust_stock(*, product, warehouse, direction, quantity, reason, user=None):
    if not reason:
        raise StockError("سبب التسوية مطلوب.")
    movement = record_movement(
        product=product,
        warehouse=warehouse,
        movement_type=StockMovement.TYPE_ADJUSTMENT,
        direction=direction,
        quantity=quantity,
        reason=reason,
        user=user,
    )
    value = _to_decimal(quantity) * product.cost_price
    if value:
        from accounting.services import post_entry

        lines = [
            {"account": ADJUSTMENT_EXPENSE_ACCOUNT, "debit": value, "credit": 0, "description": reason},
            {"account": INVENTORY_ACCOUNT, "debit": 0, "credit": value, "description": reason},
        ]
        if direction == 1:
            lines = [
                {"account": INVENTORY_ACCOUNT, "debit": value, "credit": 0, "description": reason},
                {"account": ADJUSTMENT_EXPENSE_ACCOUNT, "debit": 0, "credit": value, "description": reason},
            ]
        post_entry(
            date=timezone.localdate(),
            description=f"تسوية مخزون: {product.name} - {reason}",
            lines=lines,
            reference_type="stock_adjustment",
            reference_id=movement.pk if movement else "",
            reference_number=f"ADJ-{movement.pk}" if movement else "",
            user=user,
        )
    return movement


def stock_total(product, warehouse=None):
    qs = StockLevel.objects.filter(product=product)
    if warehouse is not None:
        qs = qs.filter(warehouse=warehouse)
    return qs.aggregate(total=Sum("quantity"))["total"] or Decimal("0")


def reserved_quantity(product):
    from sales.models import SalesOrder, SalesOrderLine

    remaining = Decimal("0")
    lines = SalesOrderLine.objects.filter(
        product=product,
        order__status__in=[SalesOrder.STATUS_CONFIRMED, SalesOrder.STATUS_PARTIAL],
    ).select_related("order")
    for line in lines:
        remaining += line.quantity - line.delivered_qty
    return max(remaining, Decimal("0"))


def available_qty(product, warehouse=None):
    """المتاح للبيع = المخزون ناقص الأوامر المؤكدة غير المسلّمة (INV-08)."""
    if product.is_service:
        return None
    return max(stock_total(product, warehouse) - reserved_quantity(product), Decimal("0"))


def low_stock_products():
    products = (
        Product.objects.filter(is_active=True, is_service=False)
        .select_related("category")
        .annotate(stock=Sum("stock_levels__quantity"))
    )
    return [p for p in products if (p.stock or 0) < p.reorder_level]
