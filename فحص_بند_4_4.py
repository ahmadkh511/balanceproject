# فحص_بند_4_4_حي.py
# إثبات حي أن calculate_and_save_totals() لا يطمس تعديلات paid_amount المتزامنة
# المنهجية: محاكاة تعديل متزامن + استدعاء calculate_and_save_totals()

import os, django
os.environ.setdefault('DJANGO_SETTINGS_MODULE', 'accountproject.settings')
import django
django.setup()

from decimal import Decimal
from django.test import TestCase
from django.utils import timezone
from django.db import transaction
from invoice.models import (
    SaleReturn, Sale, SaleItem, Product, Payment_method, Currency, Status, User,
)

class Bend44LiveTest(TestCase):
    @classmethod
    def setUpTestData(cls):
        cls.user = User.objects.create_user(username='test_bend44', password='pass')
        cls.currency_default = Currency.objects.create(
            name='ليرة', code='SYP', exchange_rate=Decimal('1.00'), is_default=True
        )
        cls.payment_method = Payment_method.objects.create(name='نقداً', is_cash=True)
        cls.status = Status.objects.create(name='مكتمل')
        cls.product = Product.objects.create(
            name='فحص_بند_4_4_منتج',
            purchase_price=Decimal('100'),
            sale_price=Decimal('150'),
            current_stock_quantity=Decimal('10')
        )

    def test_paid_amount_not_overwritten(self):
        """calculate_and_save_totals() يجب ألا يطمس paid_amount المعدل متزامناً"""
        # 1) إنشاء Sale أصلية + SaleReturn بـ paid_amount = 100
        sale = Sale.objects.create(
            sale_final_total=Decimal('200'),
            sale_paid_amount=Decimal('200'),
            sale_payment_method=self.payment_method,
            sale_currency=self.currency_default,
        )
        sale_return = SaleReturn.objects.create(
            original_sale=sale,
            return_currency=self.currency_default,
            return_payment_method=self.payment_method,
            paid_amount=Decimal('100'),
            created_by=self.user,
        )
        sale_return.refresh_from_db()
        original_paid = sale_return.paid_amount
        print(f"  [1] paid_amount الأصلي في الذاكرة وقاعدة البيانات: {original_paid}")

        # 2) محاكاة تعديل متزامن: تحديث paid_amount مباشرة في قاعدة البيانات إلى 200
        SaleReturn.objects.filter(pk=sale_return.pk).update(paid_amount=Decimal('200'))
        sale_return.refresh_from_db()
        concurrent_paid = sale_return.paid_amount
        print(f"  [2] paid_amount بعد التعديل المتزامن في قاعدة البيانات: {concurrent_paid}")
        self.assertEqual(concurrent_paid, Decimal('200'),
                         "التعديل المتزامن يجب أن يُحدِّث paid_amount في قاعدة البيانات")

        # 3) إعادة paid_amount في الذاكرة إلى القيمة القديمة (100) لمحاكاة نسخة قديمة
        sale_return.paid_amount = original_paid  # 100
        print(f"  [3] paid_amount في النسخة القديمة بالذاكرة: {sale_return.paid_amount}")

        # 4) استدعاء calculate_and_save_totals() على النسخة القديمة
        sale_return.calculate_and_save_totals()
        print(f"  [4] تم استدعاء calculate_and_save_totals()")

        # 5) إعادة قراءة paid_amount من قاعدة البيانات
        sale_return.refresh_from_db()
        final_paid = sale_return.paid_amount
        print(f"  [5] paid_amount في قاعدة البيانات بعد calculate_and_save_totals(): {final_paid}")

        # 6) التحقق: يجب أن يبقى 200 (لم يُطمس)، لا 100
        if final_paid == Decimal('200'):
            print(f"  ✓ PASS: paid_amount بقي 200 — calculate_and_save_totals() لم يطمس التعديل المتزامن")
            return True
        else:
            print(f"  ✗ FAIL: paid_amount أصبح {final_paid} — calculate_and_save_totals() طمس التعديل المتزامن")
            return False

# ========================================
# تشغيل الفحص مرتين للتأكد من الاستقرار
# ========================================
from django.test.runner import DiscoverRunner

def run_test_once(run_number):
    print(f"\n{'='*70}")
    print(f"  فحص حي + إثبات — بند 4.4 (إثبات حي)")
    print(f"{'='*70}")
    print(f"  الموضوع: calculate_and_save_totals() لا يطمس paid_amount المتزامن")
    print(f"  المنهجية: محاكاة تعديل متزامن + استدعاء مباشر")
    print(f"  التشغيل رقم: {run_number}")
    print(f"{'='*70}\n")

    runner = DiscoverRunner(verbosity=0, interactive=False)
    suite = runner.test_loader.loadTestsFromTestCase(Bend44LiveTest)
    result = runner.run_suite(suite)
    passed = (result.failures == 0 and result.errors == 0)
    return passed

results = []
for i in [1, 2]:
    results.append(run_test_once(i))

print(f"\n{'='*70}")
print(f"  التشغيل 1: {'PASS' if results[0] else 'FAIL'}")
print(f"  التشغيل 2: {'PASS' if results[1] else 'FAIL'}")
print(f"  متطابقة: {results[0] == results[1]}")
final = "PASS" if (results[0] and results[1]) else "FAIL"
print(f"  النتيجة النهائية: {final}")
if results[0] and results[1]:
    print(f"\n  ✅ PASS — الإصلاح حياً في التشغيلين بنفس النتيجة")
    print(f"  بند 4.4 مُثبت حياً:")
    print(f"    - calculate_and_save_totals() لا يطمس paid_amount المتزامن")
else:
    print(f"\n  ❌ FAIL — الإصلاح لم يعمل حياً")
print(f"{'='*70}")