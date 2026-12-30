"""Views for customer returns and photo uploads."""

import uuid

from django.core.exceptions import ObjectDoesNotExist
from django.core.files.storage import default_storage
from django.shortcuts import get_object_or_404
from rest_framework import permissions, status
from rest_framework.decorators import api_view, parser_classes, permission_classes
from rest_framework.exceptions import NotFound, PermissionDenied, ValidationError
from rest_framework.parsers import FormParser, JSONParser, MultiPartParser
from rest_framework.response import Response

from apps.returns.models import ReturnRequest
from apps.returns.serializers import (
    ReturnRequestCreateSerializer,
    ReturnRequestDetailSerializer,
)
from apps.returns.services import create_return_request


@api_view(["GET"])
@permission_classes([permissions.IsAuthenticated])
def return_list_view(request):
    """GET /api/v1/returns/"""
    qs = (
        ReturnRequest.objects.filter(order__user=request.user)
        .select_related("order", "item")
        .order_by("-created_at")
    )
    return Response(ReturnRequestDetailSerializer(qs, many=True).data)


@api_view(["POST"])
@permission_classes([permissions.IsAuthenticated])
def order_return_create_view(request, order_id):
    """POST /api/v1/orders/{id}/returns"""
    serializer = ReturnRequestCreateSerializer(data=request.data)
    serializer.is_valid(raise_exception=True)

    try:
        return_obj = create_return_request(
            order_id=str(order_id),
            item_id=str(serializer.validated_data["item_id"]),
            return_type=serializer.validated_data["type"],
            desired_size=serializer.validated_data.get("desired_size", ""),
            reason_code=serializer.validated_data["reason_code"],
            notes=serializer.validated_data.get("notes", ""),
            photos=serializer.validated_data.get("photos", []),
            user=request.user,
        )
    except ObjectDoesNotExist as err:
        raise NotFound("Order or order item not found.") from err
    except PermissionError as err:
        raise PermissionDenied(str(err)) from err
    except ValueError as err:
        raise ValidationError({"detail": str(err)}) from err

    return Response(ReturnRequestDetailSerializer(return_obj).data, status=status.HTTP_201_CREATED)


@api_view(["GET"])
@permission_classes([permissions.IsAuthenticated])
def return_detail_view(request, return_id):
    """GET /api/v1/returns/{id}"""
    return_obj = get_object_or_404(ReturnRequest, id=return_id, order__user=request.user)
    return Response(ReturnRequestDetailSerializer(return_obj).data)


@api_view(["POST"])
@permission_classes([permissions.IsAuthenticated])
@parser_classes([MultiPartParser, FormParser, JSONParser])
def return_photos_upload_view(request, return_id):
    """POST /api/v1/returns/{id}/photos — supports multipart files or JSON URL list."""
    return_obj = get_object_or_404(ReturnRequest, id=return_id, order__user=request.user)
    current = list(return_obj.photos or [])

    uploaded = request.FILES.getlist("files") or request.FILES.getlist("file")
    for f in uploaded:
        if not (f.content_type or "").startswith("image/"):
            raise ValidationError({"file": "Only image files are allowed."})
        if f.size > 8 * 1024 * 1024:
            raise ValidationError({"file": "Each image must be under 8 MB."})
        ext = f.name.rsplit(".", 1)[-1].lower() if "." in f.name else "jpg"
        saved_name = default_storage.save(
            f"returns/{return_obj.id}/{uuid.uuid4().hex[:12]}.{ext}", f
        )
        current.append(request.build_absolute_uri(default_storage.url(saved_name)))

    photo_urls = request.data.get("photos")
    if isinstance(photo_urls, list):
        current.extend(str(u) for u in photo_urls if u)

    return_obj.photos = current[:8]
    return_obj.save(update_fields=["photos"])
    return Response(ReturnRequestDetailSerializer(return_obj).data)
