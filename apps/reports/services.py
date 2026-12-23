"""Reporting, Analytics, and Financial Reconciliation service for RUPAARI."""

import csv
import io
import logging
from typing import Any, Dict

from django.db.models import F, Sum
from django.utils import timezone

from apps.inventory.models import Inventory
from apps.orders.models import Order, OrderItem, OrderStatus
from apps.payments.models import Payment, PaymentRecordStatus
from apps.returns.models import ReturnRequest

logger = logging.getLogger(__name__)


def get_dashboard_summary() -> Dict[str, Any]:
    """Generates the back-office dashboard summary metrics."""
    today = timezone.now().date()
    today_orders = Order.objects.filter(created_at__date=today)

    # 1. Today's sales
    confirmed_today = today_orders.filter(
        status__in=[
            OrderStatus.CONFIRMED,
            OrderStatus.PACKED,
            OrderStatus.SHIPPED,
            OrderStatus.DELIVERED,
        ]
    )
    sales_paise = confirmed_today.aggregate(total=Sum("total"))["total"] or 0
    orders_count = confirmed_today.count()
    aov_paise = (sales_paise // orders_count) if orders_count > 0 else 0

    # 2. Operational queues
    to_pack_count = Order.objects.filter(status=OrderStatus.CONFIRMED).count()
    in_transit_count = Order.objects.filter(status=OrderStatus.SHIPPED).count()
    returns_pending_count = ReturnRequest.objects.filter(status="requested").count()

    # 3. Low stock count
    low_stock_count = Inventory.objects.filter(
        on_hand__lte=F("reserved") + F("reorder_level")
    ).count()

    # 4. Payment failures today
    payment_failures_today = Payment.objects.filter(
        created_at__date=today, status=PaymentRecordStatus.FAILED
    ).count()

    # 5. Top 5 selling sarees
    top_items = (
        OrderItem.objects.filter(
            order__status__in=[
                OrderStatus.CONFIRMED,
                OrderStatus.PACKED,
                OrderStatus.SHIPPED,
                OrderStatus.DELIVERED,
            ]
        )
        .values("title_snapshot", "sku")
        .annotate(total_qty=Sum("qty"))
        .order_by("-total_qty")[:5]
    )

    return {
        "today_sales_paise": sales_paise,
        "today_sales_rupees": sales_paise / 100.0,
        "today_orders_count": orders_count,
        "aov_rupees": aov_paise / 100.0,
        "to_pack_count": to_pack_count,
        "in_transit_count": in_transit_count,
        "returns_pending_count": returns_pending_count,
        "low_stock_count": low_stock_count,
        "payment_failures_today": payment_failures_today,
        "top_selling_sarees": list(top_items),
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
