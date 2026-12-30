"""Serializers for returns and exchanges."""

from rest_framework import serializers

from apps.returns.models import ReturnRequest, ReturnType, StoreCredit


class ReturnRequestCreateSerializer(serializers.Serializer):
    item_id = serializers.UUIDField()
    type = serializers.ChoiceField(choices=ReturnType.choices, default=ReturnType.RETURN)
    desired_size = serializers.CharField(
        max_length=16, required=False, allow_blank=True, default=""
    )
    reason_code = serializers.CharField(max_length=64)
    notes = serializers.CharField(required=False, allow_blank=True)
    photos = serializers.ListField(child=serializers.CharField(), required=False, default=list)


class ReturnRequestDetailSerializer(serializers.ModelSerializer):
    order_no = serializers.CharField(source="order.order_no", read_only=True)
    item_title = serializers.CharField(source="item.title_snapshot", read_only=True)
    item_sku = serializers.CharField(source="item.sku", read_only=True)

    class Meta:
        model = ReturnRequest
        fields = [
            "id",
            "order",
            "order_no",
            "item",
            "item_title",
            "item_sku",
            "type",
            "desired_size",
            "reason_code",
            "notes",
            "photos",
            "status",
            "inspection_result",
            "inspection_notes",
            "inspected_at",
            "resolution",
            "created_at",
            "updated_at",
            "resolved_at",
        ]


class StoreCreditSerializer(serializers.ModelSerializer):
    class Meta:
        model = StoreCredit
        fields = ["id", "amount", "balance", "bonus_percentage", "expires_at", "created_at"]
