"""
Management command: python manage.py seed_tenants
Creates demo tenants with networks and data plans for development.
"""
from django.core.management.base import BaseCommand
from django.contrib.auth.models import User
from bot.models import Tenant, TenantAdminUser, Network, DataPlan

DEMO_TENANTS = [
    {
        'name': 'AceData Nigeria',
        'slug': 'acedata',
        'bot_name': 'AceBot',
        'whatsapp_number': 'whatsapp:+14155238886',
        'plan': 'business',
        'reseller_markup_pct': 5,
        'admin_username': 'acedata_admin',
    },
    {
        'name': 'QuickAir NG',
        'slug': 'quickair',
        'bot_name': 'QuickBot',
        'whatsapp_number': 'whatsapp:+14155238887',
        'plan': 'starter',
        'reseller_markup_pct': 3,
        'admin_username': 'quickair_admin',
    },
]

NETWORKS = [
    {'name': 'MTN',     'code': 'mtn',      'shortcut': '1'},
    {'name': 'Airtel',  'code': 'airtel',   'shortcut': '2'},
    {'name': 'Glo',     'code': 'glo',      'shortcut': '3'},
    {'name': '9mobile', 'code': 'etisalat', 'shortcut': '4'},
]

BASE_PLANS = {
    'mtn': [
        {'name': '500MB – 30 days', 'size': '500MB', 'validity': '30 days',
         'cost': 130, 'vtpass_code': 'mtn-500mb-30days'},
        {'name': '1GB – 30 days',   'size': '1GB',   'validity': '30 days',
         'cost': 270, 'vtpass_code': 'mtn-1gb-30days'},
        {'name': '2GB – 30 days',   'size': '2GB',   'validity': '30 days',
         'cost': 460, 'vtpass_code': 'mtn-2gb-30days'},
        {'name': '5GB – 30 days',   'size': '5GB',   'validity': '30 days',
         'cost': 1400, 'vtpass_code': 'mtn-5gb-30days'},
    ],
    'airtel': [
        {'name': '1GB – 30 days',  'size': '1GB',  'validity': '30 days',
         'cost': 280, 'vtpass_code': 'airtel-1gb-30days'},
        {'name': '2GB – 30 days',  'size': '2GB',  'validity': '30 days',
         'cost': 470, 'vtpass_code': 'airtel-2gb-30days'},
        {'name': '5GB – 30 days',  'size': '5GB',  'validity': '30 days',
         'cost': 1400, 'vtpass_code': 'airtel-5gb-30days'},
    ],
    'glo': [
        {'name': '1GB – 30 days', 'size': '1GB', 'validity': '30 days',
         'cost': 250, 'vtpass_code': 'glo-1gb-30days'},
        {'name': '3GB – 30 days', 'size': '3GB', 'validity': '30 days',
         'cost': 700, 'vtpass_code': 'glo-3gb-30days'},
    ],
    'etisalat': [
        {'name': '1GB – 30 days',   'size': '1GB',   'validity': '30 days',
         'cost': 260, 'vtpass_code': '9mobile-1gb-30days'},
        {'name': '2.5GB – 30 days', 'size': '2.5GB', 'validity': '30 days',
         'cost': 950, 'vtpass_code': '9mobile-2.5gb-30days'},
    ],
}


class Command(BaseCommand):
    help = 'Seed demo tenants with networks and data plans'

    def handle(self, *args, **options):
        # Get or create superuser to own tenants
        superuser, _ = User.objects.get_or_create(
            username='platform_admin',
            defaults={'is_superuser': True, 'is_staff': True, 'email': 'admin@airbot.ng'}
        )
        if not superuser.has_usable_password():
            superuser.set_password('admin123')
            superuser.save()
            self.stdout.write('  Created superuser: platform_admin / admin123')

        for td in DEMO_TENANTS:
            admin_username = td.pop('admin_username')
            markup = td.get('reseller_markup_pct', 0)

            tenant, created = Tenant.objects.get_or_create(
                slug=td['slug'],
                defaults={**td, 'owner': superuser}
            )
            self.stdout.write(
                self.style.SUCCESS(f"{'Created' if created else 'Found'} tenant: {tenant}")
            )

            # Create tenant admin user
            admin_user, _ = User.objects.get_or_create(
                username=admin_username,
                defaults={
                    'is_staff': True,
                    'email': f"{admin_username}@airbot.ng",
                }
            )
            admin_user.set_password('demo1234')
            admin_user.save()
            TenantAdminUser.objects.get_or_create(
                tenant=tenant, user=admin_user,
                defaults={'can_edit_plans': True, 'can_manage_users': True}
            )
            self.stdout.write(f"  Admin user: {admin_username} / demo1234")

            # Networks
            for nd in NETWORKS:
                net, _ = Network.objects.get_or_create(
                    tenant=tenant, code=nd['code'],
                    defaults={**nd}
                )
                self.stdout.write(f"  Network: {net.name}")

                # Data plans with tenant's markup applied
                for pd in BASE_PLANS.get(nd['code'], []):
                    cost  = pd['cost']
                    price = round(cost * (1 + markup / 100))
                    DataPlan.objects.get_or_create(
                        tenant=tenant, vtpass_code=pd['vtpass_code'],
                        defaults={
                            'network': net,
                            'name':    pd['name'],
                            'size':    pd['size'],
                            'validity': pd['validity'],
                            'cost':    cost,
                            'price':   price,
                        }
                    )
                    self.stdout.write(f"    Plan: {pd['name']} ₦{price} (cost ₦{cost})")

        self.stdout.write(self.style.SUCCESS('\n✅ Seed complete!'))
        self.stdout.write('\nWebhook URLs per tenant:')
        for t in Tenant.objects.all():
            self.stdout.write(f"  /{t.slug}/  → POST /webhook/{t.slug}/whatsapp/")
