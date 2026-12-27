#!/bin/sh
# Đóng thư viện Python 3.12 linux/amd64 mà harness mang vào container task (vòng 2 không có PyPI)
set -e
T=$(mktemp -d)
pip install -q --root-user-action=ignore --no-compile --only-binary=:all: --platform manylinux2014_x86_64 --platform manylinux_2_28_x86_64 --python-version 3.12 --target "$T/lib" \
  openpyxl==3.1.5 pandas==2.2.3 numpy==2.1.3 pypdf==5.1.0 python-docx==1.1.2 pillow==11.0.0 requests==2.32.3 beautifulsoup4==4.12.3 lxml==5.3.0
find "$T/lib" -type d \( -name tests -o -name __pycache__ \) -prune -exec rm -rf {} +
tar -C "$T" -czf /src/vharness/assets/libs.tar.gz lib
rm -rf "$T"; ls -la /src/vharness/assets
