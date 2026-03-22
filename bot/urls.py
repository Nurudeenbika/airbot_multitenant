from django.urls import path
from . import views

urlpatterns = [
    # Tenant-scoped webhook endpoints
    path('<slug:tenant_slug>/whatsapp/',           views.whatsapp_webhook,  name='whatsapp_webhook'),
    path('<slug:tenant_slug>/paystack/',           views.paystack_webhook,  name='paystack_webhook'),
    path('<slug:tenant_slug>/paystack/callback/',  views.paystack_callback, name='paystack_callback'),

    # Platform health
    path('health/', views.health, name='health'),
]
