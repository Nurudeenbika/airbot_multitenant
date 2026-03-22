from django.contrib import admin
from django.urls import path, include
from django.conf import settings
from django.conf.urls.static import static

admin.site.site_header  = "AirBot Platform Admin"
admin.site.site_title   = "AirBot Multi-Tenant"
admin.site.index_title  = "Platform Management"

urlpatterns = [
    path('admin/', admin.site.urls),
    path('webhook/', include('bot.urls')),
] + static(settings.STATIC_URL, document_root=settings.STATIC_ROOT)
