# فحص_القوالب.py
# فحص آلي شامل للقوالب الستة الرئيسية في نظام POS
# المنهجية: تحليل ساكن (Static Analysis) لكل قالب — 15 فحصاً

import os
import re
import sys

# ============================================================
# إعدادات القوالب (الأسماء الفعلية في المشروع)
# ============================================================
TEMPLATES = [
    ('قالب إنشاء فاتورة الشراء', 'purch_form.html'),
    ('قالب إنشاء فاتورة المبيعات', 'sale_form.html'),
    ('قالب تعديل فاتورة الشراء', 'purch_edit.html'),
    ('قالب تعديل فاتورة المبيعات', 'sale_form_edit.html'),
    ('قالب مرتجع المشتريات', 'purch_return_form.html'),
    ('قالب مرتجع المبيعات', 'sale_return_form.html'),
]

# ============================================================
# مجلدات للتجاهل (لتسريع البحث)
# ============================================================
IGNORE_DIRS = {'.git', '__pycache__', 'node_modules', 'migrations', '.venv',
               'venv', 'env', 'site-packages', 'Lib', 'Scripts', 'Include',
               'pyvenv.cfg', 'accountenv', '.idea', '.vscode'}

# ============================================================
# دوال مساعدة
# ============================================================
def find_all_templates(base_dir):
    """البحث عن كل القوالب في المشروع (بكل المجلدات الفرعية)"""
    found = {}
    for root, dirs, files in os.walk(base_dir):
        dirs[:] = [d for d in dirs if d not in IGNORE_DIRS]
        
        for filename in [t[1] for t in TEMPLATES]:
            if filename in files:
                key = filename
                if key not in found:
                    found[key] = os.path.join(root, filename)
    return found

# ============================================================
# الفحوصات (15 فحصاً)
# ============================================================

def check_01_xss_show_backend_errors(content):
    """فحص 1: XSS في showBackendErrors (innerHTML بدون تطهير)"""
    name = "XSS في showBackendErrors"
    if 'function showBackendErrors' not in content and 'showBackendErrors =' not in content:
        return (None, name, "لا يوجد showBackendErrors في هذا القالب")
    
    if re.search(r'tempDiv\.innerHTML\s*=\s*htmlResponse', content):
        if re.search(r'tempDiv\.innerHTML\s*=\s*escapeHtml\s*\(\s*htmlResponse', content) or \
           re.search(r'tempDiv\.innerHTML\s*=\s*sanitize\s*\(\s*htmlResponse', content):
            return (True, name, "escapeHtml/sanitize مطبق على htmlResponse")
        if 'msg.textContent' in content or 'errorDiv.textContent' in content:
            return (True, name, "textContent مستخدم بدلاً من innerHTML")
        return (False, name, "innerHTML = htmlResponse بدون تطهير (XSS)")
    return (True, name, "لا يوجد innerHTML مع htmlResponse مباشر")

def check_02_xss_show_popup(content):
    """فحص 2: XSS في showPopup/showSuccessToast/showErrorMessage"""
    name = "XSS في showPopup/showSuccessToast/showErrorMessage"
    
    issues = []
    
    # إزالة التعليقات قبل الفحص
    content_clean = re.sub(r'//[^\n]*', '', content)
    content_clean = re.sub(r'/\*.*?\*/', '', content_clean, flags=re.DOTALL)
    content_clean = re.sub(r'<!--.*?-->', '', content_clean, flags=re.DOTALL)
    
    if 'function showPopup' in content_clean:
        if re.search(r'overlay\.innerHTML\s*=\s*`[^`]*\$\{title\}', content_clean) or \
           re.search(r'overlay\.innerHTML\s*=\s*`[^`]*\$\{message\}', content_clean):
            if 'escapeHtml(title)' in content_clean or 'escapeHtml(message)' in content_clean:
                pass
            else:
                issues.append("showPopup: innerHTML مع ${title}/${message} بدون escapeHtml")
    
    if 'function showSuccessToast' in content_clean:
        if re.search(r'toast\.innerHTML\s*=\s*`[^`]*\$\{message\}', content_clean) or \
           re.search(r'toast\.innerHTML\s*=\s*`[^`]*\$\{.*\}', content_clean):
            if 'escapeHtml' not in content_clean:
                issues.append("showSuccessToast: innerHTML مع message بدون escapeHtml")
    
    if 'function showErrorMessage' in content_clean:
        if re.search(r'div\.innerHTML\s*=\s*`[^`]*\$\{message\}', content_clean) or \
           re.search(r'errorDiv\.innerHTML\s*=\s*`[^`]*\$\{', content_clean):
            if 'sanitizeHTML(message)' not in content_clean and 'escapeHtml(message)' not in content_clean:
                issues.append("showErrorMessage: innerHTML مع متغيرات بدون تطهير")
    
    if issues:
        return (False, name, " | ".join(issues))
    return (None, name, "لا توجد دوال showPopup/showSuccessToast/showErrorMessage أو آمنة")

def check_03_form_visible(content):
    """فحص 3: form.X_supplier/customer ظاهر بصرياً"""
    name = "form.X_supplier/customer ظاهر"
    
    issues = []
    
    pattern = r'\{\{\s*(form\.purch_supplier|form\.sale_customer)\s*\}\}'
    
    for match in re.finditer(pattern, content):
        field = match.group(1)
        start = content.rfind('\n', 0, match.start()) + 1
        end = content.find('\n', match.end())
        if end == -1:
            line = content[start:]
        else:
            line = content[start:end]
        
        if 'd-none' in line or 'hidden' in line.lower() or 'display:none' in line.replace(' ', '') or 'as_hidden' in line:
            continue
        
        line_num = content[:match.start()].count('\n') + 1
        lines = content.split('\n')
        prev_lines = '\n'.join(lines[max(0, line_num-4):line_num-1])
        if 'd-none' in prev_lines or 'hidden-field' in prev_lines or 'hidden_file_input' in prev_lines:
            continue
        
        issues.append(f"{field} في السطر {line_num} غير مخفي")
    
    if issues:
        return (False, name, " | ".join(issues))
    return (True, name, "جميع حقول المورد/العميل مخفية أو غير موجودة")

def check_04_paid_exceeds_total_check(content):
    """فحص 4: فحص paid > total قبل الإرسال"""
    name = "فحص paid > total قبل الإرسال"
    
    has_paid = 'paid-amount' in content or 'paid_amount' in content or 'id_paid_amount' in content
    
    if not has_paid:
        return (None, name, "لا يوجد حقل paid_amount في هذا القالب")
    
    if 'blockIfInvalid' in content and 'capture: true' in content:
        return (True, name, "JS-VALIDATE IIFE يمنع الحفظ (capture: true)")
    
    if 'addEventListener(\'submit\'' in content or 'addEventListener("submit"' in content or \
       "addEventListener('submit'" in content:
        if 'paid > total' in content or 'paid > grandTotal' in content or \
           'paidAmount > totalAmount' in content or 'paidVal > totalVal' in content or \
           'paidAmount > grandTotal' in content:
            if 'preventDefault' in content:
                return (True, name, "يوجد فحص paid > total في معالج submit")
    
    return (False, name, "لا يوجد فحص paid > total قبل الإرسال")

def check_05_html_comments_outside_script(content):
    """فحص 5: تعليقات JS خارج وسوم <script>"""
    name = "تعليقات JS خارج <script>"
    
    pattern = r'</script>\s*\n\s*//.*\n\s*<script'
    if re.search(pattern, content, re.DOTALL):
        return (False, name, "تعليقات JS موجودة خارج وسوم <script> (ستظهر للمستخدم)")
    return (True, name, "جميع التعليقات داخل وسوم <script>")

def check_06_loading_overlay(content):
    """فحص 6: loading-overlay موجود"""
    name = "loading-overlay موجود"
    
    if 'loading-overlay' in content or 'loading_overlay' in content or 'loadingOverlay' in content:
        return (True, name, "loading-overlay موجود")
    
    if 'form.addEventListener' not in content and 'submit' not in content:
        return (None, name, "قالب بسيط لا يحتاج loading-overlay")
    
    return (False, name, "لا يوجد loading-overlay (UX)")

def check_07_parseint_radix(content):
    """فحص 7: parseInt بدون radix (مع مراعاة الأقواس المتداخلة)"""
    name = "parseInt بدون radix"
    
    bad_count = 0
    idx = 0
    while True:
        pos = content.find('parseInt(', idx)
        if pos == -1:
            break
        
        depth = 1
        i = pos + 9
        full_call = ''
        while i < len(content) and depth > 0:
            ch = content[i]
            if ch == '(':
                depth += 1
            elif ch == ')':
                depth -= 1
            if depth > 0:
                full_call += ch
            i += 1
        
        if ', 10' not in full_call and ',10' not in full_call:
            bad_count += 1
        
        idx = pos + 9
    
    if bad_count > 0:
        return (False, name, f"وجد {bad_count} استدعاء parseInt بدون radix")
    return (True, name, "جميع parseInt تستخدم radix (أو لا يوجد parseInt)")

def check_08_duplicate_domcontentloaded(content):
    """فحص 8: ازدواج DOMContentLoaded"""
    name = "ازدواج DOMContentLoaded"
    
    count = len(re.findall(r'addEventListener\s*\(\s*[\'"]DOMContentLoaded', content))
    
    if count > 1:
        return (False, name, f"يوجد {count} مستمعي DOMContentLoaded (يجب دمجهم)")
    return (True, name, f"يوجد {count} مستمع DOMContentLoaded")

def check_09_csrf_in_fetch(content):
    """فحص 9: CSRF في headers للطلبات POST"""
    name = "CSRF في headers لطلبات POST"
    
    if re.search(r'fetch\s*\([^)]*method\s*:\s*[\'"]POST', content):
        if 'X-CSRFToken' in content or 'X-CSRFTOKEN' in content:
            return (True, name, "X-CSRFToken موجود في headers")
        if 'FormData(form)' in content or 'new FormData' in content:
            if 'csrf_token' in content or 'csrfmiddlewaretoken' in content or 'X-Requested-With' in content:
                return (True, name, "FormData يلتقط CSRF من form")
        return (False, name, "fetch POST بدون CSRF في headers")
    
    return (None, name, "لا يوجد fetch POST (يستخدم form submit تقليدي)")

def check_10_json_script_usage(content):
    """فحص 10: استخدام json_script لتمرير البيانات"""
    name = "استخدام json_script"
    
    if '|json_script' in content or 'json_script:' in content:
        return (True, name, "json_script مستخدم (أفضل ممارسة أمنياً)")
    return (None, name, "لا يستخدم json_script (يمكن تحسينه)")

def check_11_escape_html_defined(content):
    """فحص 11: تعريف دالة escapeHtml"""
    name = "تعريف escapeHtml"
    
    if 'function escapeHtml' in content or 'function sanitizeHTML' in content or \
       'function sanitize' in content:
        return (True, name, "دالة escapeHtml/sanitizeHTML معرفة")
    return (None, name, "لا توجد دالة escapeHtml (يستخدم textContent بدلاً من ذلك)")

def check_12_iife_wrapper(content):
    """فحص 12: استخدام IIFE للسكربت الرئيسي"""
    name = "استخدام IIFE"
    
    if re.search(r'\(function\s*\(\)\s*\{', content) and \
       re.search(r'\}\s*\)\s*\(\s*\)\s*;?\s*</script>', content):
        return (True, name, "IIFE مستخدم (لا يلوث window)")
    return (None, name, "لا يستخدم IIFE (يمكن تحسينه)")

def check_13_setup_shipping_on_load(content):
    """فحص 13: setupShippingCompanyEvent يُستدعى عند التحميل"""
    name = "setupShippingCompanyEvent عند التحميل"
    
    if 'function setupShippingCompanyEvent' not in content and \
       'setupShippingCompanyEvent =' not in content:
        return (None, name, "لا يوجد setupShippingCompanyEvent في القالب")
    
    if re.search(r'setupShippingCompanyEvent[^}]*check\s*\(\s*\)', content, re.DOTALL):
        return (True, name, "setupShippingCompanyEvent يستدعي check() عند التحميل")
    
    return (False, name, "setupShippingCompanyEvent لا يستدعى عند التحميل")

def check_14_currency_hardcoded(content):
    """فحص 14: عملة 'ر.س' مكتوبة ثابتة (مع تجاهل التعليقات)"""
    name = "عملة 'ر.س' ثابتة"
    
    content_clean = content
    content_clean = re.sub(r'//[^\n]*', '', content_clean)
    content_clean = re.sub(r'/\*.*?\*/', '', content_clean, flags=re.DOTALL)
    content_clean = re.sub(r'<!--.*?-->', '', content_clean, flags=re.DOTALL)
    
    if re.search(r'`[^`]*\$\{[^}]*\}\s*ر\.س', content_clean) or \
       re.search(r"['\"]\s*ر\.س['\"]", content_clean):
        return (False, name, "عملة 'ر.س' مكتوبة ثابتة (يجب استخدام العملة المختارة ديناميكياً)")
    return (True, name, "لا توجد عملة 'ر.س' ثابتة")

def check_15_aria_label_icon_buttons(content):
    """فحص 15: aria-label على الأزرار التي تحتوي أيقونات فقط"""
    name = "aria-label على أزرار الأيقونات"
    
    pattern = r'<button[^>]*>\s*<i\s+class="fas[^"]*"[^>]*>\s*</i>\s*</button>'
    matches = re.findall(pattern, content, re.DOTALL)
    
    if not matches:
        return (None, name, "لا توجد أزرار أيقونات فقط في القالب")
    
    bad_buttons = 0
    for btn in matches:
        if 'aria-label=' not in btn and 'title=' not in btn:
            bad_buttons += 1
    
    if bad_buttons > 0:
        return (False, name, f"وجد {bad_buttons} زر أيقونة بدون aria-label أو title")
    return (True, name, "جميع أزرار الأيقونات تحتوي aria-label أو title")

# ============================================================
# تشغيل الفحوصات على قالب واحد
# ============================================================
CHECKS = [
    check_01_xss_show_backend_errors,
    check_02_xss_show_popup,
    check_03_form_visible,
    check_04_paid_exceeds_total_check,
    check_05_html_comments_outside_script,
    check_06_loading_overlay,
    check_07_parseint_radix,
    check_08_duplicate_domcontentloaded,
    check_09_csrf_in_fetch,
    check_10_json_script_usage,
    check_11_escape_html_defined,
    check_12_iife_wrapper,
    check_13_setup_shipping_on_load,
    check_14_currency_hardcoded,
    check_15_aria_label_icon_buttons,
]

def run_checks_on_template(template_path):
    """تشغيل كل الفحوصات على قالب واحد"""
    try:
        with open(template_path, 'r', encoding='utf-8') as f:
            content = f.read()
    except Exception as e:
        print(f"  ✗ خطأ في قراءة الملف: {e}")
        return []
    
    results = []
    for check_func in CHECKS:
        result = check_func(content)
        results.append(result)
    return results

# ============================================================
# عرض التقرير لقالب واحد
# ============================================================
def print_report(results, template_name, template_path):
    """عرض تقرير القالب"""
    print(f"\n{'=' * 70}")
    print(f"  {template_name}")
    print(f"  المسار: {template_path}")
    print(f"{'=' * 70}")
    
    pass_count = 0
    fail_count = 0
    na_count = 0
    
    for status, name, message in results:
        if status is True:
            symbol = "✓"
            label = "PASS"
            pass_count += 1
        elif status is False:
            symbol = "✗"
            label = "FAIL"
            fail_count += 1
        else:
            symbol = "○"
            label = "N/A"
            na_count += 1
        
        print(f"  {symbol} {label:4} | {name}")
        print(f"         {message}")
    
    total = pass_count + fail_count
    score = 100 if total == 0 else (pass_count * 100) // total
    
    print(f"\n  {'-' * 60}")
    print(f"  PASS: {pass_count} | FAIL: {fail_count} | N/A: {na_count}")
    print(f"  النتيجة: {pass_count}/{total} ({score}%)")
    
    if fail_count == 0:
        print(f"  ✓ القالب سليم")
    else:
        print(f"  ✗ يوجد {fail_count} مشكلة تحتاج إصلاح")
    
    return pass_count, fail_count, na_count

# ============================================================
# الوظيفة الرئيسية
# ============================================================
def main():
    print("=" * 70)
    print("  فحص آلي شامل للقوالب — نظام POS")
    print("=" * 70)
    print("  المنهجية: تحليل ساكن (Static Analysis) لكل قالب")
    print("  عدد الفحوصات: 15 فحصاً لكل قالب")
    print("  عدد القوالب: 6 قوالب")
    print("=" * 70)
    
    base_dir = os.getcwd()
    print(f"\n  [1] مجلد العمل الحالي: {base_dir}")
    
    print(f"\n  [2] البحث عن القوالب في كل المجلدات الفرعية...")
    found_templates = find_all_templates(base_dir)
    
    if not found_templates:
        print(f"  ✗ لم يتم العثور على أي قالب")
        print(f"    تأكد من تشغيل السكربت من مجلد المشروع")
        return
    
    print(f"  ✓ تم العثور على {len(found_templates)} قالب:")
    for filename, path in found_templates.items():
        rel_path = os.path.relpath(path, base_dir)
        print(f"    - {filename}: {rel_path}")
    
    print(f"\n  [3] تشغيل الفحوصات...")
    total_pass = 0
    total_fail = 0
    total_na = 0
    template_results = {}
    
    for name, filename in TEMPLATES:
        if filename not in found_templates:
            print(f"\n{'=' * 70}")
            print(f"  {name}")
            print(f"  ✗ غير موجود")
            continue
        
        path = found_templates[filename]
        results = run_checks_on_template(path)
        p, f, n = print_report(results, name, path)
        total_pass += p
        total_fail += f
        total_na += n
        template_results[name] = (p, f, n)
    
    print(f"\n{'=' * 70}")
    print(f"  الملخص النهائي")
    print(f"{'=' * 70}")
    
    print(f"\n  {'القالب':<35} {'PASS':<8} {'FAIL':<8} {'النتيجة':<10}")
    print(f"  {'-' * 65}")
    
    for name, (p, f, n) in template_results.items():
        total = p + f
        score = "—" if total == 0 else f"{p}/{total}"
        status = "✓" if f == 0 else "✗"
        print(f"  {status} {name:<33} {p:<8} {f:<8} {score:<10}")
    
    print(f"\n  {'-' * 65}")
    total_checks = total_pass + total_fail
    overall_score = 100 if total_checks == 0 else (total_pass * 100) // total_checks
    print(f"  الإجمالي:                            {total_pass:<8} {total_fail:<8} {total_pass}/{total_checks} ({overall_score}%)")
    
    if total_fail == 0:
        print(f"\n  ✅ جميع القوالب سليمة")
    else:
        print(f"\n  ❌ يوجد {total_fail} مشكلة تحتاج إصلاح في القوالب")
    
    print(f"\n{'=' * 70}")

if __name__ == '__main__':
    main()