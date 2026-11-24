#!/usr/bin/env python
# -*- coding: utf-8 -*-
"""
make_tree.py - سكربت متقدم لطباعة شجرة مشروع Django
يدعم استثناءات ذكية ويحفظ النتيجة في ملف نصي.
"""
import sys
sys.stdout.reconfigure(encoding='utf-8')
import os
import sys
from pathlib import Path

# ============================================================
# الإعدادات
# ============================================================

# المجلد الجذر للمشروع (المجلد الذي يحتوي على manage.py)
ROOT_DIR = Path(__file__).resolve().parent

# اسم ملف الإخراج
OUTPUT_FILE = ROOT_DIR / "project-tree.txt"

# المجلدات المستثناة (لن تظهر في الشجرة)
EXCLUDED_DIRS = {
    "__pycache__",
    ".git",
    ".hg",
    ".svn",
    ".idea",
    ".vscode",
    ".mypy_cache",
    ".pytest_cache",
    ".ruff_cache",
    ".tox",
    ".venv",
    "venv",
    "env",
    "ENV",
    "accountenv",          # مجلد البيئة الافتراضية عندك
    "node_modules",
    "staticfiles",
    "media",
    "dist",
    "build",
    "*.egg-info",
    "htmlcov",
    "site-packages",
    "Lib",                 # من داخل البيئة الافتراضية
    "Include",
    "Scripts",
    "bin",
}

# الملفات المستثناة (لن تظهر في الشجرة)
EXCLUDED_FILES = {
    ".DS_Store",
    "Thumbs.db",
    "desktop.ini",
    "*.pyc",
    "*.pyo",
    "*.pyd",
    "*.log",
    "*.sqlite3",
    "db.sqlite3",
    ".env",
    ".env.*",
    "*.bak",
    "*.tmp",
    "*.swp",
}

# امتدادات نعتبرها ملفات مشروع مهمة (اختياري: لإظهارها فقط)
# اجعلها None لإظهار كل شيء غير مستثنى
INCLUDE_ONLY_EXTENSIONS = None
# مثال للاستخدام:
# INCLUDE_ONLY_EXTENSIONS = {".py", ".html", ".css", ".js", ".json", ".yml", ".yaml", ".txt", ".md", ".cfg", ".ini", ".toml"}


# ============================================================
# الدوال المساعدة
# ============================================================

def should_exclude_dir(name: str) -> bool:
    """تحديد ما إذا كان يجب استثناء مجلد"""
    if name in EXCLUDED_DIRS:
        return True
    # استثناء أي مجلد ينتهي بـ .egg-info
    if name.endswith(".egg-info"):
        return True
    return False


def should_exclude_file(name: str) -> bool:
    """تحديد ما إذا كان يجب استثناء ملف"""
    if name in EXCLUDED_FILES:
        return True
    # استثناء الامتدادات المحظورة
    for pattern in EXCLUDED_FILES:
        if pattern.startswith("*.") and name.endswith(pattern[1:]):
            return True
    # إذا كان هناك فلتر امتدادات
    if INCLUDE_ONLY_EXTENSIONS is not None:
        ext = os.path.splitext(name)[1].lower()
        if ext not in INCLUDE_ONLY_EXTENSIONS:
            return False  # لا نستثنيه هنا، بل نتحقق لاحقاً
    return False


def build_tree(
    directory: Path,
    prefix: str = "",
    is_last: bool = True,
    is_root: bool = True,
    lines: list = None,
) -> list:
    """
    بناء شجرة المجلدات بشكل متكرر بأسلوب يشبه أمر `tree`
    """
    if lines is None:
        lines = []

    if is_root:
        lines.append(f"{directory.name}/")
        entries = sorted(
            [e for e in directory.iterdir() if e.name not in EXCLUDED_DIRS],
            key=lambda e: (not e.is_dir(), e.name.lower()),
        )
    else:
        connector = "└── " if is_last else "├── "
        lines.append(f"{prefix}{connector}{directory.name}/")
        new_prefix = prefix + ("    " if is_last else "│   ")
        entries = sorted(
            [e for e in directory.iterdir() if e.name not in EXCLUDED_DIRS],
            key=lambda e: (not e.is_dir(), e.name.lower()),
        )
        prefix = new_prefix

    # فصل المجلدات عن الملفات
    dirs = [e for e in entries if e.is_dir() and not should_exclude_dir(e.name)]
    files = [e for e in entries if e.is_file() and not should_exclude_file(e.name)]

    # فلترة الملفات حسب الامتداد إن لزم
    if INCLUDE_ONLY_EXTENSIONS is not None:
        files = [
            f for f in files
            if os.path.splitext(f.name)[1].lower() in INCLUDE_ONLY_EXTENSIONS
        ]

    # طباعة المجلدات أولاً
    for i, d in enumerate(dirs):
        build_tree(
            d,
            prefix=prefix,
            is_last=(i == len(dirs) - 1),
            is_root=False,
            lines=lines,
        )

    # ثم الملفات
    for i, f in enumerate(files):
        is_last_file = (i == len(files) - 1)
        connector = "└── " if is_last_file else "├── "
        lines.append(f"{prefix}{connector}{f.name}")

    return lines


# ============================================================
# التنفيذ الرئيسي
# ============================================================

def main():
    print(f"🔍 فحص المجلد: {ROOT_DIR}")
    print(f"📁 اسم المشروع: {ROOT_DIR.name}")
    print("-" * 60)

    lines = build_tree(ROOT_DIR)
    tree_text = "\n".join(lines)

    # طباعة على الشاشة
    print(tree_text)

    # حفظ في ملف
    OUTPUT_FILE.write_text(tree_text, encoding="utf-8")
    print("-" * 60)
    print(f"✅ تم حفظ الشجرة في: {OUTPUT_FILE}")
    print(f"📊 عدد الأسطر: {len(lines)}")


if __name__ == "__main__":
    main()