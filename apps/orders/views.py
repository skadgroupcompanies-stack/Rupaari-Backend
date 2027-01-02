"""Views for Customer Orders, History, Cancellation, and Tracking."""

from django.http import HttpResponse
from django.shortcuts import get_object_or_404
from rest_framework import permissions, status
from rest_framework.decorators import api_view, permission_classes
from rest_framework.response import Response

from apps.orders.models import Order, OrderStatus
from apps.orders.serializers import OrderDetailSerializer, OrderListSerializer
from apps.orders.services import transition_order_status


@api_view(["GET"])
@permission_classes([permissions.IsAuthenticated])
def order_list_view(request):
    """GET /api/v1/orders
    Lists authenticated customer orders with prefetching.
    """
    orders = (
        Order.objects.filter(user=request.user)
        .prefetch_related("items__variant__product", "returns__item", "events")
        .order_by("-created_at")
    )
    if request.query_params.get("expand") == "1":
        # full order cards (items, address, totals) for the storefront's My orders
        return Response(OrderDetailSerializer(orders, many=True).data)
    return Response(OrderListSerializer(orders, many=True).data)


@api_view(["GET"])
@permission_classes([permissions.IsAuthenticated])
def order_detail_view(request, order_id):
    """GET /api/v1/orders/{id}
    Retrieves order detail with full timeline and item snapshots (IsOwner protected).
    """
    order = get_object_or_404(Order, id=order_id, user=request.user)
    return Response(OrderDetailSerializer(order).data)


@api_view(["POST"])
@permission_classes([permissions.IsAuthenticated])
def order_cancel_view(request, order_id):
    """POST /api/v1/orders/{id}/cancel
    Allows customer cancellation prior to packing.
    """
    order = get_object_or_404(Order, id=order_id, user=request.user)
    reason = request.data.get("reason", "Cancelled by customer")

    # If already packed, only staff can cancel
    if order.status not in (OrderStatus.DRAFT, OrderStatus.PENDING_PAYMENT, OrderStatus.CONFIRMED):
        return Response(
            {
                "code": "cannot_cancel",
                "message": f"Order cannot be cancelled in '{order.get_status_display()}' state. Please contact customer care.",
                "details": None,
            },
            status=status.HTTP_400_BAD_REQUEST,
        )

    transition_order_status(
        order=order,
        to_status=OrderStatus.CANCELLED,
        actor_type="customer",
        actor=request.user.phone or request.user.email or str(request.user.id),
        payload={"reason": reason},
    )
    return Response({"status": "cancelled", "order_no": order.order_no})


@api_view(["GET"])
@permission_classes([permissions.IsAuthenticated])
def order_invoice_view(request, order_id):
    """GET /api/v1/orders/{id}/invoice
    Returns a print-ready GST tax invoice HTML document.
    """
    from django.utils import timezone as dj_tz
    from django.utils.html import escape

    from apps.core.models import SiteSettings

    order = get_object_or_404(
        Order.objects.prefetch_related("items__variant"),
        id=order_id,
        user=request.user,
    )
    invoice = getattr(order, "invoice", None)
    if not invoice:
        from apps.orders.services import generate_invoice_for_order

        invoice = generate_invoice_for_order(order)

    def fmt_inr(paise: int) -> str:
        return f"&#8377;{round(paise / 100):,}"

    addr = order.shipping_address or {}
    customer_name = escape(str(addr.get("name") or (order.user.full_name if order.user else "")))
    customer_phone = escape(
        str(
            addr.get("phone")
            or order.guest_phone
            or (order.user.phone if order.user and order.user.phone else "")
        )
    )
    customer_email = escape(
        str(order.guest_email or (order.user.email if order.user and order.user.email else ""))
    )
    addr_lines = [
        escape(str(addr.get("line1") or "")),
        escape(str(addr.get("line2") or "")),
        f"{escape(str(addr.get('city') or ''))}, {escape(str(addr.get('state') or ''))} {escape(str(addr.get('pincode') or ''))}".strip(
            ", "
        ),
        escape(str(addr.get("country") or "India")),
    ]
    addr_html = "<br>".join(line for line in addr_lines if line)

    items = list(order.items.all())
    units = sum(it.qty for it in items)
    rows_html = "".join(
        f"""
        <tr>
          <td>
            <b>{escape(it.title_snapshot)}</b><br>
            <span class="muted">{escape(it.variant.color_name if it.variant else "")}{f" &middot; Size {escape(it.variant.size)}" if it.variant and it.variant.size else ""}{f" &middot; SKU {escape(it.sku)}" if it.sku else ""}</span>
          </td>
          <td class="r">{it.qty}</td>
          <td class="r">{fmt_inr(it.unit_price)}</td>
          <td class="r">{fmt_inr(it.unit_price * it.qty)}</td>
        </tr>
        """
        for it in items
    )

    placed_dt = dj_tz.localtime(order.placed_at or order.created_at).strftime("%d %b %Y")
    issued_dt = dj_tz.localtime(invoice.issued_at).strftime("%d %b %Y")
    pay_label = "Cash on delivery" if order.payment_status.startswith("cod") else "Online payment"
    gst_paise = order.tax if order.tax > 0 else round(order.total * 5 / 105)
    site_cfg = SiteSettings.get_solo()
    contact_line = " &middot; ".join(
        escape(x) for x in (site_cfg.support_phone, site_cfg.support_email) if x
    )

    discount_row = (
        f'<tr><td>Discount</td><td class="r">&minus;{fmt_inr(order.discount)}</td></tr>'
        if order.discount > 0
        else ""
    )
    cod_row = (
        f'<tr><td>COD handling fee</td><td class="r">{fmt_inr(order.cod_fee)}</td></tr>'
        if order.cod_fee > 0
        else ""
    )
    gift_html = (
        f'<p class="small"><b>Gift note:</b> {escape(order.notes or "Gift wrap requested")}</p>'
        if order.gift_wrap
        else ""
    )

    html_content = f"""<!doctype html>
<html lang="en">
<head>
  <meta charset="utf-8">
  <title>Tax Invoice {escape(invoice.invoice_number)}</title>
  <style>
    *{{box-sizing:border-box}}
    body{{font:14px/1.55 system-ui,-apple-system,"Segoe UI",sans-serif;color:#1c1a1a;margin:0;background:#efe9de;-webkit-print-color-adjust:exact;print-color-adjust:exact}}
    .sheet{{max-width:780px;margin:24px auto;padding:44px 48px 40px;background:#fffdf9;border-top:6px solid #680f1a;box-shadow:0 10px 40px rgba(28,26,26,.12)}}
    .doc-head{{display:flex;justify-content:space-between;align-items:flex-start;gap:24px}}
    .logo-fb{{font:500 28px Georgia,"Times New Roman",serif;letter-spacing:.28em;color:#680f1a}}
    .doc-title{{text-align:right}}
    .doc-title h1{{margin:0 0 6px;font:600 12px system-ui,sans-serif;letter-spacing:.24em;text-transform:uppercase;color:#680f1a}}
    .doc-title p{{margin:0;font-size:13px;color:#6f6560}}.doc-title b{{color:#1c1a1a}}
    .rule{{height:2px;margin:22px 0 26px;background:linear-gradient(90deg,#c9a24d,#c9a24d 40%,rgba(201,162,77,.15))}}
    h2{{margin:0 0 8px;font:600 11px system-ui,sans-serif;letter-spacing:.2em;text-transform:uppercase;color:#a07f2f}}
    p{{margin:0}}
    .cols{{display:grid;grid-template-columns:1fr 1fr;gap:32px;margin-bottom:28px}}
    .cols p{{font-size:14px}}
    table{{width:100%;border-collapse:collapse}}
    .items{{margin-bottom:6px}}
    .items th{{background:#680f1a;color:#f7f1e7;font:600 11px system-ui,sans-serif;letter-spacing:.16em;text-transform:uppercase;padding:11px 12px;text-align:left}}
    .items td{{padding:14px 12px;border-bottom:1px solid #e8dfd0;vertical-align:top}}
    .items tbody tr:nth-child(even) td{{background:#faf5ec}}
    td.r,th.r{{text-align:right}}
    .sum{{width:290px;margin:14px 0 0 auto}}
    .sum td{{padding:7px 12px;font-size:14px}}
    .sum .grand td{{border-top:2px solid #680f1a;padding-top:12px;font:600 18px system-ui,sans-serif;color:#680f1a}}
    .muted{{color:#6f6560}}.small{{font-size:12.5px;margin-top:18px}}
    .doc-foot{{margin-top:34px;padding-top:16px;border-top:1px solid #e8dfd0;text-align:center;font-size:12.5px;color:#6f6560}}
    .doc-foot b{{color:#680f1a;font:500 15px Georgia,serif;letter-spacing:.04em}}
    @media print{{body{{background:#fff}}.sheet{{margin:0;box-shadow:none;max-width:none}}}}
  </style>
</head>
<body>
  <main class="sheet">
    <header class="doc-head">
      <div class="logo-fb">RUPAARI</div>
      <div class="doc-title">
        <h1>Tax Invoice</h1>
        <p>Invoice no. <b>{escape(invoice.invoice_number)}</b></p>
        <p>Issued <b>{issued_dt}</b></p>
      </div>
    </header>
    <div class="rule"></div>
    <section class="cols">
      <div>
        <h2>Billed to</h2>
        <p><b>{customer_name}</b><br>{addr_html}{f"<br>{customer_phone}" if customer_phone else ""}{f"<br>{customer_email}" if customer_email else ""}</p>
      </div>
      <div>
        <h2>Order details</h2>
        <p>Order <b>{escape(order.order_no)}</b><br>Placed {placed_dt}<br>Payment {escape(pay_label)}<br>{units} item{"" if units == 1 else "s"}</p>
      </div>
    </section>
    <table class="items">
      <thead><tr><th>Item</th><th class="r">Qty</th><th class="r">Price</th><th class="r">Amount</th></tr></thead>
      <tbody>{rows_html}</tbody>
    </table>
    <table class="sum">
      <tr><td>Subtotal</td><td class="r">{fmt_inr(order.subtotal)}</td></tr>
      {discount_row}
      <tr><td>Shipping</td><td class="r">{fmt_inr(order.shipping) if order.shipping > 0 else "Free"}</td></tr>
      {cod_row}
      <tr class="grand"><td>Total</td><td class="r">{fmt_inr(order.total)}</td></tr>
    </table>
    <p class="muted small">Includes GST: {fmt_inr(gst_paise)} (Fiscal Year {escape(invoice.financial_year)}).</p>
    {gift_html}
    <footer class="doc-foot"><b>Thank you for choosing RUPAARI.</b><br>{contact_line or "Rediscover Yourself"}</footer>
  </main>
</body>
</html>"""
    return HttpResponse(html_content, content_type="text/html")


def _normalize_phone_digits(value: str) -> str:
    return "".join(ch for ch in (value or "") if ch.isdigit())


@api_view(["GET"])
@permission_classes([permissions.AllowAny])
def order_track_view(request):
    """GET /api/v1/orders/track?order_no=&phone_or_email=
    Allows guest tracking without password login (exact phone/email match required).
    """
    order_no = request.query_params.get("order_no", "").strip()
    identifier = request.query_params.get("phone_or_email", "").strip()

    if not order_no or not identifier:
        return Response(
            {
                "code": "missing_params",
                "message": "order_no and phone_or_email query parameters are required.",
                "details": None,
            },
            status=status.HTTP_400_BAD_REQUEST,
        )

    order = (
        Order.objects.filter(order_no=order_no)
        .prefetch_related("items__variant__product", "returns__item", "events", "shipments")
        .first()
    )

    if not order:
        return Response(
            {"code": "not_found", "message": "Order not found.", "details": None},
            status=status.HTTP_404_NOT_FOUND,
        )

    # Verify exact phone match (last 10 digits, min 10 digits required) or exact email match
    id_digits = _normalize_phone_digits(identifier)
    order_phones = [
        order.guest_phone or "",
        (order.user.phone or "") if order.user else "",
        (order.shipping_address or {}).get("phone", ""),
    ]
    matches_phone = False
    if len(id_digits) >= 10:
        id_last10 = id_digits[-10:]
        for ph in order_phones:
            ph_digits = _normalize_phone_digits(ph)
            if len(ph_digits) >= 10 and ph_digits[-10:] == id_last10:
                matches_phone = True
                break

    matches_email = (
        (order.guest_email and identifier.lower() == order.guest_email.lower())
        or (order.user and order.user.email and identifier.lower() == order.user.email.lower())
        or (
            order.shipping_address
            and identifier.lower() == (order.shipping_address.get("email") or "").lower()
        )
    )

    if not (matches_phone or matches_email):
        return Response(
            {
                "code": "unauthorized",
                "message": "Verification failed for this order number.",
                "details": None,
            },
            status=status.HTTP_403_FORBIDDEN,
        )

    return Response(OrderDetailSerializer(order).data)
