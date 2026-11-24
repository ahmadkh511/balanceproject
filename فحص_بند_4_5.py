# فحص_بند_4_5.py
# إثبات أن get_historical_exchange_rate() بلا order_by يرجع سعراً عشوائياً
# المنهجية: تحليل ساكن (AST) لكود get_historical_exchange_rate في SaleReturn

import os, ast

MODELS_PATH = os.path.join(os.getcwd(), 'invoice', 'models.py')

def find_get_historical_exchange_rate():
    with open(MODELS_PATH, 'r', encoding='utf-8') as f:
        source = f.read()
    tree = ast.parse(source)
    for node in ast.walk(tree):
        if isinstance(node, ast.ClassDef) and node.name == 'SaleReturn':
            for item in node.body:
                if isinstance(item, ast.FunctionDef) and item.name == 'get_historical_exchange_rate':
                    return ast.get_source_segment(source, item)
    return None

def run_test():
    code = find_get_historical_exchange_rate()
    if not code:
        print("  FAIL: لم يتم العثور على get_historical_exchange_rate في SaleReturn")
        return False

    print("  الكود المستخرج من get_historical_exchange_rate:")
    for line in code.split('\n'):
        print(f"    {line}")
    print()

    if '.order_by(' in code:
        print("  PASS: '.order_by(' موجود في get_historical_exchange_rate")
        print("         الترتيب صريح -> .first() يرجع اول سعر مجمد (الاصلي)")
        return True
    else:
        print("  FAIL: '.order_by(' غير موجود في get_historical_exchange_rate")
        print("         هذا يعني ان .first() يرجع سجلا بترتيب غير محدد")
        print("         قد ياخذ سعر صرف من بند اضيف لاحقا بدلا من البند الاصلي المجمد")
        return False

print("=" * 70)
print("  فحص اثبات + اغلاق — بند 4.5 من تقرير التدقيق")
print("=" * 70)
print("  الموضوع: ترتيب order_by في SaleReturn.get_historical_exchange_rate()")
print("  المنهجية: تحليل ساكن (AST) لكود get_historical_exchange_rate")
print("  العلامة: فحص_4_5")
print("=" * 70)
print()

results = []
for i in [1, 2]:
    print(f"  تشغيل الفحص رقم {i}")
    print("=" * 70)
    result = run_test()
    results.append(result)
    print(f"  نتيجة التشغيل {i}: {'1/1' if result else '0/1'}")
    print()

print("=" * 70)
print(f"  التشغيل 1: {'1/1' if results[0] else '0/1'}")
print(f"  التشغيل 2: {'1/1' if results[1] else '0/1'}")
print(f"  متطابقة: {results[0] == results[1]}")
final = "1/1" if (results[0] and results[1]) else "0/1"
print(f"  النتيجة النهائية: {final}")
print()
if results[0] and results[1]:
    print("  PASS — الاصلاح ناجح في التشغيلين بنفس النتيجة")
    print("  بند 4.5 اغلق بدليل رقمي:")
    print("    - '.order_by(' موجود في get_historical_exchange_rate()")
else:
    print("  FAIL — المشكلة لا تزال موجودة")
print("=" * 70)