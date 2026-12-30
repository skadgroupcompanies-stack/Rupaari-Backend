"""Customer profile, addresses, wishlist, and DPDP views."""

import uuid

from django.shortcuts import get_object_or_404
from rest_framework import status, viewsets
from rest_framework.decorators import api_view, permission_classes
from rest_framework.permissions import IsAuthenticated
from rest_framework.response import Response

from apps.catalog.models import Product
from apps.customers.models import Address, ConsentRecord, Wishlist
from apps.customers.serializers import (
    AddressSerializer,
    CustomerProfileSerializer,
    DeletionRequestSerializer,
    WishlistSerializer,
)
from apps.customers.services import export_customer_data, request_dpdp_deletion


def _find_product(ref: str) -> Product:
    try:
        uid = uuid.UUID(str(ref))
        return get_object_or_404(Product, id=uid)
    except ValueError:
        return get_object_or_404(Product, slug=ref)


@api_view(["GET", "PATCH"])
@permission_classes([IsAuthenticated])
def me_profile_view(request):
    """GET /api/v1/me and PATCH /api/v1/me"""
    user = request.user
    if request.method == "PATCH":
        prev_consent = user.marketing_consent
        serializer = CustomerProfileSerializer(user, data=request.data, partial=True)
        serializer.is_valid(raise_exception=True)
        serializer.save()
        if user.marketing_consent != prev_consent:
            ConsentRecord.objects.create(
                user=user,
                purpose="marketing_email",
                granted=user.marketing_consent,
                source="account_profile",
            )
        return Response(serializer.data)

    serializer = CustomerProfileSerializer(user)
    return Response(serializer.data)


class AddressViewSet(viewsets.ModelViewSet):
    """CRUD viewset for customer addresses with owner-level isolation."""

    serializer_class = AddressSerializer
    permission_classes = [IsAuthenticated]

    def get_queryset(self):
        if getattr(self, "swagger_fake_view", False):
            return Address.objects.none()
        return Address.objects.filter(user=self.request.user)

    def perform_create(self, serializer):
        # If this is the user's first address, default it to true
        is_first = not Address.objects.filter(user=self.request.user).exists()
        is_default = serializer.validated_data.get("is_default", False) or is_first
        serializer.save(user=self.request.user, is_default=is_default)


@api_view(["GET", "POST"])
@permission_classes([IsAuthenticated])
def wishlist_list_add_view(request):
    """GET /api/v1/me/wishlist (list) and POST /api/v1/me/wishlist (add)"""
    if request.method == "POST":
        product_ref = (
            request.data.get("product_id")
            or request.data.get("product_slug")
            or request.data.get("product")
        )
        if not product_ref:
            return Response(
                {"code": "invalid_input", "message": "product_id is required.", "details": None},
                status=status.HTTP_400_BAD_REQUEST,
            )
        product = _find_product(str(product_ref))
        item, created = Wishlist.objects.get_or_create(user=request.user, product=product)
        return Response(
            WishlistSerializer(item).data,
            status=status.HTTP_201_CREATED if created else status.HTTP_200_OK,
        )

    items = Wishlist.objects.filter(user=request.user).select_related("product")
    return Response(WishlistSerializer(items, many=True).data)


@api_view(["DELETE"])
@permission_classes([IsAuthenticated])
def wishlist_remove_view(request, product_ref):
    """DELETE /api/v1/me/wishlist/{product_id_or_slug}"""
    try:
        uid = uuid.UUID(str(product_ref))
        deleted_count, _ = Wishlist.objects.filter(user=request.user, product_id=uid).delete()
    except ValueError:
        deleted_count, _ = Wishlist.objects.filter(
            user=request.user, product__slug=product_ref
        ).delete()
    if deleted_count > 0:
        return Response({"status": "removed"}, status=status.HTTP_200_OK)
    return Response(
        {"code": "not_found", "message": "Item was not in wishlist.", "details": None},
        status=status.HTTP_404_NOT_FOUND,
    )


@api_view(["GET"])
@permission_classes([IsAuthenticated])
def data_export_view(request):
    """GET /api/v1/me/data-export (DPDP Act Compliance)"""
    export_payload = export_customer_data(request.user)
    return Response(export_payload, status=status.HTTP_200_OK)


@api_view(["POST"])
@permission_classes([IsAuthenticated])
def delete_request_view(request):
    """POST /api/v1/me/delete-request (DPDP Act Right to Erasure)"""
    serializer = DeletionRequestSerializer(data=request.data)
    serializer.is_valid(raise_exception=True)
    req_obj = request_dpdp_deletion(
        request.user, reason=serializer.validated_data.get("reason", "")
    )
    return Response(DeletionRequestSerializer(req_obj).data, status=status.HTTP_201_CREATED)
