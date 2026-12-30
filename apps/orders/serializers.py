"""Serializers for Orders, OrderItems, OrderEvents, and Tracking."""

from rest_framework import serializers

from apps.orders.models import Order, OrderEvent, OrderItem
from apps.returns.serializers import ReturnRequestDetailSerializer


class OrderItemSerializer(serializers.ModelSerializer):
    unit_price_in_rupees = serializers.SerializerMethodField()
    product_slug = serializers.CharField(source="variant.product.slug", read_only=True)
    color_name = serializers.CharField(source="variant.color_name", read_only=True)
    size = serializers.CharField(source="variant.size", read_only=True)
    stock_model = serializers.CharField(source="variant.product.stock_model", read_only=True)

    class Meta:
        model = OrderItem
        fields = [
            "id",
            "variant",
            "title_snapshot",
            "sku",
            "qty",
            "unit_price",
            "unit_price_in_rupees",
            "product_slug",
            "color_name",
            "size",
            "stock_model",
            "image_snapshot",
            "gift_wrap",
            "gift_message",
        ]

    def get_unit_price_in_rupees(self, obj):
        return obj.unit_price / 100.0


class OrderEventSerializer(serializers.ModelSerializer):
    class Meta:
        model = OrderEvent
        fields = [
            "id",
            "type",
            "from_status",
            "to_status",
            "actor_type",
            "actor",
            "payload",
            "created_at",
        ]


class OrderListSerializer(serializers.ModelSerializer):
    total_in_rupees = serializers.FloatField(read_only=True)
    item_count = serializers.IntegerField(source="items.count", read_only=True)

    class Meta:
        model = Order
        fields = [
            "id",
            "order_no",
            "status",
            "payment_status",
            "fulfilment_status",
            "total",
            "total_in_rupees",
            "item_count",
            "placed_at",
            "created_at",
        ]


class OrderDetailSerializer(serializers.ModelSerializer):
    items = OrderItemSerializer(many=True, read_only=True)
    events = OrderEventSerializer(many=True, read_only=True)
    returns = ReturnRequestDetailSerializer(many=True, read_only=True)
    total_in_rupees = serializers.FloatField(read_only=True)
    invoice_number = serializers.SerializerMethodField()

    class Meta:
        model = Order
        fields = [
            "id",
            "order_no",
            "status",
            "payment_status",
            "fulfilment_status",
            "subtotal",
            "discount",
            "shipping",
            "cod_fee",
            "tax",
            "total",
            "total_in_rupees",
            "shipping_address",
            "billing_address",
            "gift_wrap",
            "notes",
            "cancelled_at",
            "cancellation_reason",
            "placed_at",
            "created_at",
            "items",
            "events",
            "returns",
            "invoice_number",
        ]

    def get_invoice_number(self, obj):
        return obj.invoice.invoice_number if hasattr(obj, "invoice") else None
