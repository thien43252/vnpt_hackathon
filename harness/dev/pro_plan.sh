#!/bin/sh
# Các bước V Pro trước batch 100 task: sh /src/dev/pro_plan.sh <bước> [tên job]. Chấm xong bước này mới sang bước sau.
R="sh /src/dev/run.sh"; D=/var/lib/docker/volumes/vnpt_kit/_data
pick() { J=$1; shift; set -f; I=""; for t in "$@"; do I="$I -i $t*"; done; $R "$J" public 1 ${N:-2} $I; }
case "$1" in
  chu)    # đọc chữ viết tay
    export BASE=$(grep VNPTAI_BASE_URL $D/.env.key2 | cut -d= -f2-) KEY=$(grep VNPTAI_API_KEY $D/.env.key2 | cut -d= -f2-)
    PYTHONPATH=/tmp/hn/lib python3 /tmp/dev-keys/hw_eval.py ${2:-v-pro} 4 thang thang+ thang@2 tung_chu;;
  vidu)   $R ${2:-p1ex} examples 1 2;;
  x11)    pick ${2:-p1x} $(python3 -c "import json; print(*sorted(json.load(open('/tmp/dev-keys/x11.json'))))");;
  quet)   pick ${2:-p1s} d3.khoi-phuc-sao-luu.s0105 d3.ra-soat-du-lieu-ca-nhan.s0106 d3.don-thu-muc-chung.s0100 d5.ho-so-du-thau.s0101;;
  khac)   pick ${2:-p1k} d1.dieu-chinh-ton-kho.s0101 d2.cong-theo-thang.s0101 d2.duyet-thanh-toan-ncc.s0102 d4.hoa-don-viet-tay.s0102 d3.ra-soat-du-lieu-ca-nhan.s0105;;
  *) echo "bước: chu | vidu | x11 | quet | khac";;
esac
