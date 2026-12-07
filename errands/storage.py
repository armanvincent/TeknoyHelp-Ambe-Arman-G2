import os

from django.conf import settings
from django.core.files.storage import FileSystemStorage


def chat_photo_storage():
    """Where chat photos are kept.

    With the Supabase keys in .env, photos go to a PRIVATE Supabase Storage bucket.
    Without them (for example on a classmate's computer), photos go to the local media/ folder.
    Either way, the browser never gets a direct link: photos are served by a Django view
    that checks that the user is the owner or the taker of the errand."""
    project_ref = getattr(settings, 'SUPABASE_PROJECT_REF', '')
    access_key = getattr(settings, 'SUPABASE_S3_ACCESS_KEY', '')
    secret_key = getattr(settings, 'SUPABASE_S3_SECRET_KEY', '')

    if project_ref and access_key and secret_key:
        from storages.backends.s3 import S3Storage

        return S3Storage(
            access_key=access_key,
            secret_key=secret_key,
            bucket_name=os.getenv('SUPABASE_CHAT_BUCKET', 'chat-photos'),
            endpoint_url=f'https://{project_ref}.storage.supabase.co/storage/v1/s3',
            region_name=getattr(settings, 'SUPABASE_S3_REGION', 'ap-northeast-1'),
            addressing_style='path',
            signature_version='s3v4',
            querystring_auth=True,
            default_acl=None,
            file_overwrite=False,
        )
    return FileSystemStorage(location=str(settings.MEDIA_ROOT / 'chat_photos'))