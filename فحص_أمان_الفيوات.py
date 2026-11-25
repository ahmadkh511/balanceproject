# -*- coding: utf-8 -*-
# فحص_أمان_الفيوات.py  —  بند 4.7-ب — الإصدار 2
# فحص آلي شامل لأمان كل دوال العرض (Views) عبر تحليل ساكن AST.
# يكتشف كل ملفات views تلقائياً من تطبيقات المشروع ويطبق 12 فحصاً على كل دالة عرض.
#
# الفحوص الـ 12:
#   01 أمان: استخدام @csrf_exempt على العرض (حرج)
#   02 أمان: غياب حماية الدخول login_required / permission_required / Mixin (حرج)
#   03 أمان: SQL خام قابل للحقن — raw()/extra()/RawSQL/cursor.execute ديناميكي (حرج)
#   04 أمان: كتابة أو حذف في قاعدة البيانات دون حارس POST (حرج)
#   05 أمان: Open Redirect — توجيه من مدخلات الطلب مباشرة (حرج)
#   06 أمان: mark_safe على محتوى ديناميكي — XSS (حرج)
#   07 بيانات: تعدد عمليات الكتابة دون transaction.atomic (حرج)
#   08 مقاومة: objects.get دون معالجة DoesNotExist — انهيار 500 (تحسين)
#   09 مقاومة: int()/float() على مدخلات الطلب دون حماية ValueError (تحسين)
#   10 جودة: except عام (bare except) يبتلع الأخطاء (تحسين)
#   11 مالية: التحقق الخادمي من paid مقابل total (حرج — حارس انحدار)
#   12 أداء: استعلام قائمة دون Pagination/حد أقصى (معلوماتي — مراجعة يدوية)
#
# الوحدات المفحوصة:
#   * دوال العرض (FBV): كل دالة علوية معاملها الأول request.
#   * دوال مساعدة (Helpers): دوال علوية بلا معامل request — تُفحص بفحوص الجودة فقط.
#   * الكلاسات المبنية على Class-Based Views: تُفحص دوالها السلوكية get/post/...
#     مع مراعاة Mixins الأساسية في فحص الحماية.
#
# الميزات:
#   * حارس انحدار: يتحقق أن فيوت الفواتير (sale/purch create|edit|return) محمية
#     وذات حارس POST وatomic.
#   * لا يعتمد على Django إطلاقاً — يعمل حتى خارج بيئة المشروع.
#   * تقرير كامل يُحفظ في: تقرير_فحص_أمان_الفيوات.txt
#
# الاستخدام (من جذر المشروع حيث يوجد manage.py):
#     python manage.py shell -c "exec(open('فحص_أمان_الفيوات.py', encoding='utf-8-sig').read())"
#     أو مباشرة:
#     python فحص_أمان_الفيوات.py
#
# ملاحظة الإصدار 2: حُوِّلت التوثيقة النصية (docstring) إلى تعليقات #
# لأن علامات """ كانت تُفقد أحياناً عند نسخ الملف يدوياً فيتأثر تحليله.
import ast
import os
import re
import sys
import traceback
from datetime import datetime

try:
    sys.stdout.reconfigure(encoding='utf-8', errors='replace')
except Exception:
    pass

# مجلدات/ملفات تُستبعد من البحث
EXCLUDE_DIRS = {'accountenv', 'venv', '.venv', 'env', 'virtualenv', '__pycache__',
                '.git', '.idea', '.vscode', 'node_modules', 'migrations', 'staticfiles',
                'media', 'locale', 'scripts', 'Lib', 'lib', 'include', 'bin', 'share'}
MAX_DEPTH = 4

# ==================================================================
# أدوات AST
# ==================================================================
def dotted_name(node):
    """حل اسم نقطة كامل للعقدة: Invoice.objects.get → 'Invoice.objects.get'"""
    if isinstance(node, ast.Name):
        return node.id
    if isinstance(node, ast.Attribute):
        base = dotted_name(node.value)
        return (base + '.' + node.attr) if base else node.attr
    if isinstance(node, ast.Call):
        return dotted_name(node.func)
    if isinstance(node, ast.Subscript):
        return dotted_name(node.value)
    return ''


def last_attr(d):
    return d.rsplit('.', 1)[-1] if d else ''


def build_parents(tree):
    m = {}
    for p in ast.walk(tree):
        for c in ast.iter_child_nodes(p):
            m[id(c)] = p
    return m


def ancestors(node, parents):
    cur = parents.get(id(node))
    while cur is not None:
        yield cur
        cur = parents.get(id(cur))


def arg_names(node):
    try:
        a = node.args
        names = [x.arg for x in (a.posonlyargs + a.args + a.kwonlyargs)]
        if a.vararg:
            names.append(a.vararg.arg)
        if a.kwarg:
            names.append(a.kwarg.arg)
        return names
    except Exception:
        return []


# عمليات الكتابة في قاعدة البيانات (للتمييز: update تُحسب فقط إذا كانت queryset)
WRITE_ALWAYS = {'save', 'delete', 'create', 'bulk_create', 'get_or_create', 'update_or_create'}


def is_write_call(d):
    if not d:
        return False
    last = last_attr(d)
    if last in WRITE_ALWAYS:
        return True
    if last == 'update':
        # dict.update شائعة — تحسب كتابةً فقط إذا كانت على queryset
        return ('objects' in d) or ('.filter' in d) or ('.exclude' in d)
    return False


AUTH_DECOS = {'login_required', 'permission_required', 'user_passes_test',
              'staff_member_required', 'superuser_required'}
AUTH_MIXINS = {'LoginRequiredMixin', 'PermissionRequiredMixin', 'UserPassesTestMixin',
               'SuperuserRequiredMixin', 'StaffMemberRequiredMixin'}
AUTH_PATTERNS = ('is_authenticated', 'is_staff', 'is_superuser', 'has_perm',
                 'permission_classes')
REDIRECT_FUNCS = {'redirect', 'HttpResponseRedirect', 'HttpResponsePermanentRedirect'}
CBV_METHODS = ('get', 'post', 'put', 'patch', 'delete', 'head', 'options',
               'dispatch', 'form_valid', 'form_invalid')


def _line_of(file_lines, node):
    ln = getattr(node, 'lineno', 0)
    if 1 <= ln <= len(file_lines):
        return file_lines[ln - 1].strip()[:160]
    return ''


# ==================================================================
# اكتشاف ملفات الفيوات
# ==================================================================
def discover_view_files(cwd):
    files = []
    for root, dirnames, filenames in os.walk(cwd):
        rel = os.path.relpath(root, cwd)
        if rel == '.':
            rel = ''
        depth = 0 if not rel else rel.count(os.sep)
        if depth >= MAX_DEPTH:
            dirnames[:] = []
            continue
        base = os.path.basename(root)
        if base in EXCLUDE_DIRS or base.startswith('.'):
            dirnames[:] = []
            continue
        dirnames[:] = [d for d in dirnames
                       if d not in EXCLUDE_DIRS and not d.startswith('.')]
        if base == 'views':
            for f in filenames:
                if f.endswith('.py') and f != '__init__.py':
                    files.append(os.path.join(root, f))
            continue
        for f in filenames:
            if f.endswith('.py') and 'view' in f.lower():
                files.append(os.path.join(root, f))
    return sorted(set(files))


# ==================================================================
# جمع الوحدات (دوال عرض / دوال مساعدة / كلاسات CBV)
# ==================================================================
def collect_units(path, src, tree):
    file_lines = src.splitlines()
    units = []
    parents = build_parents(tree)

    def make_unit(node, kind, name, class_node=None):
        ln = getattr(node, 'lineno', 1)
        end = getattr(node, 'end_lineno', ln) or ln
        usrc = '\n'.join(file_lines[ln - 1:end])
        decos = []
        for d in getattr(node, 'decorator_list', []):
            dn = dotted_name(d.func if isinstance(d, ast.Call) else d)
            if dn:
                decos.append(dn)
        bases = []
        if class_node is not None:
            for b in class_node.bases:
                bn = dotted_name(b)
                if bn:
                    bases.append(bn)
        return {
            'kind': kind,                # view / helper / cbv_method / cbv
            'name': name,
            'path': path,
            'lineno': ln,
            'src': usrc,
            'file_lines': file_lines,
            'node': node,
            'calls': [c for c in ast.walk(node) if isinstance(c, ast.Call)],
            'decos': decos,
            'bases': bases,
            'parents': parents,
            'class_node': class_node,
        }

    for node in tree.body:
        if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef)):
            names = arg_names(node)
            kind = 'view' if ('request' in names) else 'helper'
            units.append(make_unit(node, kind, node.name))
        elif isinstance(node, ast.ClassDef):
            bases = [dotted_name(b) for b in node.bases if dotted_name(b)]
            is_form = any(last_attr(b).endswith(('Form', 'ModelForm'))
                          and 'View' not in b and 'Mixin' not in b for b in bases)
            method_nodes = [n for n in node.body
                            if isinstance(n, (ast.FunctionDef, ast.AsyncFunctionDef))
                            and n.name in CBV_METHODS]
            is_cbv = (any(('View' in last_attr(b)) or ('Mixin' in b) for b in bases)
                      or bool(method_nodes)) and not is_form
            if not is_cbv:
                continue
            class_src = '\n'.join(file_lines[node.lineno - 1:(node.end_lineno or node.lineno)])
            if method_nodes:
                for m in method_nodes:
                    u = make_unit(m, 'cbv_method', '%s.%s' % (node.name, m.name),
                                  class_node=node)
                    u['class_src'] = class_src
                    units.append(u)
            else:
                u = make_unit(node, 'cbv', node.name, class_node=node)
                u['class_src'] = class_src
                u['calls'] = [c for c in ast.walk(node) if isinstance(c, ast.Call)]
                units.append(u)
    return units


# ==================================================================
# أدوات مشتركة للفحوص
# ==================================================================
def _decos_last(unit):
    return {last_attr(d) for d in unit['decos']}


def _post_guarded_global(unit):
    """حارس POST على مستوى الوحدة كلها (ديكوريتور أو نمط != 'POST' مع return)."""
    decos = _decos_last(unit)
    if 'require_POST' in decos:
        return True
    if unit['kind'] == 'cbv_method':
        meth = unit['name'].rsplit('.', 1)[-1]
        if meth in ('post', 'put', 'patch', 'delete', 'form_valid'):
            return True
    if re.search(r"request\.method\s*!=\s*['\"]POST['\"]", unit['src']):
        return True
    return False


def _write_guarded(unit, call):
    """هل عملية الكتابة داخل فرع if يحتوي POST؟"""
    for anc in ancestors(call, unit['parents']):
        if isinstance(anc, ast.If):
            txt = _line_of(unit['file_lines'], anc)
            if any(m in txt for m in ('POST', 'PUT', 'PATCH', 'DELETE')):
                return True
    return False


def _refs_request(node):
    return any(isinstance(s, ast.Name) and s.id == 'request'
               for s in ast.walk(node))


def _request_var_names(unit):
    """أسماء المتغيرات التي أُسندت من request مباشرة (لرصد int(paid))."""
    out = set()
    for n in ast.walk(unit['node']):
        if isinstance(n, (ast.Assign, ast.AnnAssign)):
            val = getattr(n, 'value', None)
        elif isinstance(n, ast.AugAssign):
            val = getattr(n, 'value', None)
        else:
            continue
        if val is None:
            continue
        if _refs_request(val):
            tgts = []
            if isinstance(n, ast.Assign):
                tgts = n.targets
            elif isinstance(n, ast.AnnAssign) and n.target:
                tgts = [n.target]
            for t in tgts:
                if isinstance(t, ast.Name):
                    out.add(t.id)
                elif isinstance(t, ast.Tuple):
                    out |= {e.id for e in t.elts if isinstance(e, ast.Name)}
    return out


def _in_try(call, parents):
    return any(isinstance(a, ast.Try) for a in ancestors(call, parents))


def _handler_mentions(try_node, file_lines, keyword):
    for h in try_node.handlers:
        if h.type is None:
            if keyword == '':
                return True
            continue
        txt = _line_of(file_lines, h.type)
        if keyword in txt:
            return True
    return False


# ==================================================================
# الفحوص الـ 12 — كل فحص يعيد (status, details)
# status: pass / fail / na / info
# ==================================================================
def c1_csrf_exempt(unit):
    """فحص 1: استخدام csrf_exempt (إلغاء حماية CSRF)"""
    hits = []
    hay = unit['src']
    if unit.get('class_src'):
        hay = hay + '\n' + unit['class_src']
    for i, ln in enumerate(hay.splitlines(), 1):
        if 'csrf_exempt' in ln:
            hits.append((unit['lineno'] + i - 1, ln.strip()[:160]))
    return ('fail' if hits else 'pass'), hits


def c2_auth(unit):
    """فحص 2: حماية الدخول login_required / permission / Mixin"""
    if unit['kind'] == 'helper':
        return 'na', []
    decos = _decos_last(unit)
    if decos & AUTH_DECOS:
        return 'pass', []
    hay = unit['src']
    if unit.get('class_src'):
        hay = hay + '\n' + unit['class_src']
    if any('Mixin' in b for b in unit['bases']) and any(
            b.split('.')[0] in AUTH_MIXINS for b in unit['bases']):
        return 'pass', []
    if any(p in hay for p in AUTH_PATTERNS):
        return 'pass', []
    return 'fail', [(0, 'لا يوجد login_required / permission_required / AuthMixin')]


def c3_sql(unit):
    """فحص 3: SQL خام قابل للحقن"""
    fails, found = [], False
    for call in unit['calls']:
        d = dotted_name(call.func)
        if not d:
            continue
        last = last_attr(d)
        if last == 'raw' and '.objects' in d:
            found = True
            args = call.args
            if not args or not isinstance(args[0], ast.Constant):
                fails.append((call.lineno, 'objects.raw() باستعلام ديناميكي'))
        elif last == 'extra' and '.objects' in d:
            found = True
            fails.append((call.lineno, 'objects.extra() — مهملة وخطر SQL'))
        elif last == 'RawSQL':
            found = True
            fails.append((call.lineno, 'استخدام RawSQL'))
        elif last == 'execute' and 'cursor' in d.lower():
            found = True
            args = call.args
            if not args or not isinstance(args[0], ast.Constant):
                fails.append((call.lineno, 'cursor.execute() باستعلام ديناميكي (غير ثابت)'))
    if not found:
        return 'na', []
    return ('fail' if fails else 'pass'), fails


def c4_post_guard(unit):
    """فحص 4: كتابة/حذف في قاعدة البيانات دون حارس POST"""
    if unit['kind'] == 'helper':
        return 'na', []
    writes = [c for c in unit['calls'] if is_write_call(dotted_name(c.func))]
    if not writes:
        return 'na', []
    fails = []
    if _post_guarded_global(unit):
        return 'pass', []
    for call in writes:
        if _write_guarded(unit, call):
            continue
        d = dotted_name(call.func)
        fails.append((call.lineno, 'كتابة (%s) دون حارس POST — تنفذ عبر GET أيضاً' % last_attr(d)))
    return ('fail' if fails else 'pass'), fails


def c5_open_redirect(unit):
    """فحص 5: Open Redirect — توجيه من مدخلات الطلب"""
    fails, found = [], False
    for call in unit['calls']:
        d = dotted_name(call.func)
        base = d.split('.')[0] if d else ''
        if base not in REDIRECT_FUNCS and d not in REDIRECT_FUNCS:
            continue
        found = True
        if call.args and not isinstance(call.args[0], ast.Constant) and _refs_request(call.args[0]):
            fails.append((call.lineno, 'توجيه من مدخلات الطلب مباشرة (open redirect)'))
    if not found:
        return 'na', []
    return ('fail' if fails else 'pass'), fails


def c6_mark_safe(unit):
    """فحص 6: mark_safe على محتوى ديناميكي"""
    fails, found = [], False
    for call in unit['calls']:
        d = dotted_name(call.func)
        if last_attr(d) != 'mark_safe':
            continue
        found = True
        if any(not isinstance(a, ast.Constant) for a in call.args):
            fails.append((call.lineno, 'mark_safe على قيمة ديناميكية (XSS)'))
    if not found:
        return 'na', []
    return ('fail' if fails else 'pass'), fails


def c7_atomic(unit):
    """فحص 7: تعدد عمليات الكتابة دون transaction.atomic"""
    writes = [c for c in unit['calls'] if is_write_call(dotted_name(c.func))]
    if len(writes) < 2:
        return 'na', []
    if re.search(r'\batomic\b', unit['src']):
        return 'pass', []
    return 'fail', [(0, '%d عمليات كتابة دون transaction.atomic (خطر بيانات ناقصة)' % len(writes))]


def c8_get_404(unit):
    """فحص 8: objects.get دون معالجة DoesNotExist"""
    gets = []
    for call in unit['calls']:
        d = dotted_name(call.func)
        if d and last_attr(d) == 'get' and ('objects' in d):
            gets.append(call)
    if not gets:
        return 'na', []
    fails = []
    for call in gets:
        protected = False
        for anc in ancestors(call, unit['parents']):
            if isinstance(anc, ast.Try):
                if _handler_mentions(anc, unit['file_lines'], 'DoesNotExist'):
                    protected = True
                    break
        if not protected:
            fails.append((call.lineno, _line_of(unit['file_lines'], call)))
    return ('fail' if fails else 'pass'), fails


def c9_int_float(unit):
    """فحص 9: int()/float() على مدخلات الطلب دون حماية ValueError"""
    req_vars = _request_var_names(unit)
    fails, found = [], False
    for call in unit['calls']:
        f = call.func
        if not (isinstance(f, ast.Name) and f.id in ('int', 'float')):
            continue
        refs = False
        for a in call.args:
            for s in ast.walk(a):
                if isinstance(s, ast.Name) and (s.id == 'request' or s.id in req_vars):
                    refs = True
                    break
            if refs:
                break
        if not refs:
            continue
        found = True
        if not _in_try(call, unit['parents']):
            fails.append((call.lineno, _line_of(unit['file_lines'], call)))
    if not found:
        return 'na', []
    return ('fail' if fails else 'pass'), fails


def c10_bare_except(unit):
    """فحص 10: except عام يبتلع الأخطاء"""
    handlers = [h for h in ast.walk(unit['node']) if isinstance(h, ast.ExceptHandler)]
    if not handlers:
        return 'na', []
    fails = []
    for h in handlers:
        if h.type is None:
            fails.append((h.lineno, _line_of(unit['file_lines'], h)))
    return ('fail' if fails else 'pass'), fails


def c11_paid_guard(unit):
    """فحص 11: التحقق الخادمي من paid مقابل total (حارس انحدار)"""
    if unit['kind'] == 'helper':
        return 'na', []
    src = unit['src']
    paid_in = re.search(
        r"(?:request\.POST\.get|request\.GET\.get|cleaned_data\.get)"
        r"\(\s*['\"]paid", src, re.I)
    if not paid_in or not re.search(r'\btotal\b', src, re.I):
        return 'na', []
    guard = re.search(
        r'paid\w*\s*(?:>=|<=|>|<)\s*[A-Za-z_.]*total'
        r'|total\w*\s*(?:>=|<=|>|<)\s*[A-Za-z_.]*paid',
        src, re.I)
    if guard:
        return 'pass', []
    return 'fail', [(0, 'يوجد إدخال paid دون فحص خادمي paid مقابل total')]


def c12_unbounded(unit):
    """فحص 12 (معلوماتي): استعلام قائمة دون Pagination/حد أقصى"""
    name = unit['name']
    listish = re.search(r'(list|report|index|search|dashboard|filter)', name, re.I)
    src = unit['src']
    if unit.get('class_src'):
        src = src + '\n' + unit['class_src']
    bounded = ('paginate' in src.lower() or 'Paginator' in src or '[:' in src)
    if not listish:
        return 'na', []
    if bounded:
        return 'pass', []
    return 'info', [(0, 'استعلام قائمة دون Pagination/حد — راجع يدوياً')]


CHECKS = [
    (1, 'أمان: csrf_exempt على العرض', c1_csrf_exempt, True),
    (2, 'أمان: حماية الدخول (login/permission)', c2_auth, True),
    (3, 'أمان: SQL خام قابل للحقن', c3_sql, True),
    (4, 'أمان: كتابة/حذف دون حارس POST', c4_post_guard, True),
    (5, 'أمان: Open Redirect من مدخلات الطلب', c5_open_redirect, True),
    (6, 'أمان: mark_safe على محتوى ديناميكي', c6_mark_safe, True),
    (7, 'بيانات: تعدد الكتابات دون transaction.atomic', c7_atomic, True),
    (8, 'مقاومة: objects.get دون معالجة DoesNotExist', c8_get_404, False),
    (9, 'مقاومة: int/float على مدخلات الطلب دون حماية', c9_int_float, False),
    (10, 'جودة: except عام يبتلع الأخطاء', c10_bare_except, False),
    (11, 'مالية: التحقق الخادمي paid مقابل total', c11_paid_guard, True),
    (12, 'أداء: استعلام قائمة دون حد (معلوماتي)', c12_unbounded, False),
]
CRITICAL_CHECKS = {cid for cid, _n, _f, crit in CHECKS if crit}

# حارس الانحدار: وحدات الفواتير يجب أن تكون محمية وبحارس POST وatomic
REGRESSION_RE = re.compile(
    r'(sale|purch|invoice|customer|supplier|item|stock)', re.I)
REGRESSION_ACTION_RE = re.compile(
    r'(create|save|edit|update|return|delete|form|add)', re.I)


def kind_label(unit):
    return {
        'view': 'دالة عرض',
        'helper': 'دالة مساعدة',
        'cbv_method': 'دالة CBV',
        'cbv': 'كلاس CBV',
    }[unit['kind']]


# ==================================================================
# التشغيل والتقرير
# ==================================================================
def main():
    lines = []

    def out(s=''):
        lines.append(s)
        try:
            print(s)
        except Exception:
            pass

    def save_report():
        rp = os.path.join(os.getcwd(), 'تقرير_فحص_أمان_الفيوات.txt')
        try:
            with open(rp, 'w', encoding='utf-8') as fh:
                fh.write('\n'.join(lines))
            return rp
        except Exception as e:
            out('تعذر حفظ ملف التقرير: %s' % e)
            return None

    out('=' * 66)
    out('  فحص أمان الفيوات الشامل — نظام POS (بند 4.7-ب — الإصدار 1)')
    out('  المنهجية: تحليل ساكن AST لكل دالة عرض')
    out('  عدد الفحوصات: %d فحصاً لكل وحدة' % len(CHECKS))
    out('  التاريخ: ' + datetime.now().strftime('%Y-%m-%d %H:%M:%S'))
    out('=' * 66)
    out('')
    out('  [1] مجلد العمل الحالي: ' + os.getcwd())
    out('')
    out('  [2] البحث عن ملفات الفيوات...')
    files = discover_view_files(os.getcwd())
    if not files:
        out('  ✗ FAIL: لم يتم العثور على ملفات views.py — شغّل السكربت من جذر المشروع.')
        save_report()
        return
    out('  ✓ تم العثور على %d ملف فيوات:' % len(files))
    for f in files:
        out('    - ' + f)
    out('')

    # ---------- قراءة وجمع الوحدات ----------
    units = []
    broken_files = []
    for path in files:
        try:
            with open(path, 'r', encoding='utf-8-sig', errors='replace') as fh:
                src = fh.read()
        except Exception as e:
            broken_files.append((path, 'فشل القراءة: %s' % e))
            continue
        try:
            tree = ast.parse(src)
        except SyntaxError as e:
            broken_files.append((path, 'SyntaxError سطر %s: %s' % (e.lineno, e.msg)))
            continue
        us = collect_units(path, src, tree)
        units.extend(us)
        out('    · %s → %d وحدة (دوال عرض/مساعدة/CBV)' % (os.path.basename(path), len(us)))
    out('')

    if broken_files:
        out('  ⚠ ملفات لم تُحلَّل:')
        for p, why in broken_files:
            out('    - %s (%s)' % (p, why))
        out('')

    if not units:
        out('  ✗ FAIL: لم يتم العثور على أي دالة عرض قابلة للتحليل.')
        save_report()
        return

    out('  [3] تشغيل الفحوص...')
    out('')

    # ---------- فحص كل وحدة ----------
    results = {}
    for unit in units:
        out('=' * 66)
        out('  %s: %s' % (kind_label(unit), unit['name']))
        out('  المسار: %s (السطر %d)' % (unit['path'], unit['lineno']))
        out('=' * 66)
        st_map = {}
        for cid, name, fn, _crit in CHECKS:
            try:
                st, det = fn(unit)
            except Exception as e:
                st, det = 'na', [(0, 'استثناء أثناء الفحص: %s' % e)]
            st_map[cid] = (st, det)
        results[unit['name']] = (unit, st_map)

        n_pass = sum(1 for cid, _n, _f, _c in CHECKS if st_map[cid][0] == 'pass')
        n_fail = sum(1 for cid, _n, _f, _c in CHECKS if st_map[cid][0] == 'fail')
        n_na = sum(1 for cid, _n, _f, _c in CHECKS if st_map[cid][0] == 'na')
        n_info = sum(1 for cid, _n, _f, _c in CHECKS if st_map[cid][0] == 'info')
        applicable = n_pass + n_fail

        for cid, name, _fn, _crit in CHECKS:
            st, det = st_map[cid]
            if st == 'pass':
                out('  ✓ PASS | %s' % name)
            elif st == 'fail':
                out('  ✗ FAIL | %s' % name)
            elif st == 'info':
                out('  ⓘ INFO | %s' % name)
            else:
                out('  ○ N/A  | %s' % name)
            det_sorted = sorted(det, key=lambda x: x[0])
            for ln, snippet in det_sorted[:4]:
                if ln:
                    out('         سطر %s: %s' % (ln, snippet))
                else:
                    out('         %s' % snippet)
            if len(det) > 4:
                out('         ... و %d حالات أخرى' % (len(det) - 4))
        out('  ' + '-' * 60)
        out('  PASS: %d | FAIL: %d | N/A: %d%s' % (
            n_pass, n_fail, n_na,
            ' | INFO: %d' % n_info if n_info else ''))
        out('  النتيجة: %d/%d (%d%%)' % (
            n_pass, applicable, 100 if not applicable else int(n_pass * 100 / applicable)))
        if n_fail == 0:
            out('  ✓ الوحدة سليمة')
        else:
            n_crit = sum(1 for cid, _n, _f, crit in CHECKS
                         if st_map[cid][0] == 'fail' and crit)
            out('  ⚠ تحتاج إصلاح%s' % (' (حرج: %d)' % n_crit if n_crit else ''))
        out('')

    # ---------- تكرار الفشل حسب الفحص ----------
    out('  [4] تكرار الفشل حسب الفحص (عدد الوحدات المتأثرة)')
    out('  ' + '-' * 60)
    for cid, name, _fn, _crit in CHECKS:
        n = sum(1 for _u, sm in results.values() if sm[cid][0] == 'fail')
        if n:
            out('  فحص %02d (%s): %d وحدة' % (cid, name, n))
    out('')

    # ---------- أولوية الإصلاح ----------
    broken_units = [(u, sm) for u, sm in results.values()
                    if any(sm[cid][0] == 'fail' for cid, _n, _f, _c in CHECKS)]
    if broken_units:
        out('  [5] أولوية الإصلاح (الحرج أولاً)')
        out('  ' + '-' * 60)
        broken_units.sort(key=lambda x: (
            -sum(1 for cid, _n, _f, crit in CHECKS
                 if x[1][cid][0] == 'fail' and crit),
            len(x[1])))
        for u, sm in broken_units:
            ids = ','.join(str(cid) for cid, _n, _f, _c in CHECKS
                           if sm[cid][0] == 'fail')
            n_crit = sum(1 for cid, _n, _f, crit in CHECKS
                         if sm[cid][0] == 'fail' and crit)
            tag = '[حرج]  ' if n_crit else '[تحسين]'
            out('  %s %s — الفحوص الفاشلة: %s' % (tag, u['name'], ids))
        out('')

    # ---------- حارس الانحدار ----------
    out('  [6] حارس الانحدار: وحدات الفواتير (create/edit/return)')
    out('  ' + '-' * 60)
    reg_units = [u for u in results
                 if REGRESSION_RE.search(u) and REGRESSION_ACTION_RE.search(u)]
    if not reg_units:
        out('  لا توجد وحدات فواتير مطابقة للنمط (راجع الأسماء يدوياً).')
    n_reg_bad = 0
    for name in reg_units:
        u, sm = results[name]
        problems = []
        if sm[2][0] == 'fail':
            problems.append('حماية الدخول')
        if sm[4][0] == 'fail':
            problems.append('حارس POST')
        if sm[7][0] == 'fail':
            problems.append('transaction.atomic')
        if sm[11][0] == 'fail':
            problems.append('فحص paid/total الخادمي')
        if problems:
            n_reg_bad += 1
            out('  ✗ %s: انحدار! (%s)' % (name, '، '.join(problems)))
        else:
            out('  ✓ %s: لا انحدار' % name)
    out('')

    # ---------- الخلاصة ----------
    total_pass = sum(sum(1 for cid, _n, _f, _c in CHECKS if sm[cid][0] == 'pass')
                     for _u, sm in results.values())
    total_fail = sum(sum(1 for cid, _n, _f, _c in CHECKS if sm[cid][0] == 'fail')
                     for _u, sm in results.values())
    total_na = sum(sum(1 for cid, _n, _f, _c in CHECKS if sm[cid][0] == 'na')
                   for _u, sm in results.values())
    out('=' * 66)
    out('  الملخص النهائي')
    out('=' * 66)
    out('  الوحدة                                PASS     FAIL     النتيجة')
    out('  ' + '-' * 64)
    clean = 0
    for name, (u, sm) in results.items():
        nf = sum(1 for cid, _n, _f, _c in CHECKS if sm[cid][0] == 'fail')
        npp = sum(1 for cid, _n, _f, _c in CHECKS if sm[cid][0] == 'pass')
        mark = '✓' if nf == 0 else '✗'
        if nf == 0:
            clean += 1
        out('  %s %-36s %-8d %-8d %d/%d' % (mark, name[:36], npp, nf, npp, npp + nf))
    out('  ' + '-' * 60)
    out('  الإجمالي: PASS=%d | FAIL=%d | N/A=%d عبر %d وحدة'
        % (total_pass, total_fail, total_na, len(results)))
    out('  وحدات نظيفة: %d من %d — وحدات تحتاج إصلاح: %d'
        % (clean, len(results), len(results) - clean))
    if n_reg_bad:
        out('  ⚠ حارس الانحدار: %d وحدة فواتير بها انحدار' % n_reg_bad)
    else:
        out('  ✓ حارس الانحدار: لا انحدار في وحدات الفواتير')
    rp = save_report()
    if rp:
        out('  التقرير الكامل محفوظ في: %s' % rp)
    out('=' * 66)


try:
    main()
except Exception:
    print('انكسار غير متوقع في السكربت:')
    traceback.print_exc()