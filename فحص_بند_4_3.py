"""
================================================================
فحص إثبات + إغلاق — بند 4.3 من تقرير التدقيق
================================================================
الموضوع: إضافة SaleReturnItem.delete()

المشكلة:
  - SaleReturnItem لا يملك دالة delete() مخصصة.
  - لو حُذف بند مرتجع (من الأدمن أو شل)، المخزون لا يُخصم منه الكمية المرتجعة.
  - النتيجة: المخزون يبقى مرتفعاً رغم حذف المرتجع.

الإصلاح المقترح:
  - إضافة دالة delete() تخصم الكمية المرتجعة من المخزون قبل الحذف.

السيناريو:
  1) مخزون ابتدائي 10 → بيع 4 (المخزون 6) → مرتجع 2 (المخزون 8).
  2) حذف بند المرتجع → يجب أن يخصم 2 من المخزون (العودة لـ 6).

المنهجية:
  - استدعاء مباشر للنماذج (لا HTTP لتجنب الفيو)
  - مستخدم معزول
  - تنظيف ذاتي قبل/بعد
  - 1 سيناريو × تشغيلان متطابقان = 2 قياسات

طريقة التشغيل:
    python manage.py shell -c "exec(open('فحص_بند_4_3.py', encoding='utf-8').read())"
================================================================
"""

from decimal import Decimal
from django.conf import settings
from django.contrib.auth import get_user_model
from django.db.models import Q, Sum

if 'testserver' not in settings.ALLOWED_HOSTS:
    settings.ALLOWED_HOSTS = list(settings.ALLOWED_HOSTS) + ['testserver']

User = get_user_model()

from invoice.models import (
    Sale, SaleItem, SaleReturn, SaleReturnItem, Product, Payment_method, Currency
)

TEST_MARKER = 'فحص_4_3'
TEST_ADMIN = f'{TEST_MARKER}_مدير'
TEST_CUSTOMER = f'{TEST_MARKER}_عميل'
TEST_PRODUCT = f'{TEST_MARKER}_منتج'


def cleanup_test_data():
    test_user_ids = list(User.objects.filter(username__in=[TEST_CUSTOMER, TEST_ADMIN]).values_list('id', flat=True))
    test_sale_ids = list(Sale.objects.filter(Q(sale_customer_id__in=test_user_ids) | Q(created_by_id__in=test_user_ids)).values_list('id', flat=True))
    
    if test_sale_ids:
        SaleReturnItem.objects.filter(sale_return__original_sale_id__in=test_sale_ids).delete()
        SaleReturn.objects.filter(original_sale_id__in=test_sale_ids).delete()
        SaleItem.objects.filter(sale_id__in=test_sale_ids).delete()
        Sale.objects.filter(id__in=test_sale_ids).delete()
    
    Product.objects.filter(product_name__startswith=TEST_MARKER).delete()
    User.objects.filter(username__in=[TEST_CUSTOMER, TEST_ADMIN]).delete()


def print_header(title):
    print(f"\n{'=' * 70}")
    print(f"  {title}")
    print('=' * 70)


def print_step(num, title):
    print(f"\n[{num}] {title}")


def run_test(run_number):
    print_header(f"تشغيل الفحص رقم {run_number}")
    cleanup_test_data()
    
    # ====== [1] إعداد البيانات ======
    print_step(1, "إعداد البيانات الأساسية")
    
    currency = Currency.objects.filter(is_default=True).first() or Currency.objects.first()
    cash_method = Payment_method.objects.filter(is_cash=True).first()
    
    customer = User.objects.create(username=TEST_CUSTOMER, first_name=TEST_MARKER)
    admin = User.objects.create_superuser(username=TEST_ADMIN, password='Test@12345', first_name=TEST_MARKER)
    
    # المنتج: مخزون ابتدائي 10
    product = Product.objects.create(
        product_name=TEST_PRODUCT, purch_price=Decimal('100.00'), sale_price=Decimal('150.00'),
        current_stock_quantity=Decimal('10.00'), average_purchase_cost=Decimal('100.00')
    )
    
    sale = Sale.objects.create(
        sale_customer=customer, sale_currency=currency, sale_payment_method=cash_method,
        paid_amount=Decimal('1000.00'), created_by=admin
    )
    
    # بيع 4 وحدات
    item = SaleItem.objects.create(
        sale=sale, product=product, item_name=product.product_name,
        sold_quantity=Decimal('4.00'), unit_price=Decimal('150.00')
    )
    item.update_product_stock() # المخزون: 10 - 4 = 6
    
    # مرتجع بيع 2 وحدات
    sale_return = SaleReturn.objects.create(
        original_sale=sale, created_by=admin, return_date='2026-11-22',
        return_payment_method=cash_method, return_currency=currency, paid_amount=Decimal('300.00')
    )
    return_item = SaleReturnItem.objects.create(
        sale_return=sale_return, original_sale_item=item, product=product,
        item_name=product.product_name, returned_quantity=Decimal('2.00'), unit_price=Decimal('150.00')
    )
    return_item.restore_product_stock() # المخزون: 6 + 2 = 8
    
    product.refresh_from_db()
    print(f"  المخزون قبل الحذف: {product.current_stock_quantity} (متوقع 8)")
    
    # ====== [2] السيناريو: حذف بند المرتجع ======
    print_step(2, "السيناريو: ★ حذف بند المرتجع (return_item)")
    
    return_item.delete()
    product.refresh_from_db()
    
    # المتوقع: المخزون يعود لـ 6 (لأن المرتجع لُغي، يجب خصم الـ 2 وحدات)
    expected_stock = Decimal('6.00')
    actual_stock = product.current_stock_quantity
    check_1 = (actual_stock == expected_stock)
    
    sign = '✓' if check_1 else '✗'
    print(f"  {sign} {'PASS' if check_1 else 'FAIL'} | مخزون المنتج بعد حذف المرتجع = {actual_stock} (متوقع {expected_stock})")
    if not check_1:
        print(f"     ✗ العلة: الكود لم يخصم الكمية المرتجعة من المخزون عند الحذف.")
    
    # ====== [3] العداد النهائي ======
    print_step(3, "نتيجة فحوصات التشغيل")
    checks = [check_1]
    descriptions = [
        '★ حذف بند المرتجع يخصم الكمية من المخزون (العودة لـ 6)',
    ]
    passed = sum(checks)
    for desc, ok in zip(descriptions, checks):
        sign = '✓' if ok else '✗'
        print(f"  {sign} {desc}")
    print(f"\n  نتيجة التشغيل {run_number}: {passed}/1")
    
    cleanup_test_data()
    return passed, checks


# ==================== نقطة الدخول ====================
print_header("فحص إثبات + إغلاق — بند 4.3 من تقرير التدقيق")
print(f"  الموضوع: إضافة SaleReturnItem.delete()")
print(f"  المنهجية: استدعاء مباشر + 1 سيناريو × تشغيلان")
print(f"  العلامة: {TEST_MARKER}")

all_results = []
for i in [1, 2]:
    p, checks = run_test(i)
    all_results.append((p, checks))

print_header("الخلاصة النهائية")

run1_p, run1_checks = all_results[0]
run2_p, run2_checks = all_results[1]
same_run = (run1_checks == run2_checks)

print(f"  التشغيل 1: {run1_p}/1")
print(f"  التشغيل 2: {run2_p}/1")
print(f"  متطابقة: {same_run}")
print(f"  النتيجة النهائية: {run1_p}/1")

if run1_p == 1 and same_run:
    print(f"\n  ✅ PASS — الإصلاح ناجح في التشغيلين بنفس النتيجة")
    print(f"  بند 4.3 أُغلق بدليل رقمي:")
    print(f"    - SaleReturnItem.delete() تخصم الكمية المرتجعة من المخزون")
elif not run1_checks[0] and same_run:
    print(f"\n  ⚠️ العلة موجودة في الكود الحالي (مثبتة بدليل رقمي)")
    print(f"  ✗ الفحص فشل: حذف المرتجع لا يخصم المخزون")
    print(f"  الإجراء التالي: تطبيق الإصلاح المقترح ثم إعادة التشغيل")
else:
    print(f"\n  ⚠️ FAIL — النتيجة غير متطابقة")

print(f"\n{'=' * 70}")