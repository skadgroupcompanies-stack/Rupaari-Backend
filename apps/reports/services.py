"""Reporting, Analytics, and Financial Reconciliation service for RUPAARI."""

import csv
import io
import logging
from datetime import date, timedelta
from typing import Any, Dict

from django.db.models import F, Sum
from django.utils import timezone

from apps.inventory.models import Inventory
from apps.orders.models import Order, OrderItem, OrderStatus, PaymentStatus
from apps.payments.models import Payment, PaymentRecordStatus
from apps.returns.models import ReturnRequest, ReturnStatus

logger = logging.getLogger(__name__)


def get_dashboard_summary() -> Dict[str, Any]:
    """Generates the back-office dashboard summary metrics."""
    today = timezone.now().date()

    # 1. Today's sales (local date in IST)
    today_local = timezone.localdate()
    live_statuses = [
        OrderStatus.CONFIRMED,
        OrderStatus.PACKED,
        OrderStatus.SHIPPED,
        OrderStatus.OUT_FOR_DELIVERY,
        OrderStatus.DELIVERED,
        OrderStatus.CLOSED,
        OrderStatus.RETURN_REQUESTED,
        OrderStatus.RETURN_APPROVED,
        OrderStatus.RETURN_REJECTED,
    ]
    confirmed_today = Order.objects.filter(
        created_at__date=today_local,
        status__in=live_statuses,
    )
    sales_paise = confirmed_today.aggregate(total=Sum("total"))["total"] or 0
    orders_count = confirmed_today.count()
    aov_paise = (sales_paise // orders_count) if orders_count > 0 else 0

    # 2. Operational queues
    to_pack_count = Order.objects.filter(status=OrderStatus.CONFIRMED).count()
    in_transit_count = Order.objects.filter(
        status__in=[OrderStatus.SHIPPED, OrderStatus.OUT_FOR_DELIVERY]
    ).count()
    returns_pending_count = ReturnRequest.objects.exclude(
        status__in=[ReturnStatus.RESOLVED, ReturnStatus.REJECTED]
    ).count()

    # 3. Low stock count
    low_stock_count = Inventory.objects.filter(
        on_hand__lte=F("reserved") + F("reorder_level")
    ).count()

    # 4. Payment failures today & 30d cancelled & messages/consultations
    payment_failures_today = Payment.objects.filter(
        created_at__date=today, status=PaymentRecordStatus.FAILED
    ).count()
    cancelled_30d_count = Order.objects.filter(
        status=OrderStatus.CANCELLED,
        created_at__date__gte=today_local - timedelta(days=29),
    ).count()

    from apps.catalog.models import Product, ProductStatus
    from apps.consultations.models import ConsultationBooking, ConsultationStatus
    from apps.notifications.models import ContactMessage, ContactStatus

    draft_products_count = Product.objects.filter(status=ProductStatus.DRAFT).count()
    new_messages_count = ContactMessage.objects.filter(status=ContactStatus.NEW).count()
    pending_consultations_count = ConsultationBooking.objects.filter(
        status=ConsultationStatus.PENDING
    ).count()

    # 5. Top 5 selling products by revenue & last 30 days series
    top_items = list(
        OrderItem.objects.filter(order__status__in=live_statuses)
        .values("title_snapshot", "sku")
        .annotate(total_qty=Sum("qty"), total_rev=Sum(F("unit_price") * F("qty")))
        .order_by("-total_rev", "-total_qty")[:5]
    )
    range_report = get_date_range_report(today_local - timedelta(days=29), today_local)

    return {
        "today_sales_paise": sales_paise,
        "today_sales_rupees": sales_paise / 100.0,
        "today_orders_count": orders_count,
        "aov_rupees": aov_paise / 100.0,
        "to_pack_count": to_pack_count,
        "in_transit_count": in_transit_count,
        "returns_pending_count": returns_pending_count,
        "low_stock_count": low_stock_count,
        "cancelled_30d_count": cancelled_30d_count,
        "draft_products_count": draft_products_count,
        "new_messages_count": new_messages_count,
        "pending_consultations_count": pending_consultations_count,
        "payment_failures_today": payment_failures_today,
        "top_selling_sarees": top_items,
        "sales_30d": range_report["daily"],
        "total_30d_paise": range_report["revenue_paise"],
        "generated_at": timezone.now().isoformat(),
    }


def generate_gst_monthly_summary(year: int, month: int) -> Dict[str, Any]:
    """Computes GST taxable value and tax splits for chartered accountant filing."""
    orders = Order.objects.filter(
        created_at__year=year,
        created_at__month=month,
        status__in=[
            OrderStatus.CONFIRMED,
            OrderStatus.PACKED,
            OrderStatus.SHIPPED,
            OrderStatus.DELIVERED,
            OrderStatus.CLOSED,
        ],
    )

    totals = orders.aggregate(
        subtotal=Sum("subtotal"),
        tax=Sum("tax"),
        shipping=Sum("shipping"),
        net_total=Sum("total"),
    )

    return {
        "period": f"{year}-{month:02d}",
        "order_count": orders.count(),
        "taxable_sales_paise": totals["subtotal"] or 0,
        "taxable_sales_rupees": (totals["subtotal"] or 0) / 100.0,
        "total_gst_paise": totals["tax"] or 0,
        "total_gst_rupees": (totals["tax"] or 0) / 100.0,
        "gross_sales_rupees": (totals["net_total"] or 0) / 100.0,
    }


def export_sales_csv(start_date, end_date) -> str:
    """Exports orders in date range as a downloadable CSV string."""
    output = io.StringIO()
    writer = csv.writer(output)
    writer.writerow(
        [
            "Order Number",
            "Placed At",
            "Status",
            "Payment Status",
            "Customer Phone",
            "City",
            "State",
            "Subtotal (₹)",
            "Discount (₹)",
            "Shipping (₹)",
            "GST (₹)",
            "Total (₹)",
        ]
    )

    orders = Order.objects.filter(created_at__date__gte=start_date, created_at__date__lte=end_date)
    for ord in orders:
        addr = ord.shipping_address or {}
        writer.writerow(
            [
                ord.order_no,
                ord.placed_at.strftime("%Y-%m-%d %H:%M") if ord.placed_at else "",
                ord.status,
                ord.payment_status,
                ord.guest_phone or (ord.user.phone if ord.user and ord.user.phone else ""),
                addr.get("city", ""),
                addr.get("state", ""),
                ord.subtotal / 100.0,
                ord.discount / 100.0,
                ord.shipping / 100.0,
                ord.tax / 100.0,
                ord.total / 100.0,
            ]
        )

    return output.getvalue()


def get_date_range_report(start_date: date, end_date: date) -> Dict[str, Any]:
    """Computes full sales, GST, collection, state/city, COD, and return reports for [start_date, end_date]."""
    live_statuses = [
        OrderStatus.CONFIRMED,
        OrderStatus.PACKED,
        OrderStatus.SHIPPED,
        OrderStatus.OUT_FOR_DELIVERY,
        OrderStatus.DELIVERED,
        OrderStatus.CLOSED,
        OrderStatus.RETURN_REQUESTED,
        OrderStatus.RETURN_APPROVED,
        OrderStatus.RETURN_REJECTED,
    ]
    in_range = Order.objects.filter(
        created_at__date__gte=start_date, created_at__date__lte=end_date
    ).prefetch_related("items__variant__product__collections")
    live_orders = [o for o in in_range if o.status in live_statuses]
    cancelled_count = sum(1 for o in in_range if o.status == OrderStatus.CANCELLED)

    revenue_paise = sum(o.total for o in live_orders)
    orders_count = len(live_orders)
    aov_paise = (revenue_paise // orders_count) if orders_count else 0
    units_sold = sum(sum(it.qty for it in o.items.all()) for o in live_orders)

    # Daily bucketed trend
    total_days = min((end_date - start_date).days + 1, 366)
    daily_map: Dict[str, Dict[str, Any]] = {}
    for i in range(total_days):
        d = start_date + timedelta(days=i)
        key = d.isoformat()
        daily_map[key] = {
            "date": key,
            "label": d.strftime("%d %b"),
            "orders": 0,
            "units": 0,
            "sales_paise": 0,
            "sales_rupees": 0.0,
        }
    for o in live_orders:
        k = timezone.localtime(o.placed_at or o.created_at).date().isoformat()
        if k in daily_map:
            daily_map[k]["orders"] += 1
            daily_map[k]["units"] += sum(it.qty for it in o.items.all())
            daily_map[k]["sales_paise"] += o.total
            daily_map[k]["sales_rupees"] = daily_map[k]["sales_paise"] / 100.0

    # Breakdowns
    by_collection: Dict[str, int] = {}
    by_state: Dict[str, int] = {}
    by_city: Dict[str, int] = {}
    for o in live_orders:
        addr = o.shipping_address or {}
        state = str(addr.get("state") or "Unknown").strip() or "Unknown"
        city = str(addr.get("city") or "Unknown").strip() or "Unknown"
        by_state[state] = by_state.get(state, 0) + o.total
        by_city[f"{city}, {state}"] = by_city.get(f"{city}, {state}", 0) + o.total
        for it in o.items.all():
            line_total = it.unit_price * it.qty
            cols = list(it.variant.product.collections.all()) if it.variant_id else []
            col_name = (
                cols[0].title
                if cols
                else (
                    "Kurtis"
                    if it.variant_id and it.variant.product.product_type == "kurti"
                    else "Sarees"
                )
            )
            by_collection[col_name] = by_collection.get(col_name, 0) + line_total

    # Returns & refunds in period
    returns_qs = ReturnRequest.objects.filter(
        created_at__date__gte=start_date, created_at__date__lte=end_date
    ).select_related("item")
    reason_counts: Dict[str, int] = {}
    refunded_paise = 0
    for ret in returns_qs:
        reason_counts[ret.reason_code] = reason_counts.get(ret.reason_code, 0) + 1
        if ret.status == ReturnStatus.RESOLVED:
            refunded_paise += ret.item.unit_price * ret.item.qty

    # Real GST summary from Order.tax & Order.subtotal
    tax_paise = sum(o.tax for o in live_orders)
    taxable_paise = sum(max(0, o.total - o.tax) for o in live_orders)

    # COD breakdown
    cod_orders = [
        o
        for o in live_orders
        if o.payment_status in (PaymentStatus.COD_PENDING, PaymentStatus.COD_COLLECTED)
    ]
    cod_collected_paise = sum(
        o.total
        for o in cod_orders
        if o.payment_status == PaymentStatus.COD_COLLECTED
        or o.status in (OrderStatus.DELIVERED, OrderStatus.CLOSED)
    )
    cod_pending_paise = sum(
        o.total
        for o in cod_orders
        if o.payment_status != PaymentStatus.COD_COLLECTED
        and o.status not in (OrderStatus.DELIVERED, OrderStatus.CLOSED)
    )

    def _top(d: Dict[str, int], limit: int = 12, rupees: bool = True):
        items = sorted(d.items(), key=lambda kv: kv[1], reverse=True)[:limit]
        return [{"label": k, "value": (v / 100.0 if rupees else v)} for k, v in items]

    return {
        "from": start_date.isoformat(),
        "to": end_date.isoformat(),
        "revenue_paise": revenue_paise,
        "revenue_rupees": revenue_paise / 100.0,
        "orders_count": orders_count,
        "cancelled_count": cancelled_count,
        "aov_rupees": aov_paise / 100.0,
        "units_sold": units_sold,
        "refunded_paise": refunded_paise,
        "refunded_rupees": refunded_paise / 100.0,
        "returns_count": returns_qs.count(),
        "daily": list(daily_map.values()),
        "by_collection": _top(by_collection),
        "by_state": _top(by_state),
        "top_cities": _top(by_city, limit=8),
        "return_reasons": _top(reason_counts, rupees=False),
        "gst": {
            "taxable_rupees": taxable_paise / 100.0,
            "tax_rupees": tax_paise / 100.0,
        },
        "cod": {
            "count": len(cod_orders),
            "collected_rupees": cod_collected_paise / 100.0,
            "pending_rupees": cod_pending_paise / 100.0,
        },
    }
