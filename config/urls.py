from django.conf import settings
from django.conf.urls.static import static
from django.contrib import admin
from django.contrib.staticfiles.views import serve as serve_static
from django.urls import include, path, re_path

urlpatterns = [
    path('admin/', admin.site.urls),
    path('errands/', include('errands.urls')),
    path('', include('accounts.urls')),
    # Serves the CSS and logo even when DEBUG=False (fine for this school project;
    # use WhiteNoise when you host the system online)
    re_path(r'^static/(?P<path>.*)$', serve_static, {'insecure': True}),
]

if settings.DEBUG:
    urlpatterns += static(settings.MEDIA_URL, document_root=settings.MEDIA_ROOT)