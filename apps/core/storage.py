"""Custom media storage backends (Cloudinary HTTPS API with env-var switching)."""

import hashlib
import logging
import os
import time
import uuid
from typing import Optional, Tuple
from urllib.parse import urlparse

import httpx
from django.conf import settings
from django.core.files.storage import Storage
from django.utils.deconstruct import deconstructible

logger = logging.getLogger(__name__)


def get_cloudinary_config() -> Tuple[str, str, str]:
    """Extracts (cloud_name, api_key, api_secret) from CLOUDINARY_URL or individual settings."""
    url = getattr(settings, "CLOUDINARY_URL", "") or os.environ.get("CLOUDINARY_URL", "")
    if url:
        parsed = urlparse(url.strip())
        if (
            parsed.scheme == "cloudinary"
            and parsed.hostname
            and parsed.username
            and parsed.password
        ):
            return parsed.hostname, parsed.username, parsed.password

    cloud_name = getattr(settings, "CLOUDINARY_CLOUD_NAME", "") or os.environ.get(
        "CLOUDINARY_CLOUD_NAME", ""
    )
    api_key = getattr(settings, "CLOUDINARY_API_KEY", "") or os.environ.get(
        "CLOUDINARY_API_KEY", ""
    )
    api_secret = getattr(settings, "CLOUDINARY_API_SECRET", "") or os.environ.get(
        "CLOUDINARY_API_SECRET", ""
    )
    return cloud_name.strip(), api_key.strip(), api_secret.strip()


def is_cloudinary_configured() -> bool:
    cloud_name, api_key, api_secret = get_cloudinary_config()
    return bool(cloud_name and api_key and api_secret)


@deconstructible
class CloudinaryMediaStorage(Storage):
    """Stores uploaded images and videos on Cloudinary over HTTPS (no SDK dependency)."""

    def _creds(self) -> Tuple[str, str, str]:
        cloud_name, api_key, api_secret = get_cloudinary_config()
        if not (cloud_name and api_key and api_secret):
            raise RuntimeError("Cloudinary credentials are not configured.")
        return cloud_name, api_key, api_secret

    @staticmethod
    def _sign(params: dict, api_secret: str) -> str:
        to_sign = "&".join(f"{k}={params[k]}" for k in sorted(params) if params[k] != "")
        return hashlib.sha1(
            f"{to_sign}{api_secret}".encode("utf-8"), usedforsecurity=False
        ).hexdigest()

    def _save(self, name: str, content) -> str:
        cloud_name, api_key, api_secret = self._creds()
        norm = name.replace("\\", "/").lstrip("/")
        folder_part = os.path.dirname(norm)
        folder = f"rupaari/{folder_part}" if folder_part else "rupaari"
        public_id = uuid.uuid4().hex[:16]
        timestamp = str(int(time.time()))

        sign_params = {"folder": folder, "public_id": public_id, "timestamp": timestamp}
        signature = self._sign(sign_params, api_secret)

        if hasattr(content, "seek"):
            content.seek(0)
        file_bytes = content.read()
        filename = os.path.basename(norm) or f"{public_id}.bin"
        content_type = getattr(content, "content_type", None) or "application/octet-stream"

        upload_url = f"https://api.cloudinary.com/v1_1/{cloud_name}/auto/upload"
        resp = httpx.post(
            upload_url,
            data={
                "api_key": api_key,
                "timestamp": timestamp,
                "folder": folder,
                "public_id": public_id,
                "signature": signature,
            },
            files={"file": (filename, file_bytes, content_type)},
            timeout=getattr(settings, "MEDIA_UPLOAD_TIMEOUT", 120),
        )
        resp.raise_for_status()
        payload = resp.json()

        secure_url = payload.get("secure_url", "")
        prefix = f"https://res.cloudinary.com/{cloud_name}/"
        if secure_url.startswith(prefix):
            rel = secure_url[len(prefix) :]
            if len(rel) <= 100:
                return rel
        # Fallback compact path: <resource_type>/upload/v<version>/<public_id>.<ext>
        res_type = payload.get("resource_type", "image")
        version = payload.get("version", "")
        pid = payload.get("public_id", f"{folder}/{public_id}")
        fmt = payload.get("format", "")
        suffix = f".{fmt}" if fmt else ""
        ver_part = f"v{version}/" if version else ""
        compact = f"{res_type}/upload/{ver_part}{pid}{suffix}"
        return compact if len(compact) <= 100 else secure_url[:100]

    def url(self, name: Optional[str]) -> str:
        if not name:
            return ""
        if name.startswith(("http://", "https://")):
            return name
        if name.startswith(("image/upload/", "video/upload/", "raw/upload/")):
            cloud_name, _, _ = get_cloudinary_config()
            if cloud_name:
                return f"https://res.cloudinary.com/{cloud_name}/{name.lstrip('/')}"
        base = getattr(settings, "MEDIA_URL", "/media/") or "/media/"
        return f"{base.rstrip('/')}/{name.lstrip('/')}"

    def exists(self, name: str) -> bool:
        return False

    def delete(self, name: str) -> None:
        if not name or not name.startswith(("image/upload/", "video/upload/", "raw/upload/")):
            return
        try:
            cloud_name, api_key, api_secret = self._creds()
            parts = name.split("/")
            resource_type = parts[0]
            # Strip <resource_type>/upload/[v1234/]<public_id>.<ext>
            rest = parts[2:]
            if rest and rest[0].startswith("v") and rest[0][1:].isdigit():
                rest = rest[1:]
            public_id = os.path.splitext("/".join(rest))[0]
            if not public_id:
                return
            timestamp = str(int(time.time()))
            signature = self._sign({"public_id": public_id, "timestamp": timestamp}, api_secret)
            httpx.post(
                f"https://api.cloudinary.com/v1_1/{cloud_name}/{resource_type}/destroy",
                data={
                    "api_key": api_key,
                    "timestamp": timestamp,
                    "public_id": public_id,
                    "signature": signature,
                },
                timeout=15,
            )
        except Exception:
            logger.warning("Failed to delete Cloudinary asset %s", name, exc_info=True)
