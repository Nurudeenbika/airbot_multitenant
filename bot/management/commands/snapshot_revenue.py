"""
Management command: python manage.py snapshot_revenue
Run daily (e.g. via cron or Celery beat) to record per-tenant revenue.
"""
from django.core.management.base import BaseCommand
from django.db.models import Sum, Count
from django.utils import timezone
from bot.models import Tenant, Transaction, PlatformRevenue


class Command(BaseCommand):
    help = 'Snapshot daily revenue per tenant into PlatformRevenue'

    def add_arguments(self, parser):
        parser.add_argument('--date', type=str, default=None,
                            help='Date in YYYY-MM-DD format (default: today)')

    def handle(self, *args, **options):
        if options['date']:
            from datetime import date
            snap_date = date.fromisoformat(options['date'])
        else:
            snap_date = timezone.now().date()

        for tenant in Tenant.objects.filter(is_active=True):
            agg = Transaction.objects.filter(
                tenant=tenant,
                status='SUCCESS',
                created_at__date=snap_date,
            ).aggregate(
                total_volume=Sum('amount'),
                total_commission=Sum('commission_amount'),
                tx_count=Count('id'),
            )

            rev, created = PlatformRevenue.objects.update_or_create(
                tenant=tenant, date=snap_date,
                defaults={
                    'total_volume':       agg['total_volume'] or 0,
                    'total_commission':   agg['total_commission'] or 0,
                    'transaction_count':  agg['tx_count'] or 0,
                }
            )
            action = 'Created' if created else 'Updated'
            self.stdout.write(
                f"[{action}] {tenant.slug} {snap_date}: "
                f"vol=₦{rev.total_volume:,.2f}  "
                f"commission=₦{rev.total_commission:,.2f}  "
                f"txns={rev.transaction_count}"
            )

        self.stdout.write(self.style.SUCCESS(f'\n✅ Revenue snapshot done for {snap_date}'))
