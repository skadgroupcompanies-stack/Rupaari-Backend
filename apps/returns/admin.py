"""Returns admin registration with Unfold styling."""

from django.contrib import admin, messages
from unfold.admin import ModelAdmin

from apps.returns.models import InspectionResult, ReturnRequest, ReturnResolution, StoreCredit
from apps.returns.services import approve_return, inspect_and_restock_return, resolve_return


@admin.register(ReturnRequest)
class ReturnRequestAdmin(ModelAdmin):
    list_display = [
        "order_no",
        "item_sku",
        "type",
        "reason_code",
        "status",
        "inspection_result",
        "resolution",
        "created_at",
    ]
    list_filter = ["type", "status", "inspection_result", "resolution", "created_at"]
    search_fields = ["order__order_no", "item__sku", "reason_code"]
    actions = ["action_approve_return", "action_inspect_accept_restock", "action_issue_refund"]

    def order_no(self, obj):
        return obj.order.order_no

    order_no.short_description = "Order"

    def item_sku(self, obj):
        return obj.item.sku

    item_sku.short_description = "Item SKU"

    @admin.action(description="Approve selected returns for reverse pickup")
    def action_approve_return(self, request, queryset):
        count = 0
        for ret in queryset:
            if ret.status == "requested":
                approve_return(ret, actor=request.user)
                count += 1
        self.message_user(request, f"Approved {count} return request(s).", messages.SUCCESS)

    @admin.action(description="Inspection ACCEPTED -> Restock saree to warehouse inventory")
    def action_inspect_accept_restock(self, request, queryset):
        count = 0
        for ret in queryset:
            if ret.status in ("approved", "in_transit", "received", "requested"):
                staff_label = request.user.phone or request.user.email or str(request.user.id)
                inspect_and_restock_return(
                    return_obj=ret,
                    result=InspectionResult.ACCEPTED,
                    notes=f"Inspected & accepted by {staff_label}",
                    actor=request.user,
                )
                count += 1
        self.message_user(
            request, f"Inspected and restocked {count} saree(s) to inventory.", messages.SUCCESS
        )

    @admin.action(description="Resolve Return -> Issue Gateway Refund to Customer")
    def action_issue_refund(self, request, queryset):
        count = 0
        for ret in queryset:
            if ret.status == "inspected" and ret.inspection_result == InspectionResult.ACCEPTED:
                resolve_return(
                    return_obj=ret, resolution=ReturnResolution.REFUND_ORIGINAL, actor=request.user
                )
                count += 1
        self.message_user(request, f"Processed {count} refund resolution(s).", messages.SUCCESS)


@admin.register(StoreCredit)
class StoreCreditAdmin(ModelAdmin):
    list_display = [
        "user",
        "balance_display",
        "amount_display",
        "bonus_percentage",
        "expires_at",
        "created_at",
    ]
    search_fields = ["user__phone"]
    readonly_fields = [f.name for f in StoreCredit._meta.fields]

    def balance_display(self, obj):
        if not obj or obj.balance is None:
            return "—"
        return f"₹{obj.balance / 100:,.2f}"

    balance_display.short_description = "Available Balance"

    def amount_display(self, obj):
        if not obj or obj.amount is None:
            return "—"
        return f"₹{obj.amount / 100:,.2f}"

    amount_display.short_description = "Original Credit"

    def has_add_permission(self, request):
        return False
