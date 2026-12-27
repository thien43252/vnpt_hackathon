#!/bin/sh
# Chạy lần lượt các nhóm task public không dùng màn hình: sh /src/dev/nhom.sh <tiền tố job> <song song> <nhóm>...   (nhóm: d1 d2 d3 d4 d5 d6)
T=/var/lib/docker/volumes/vnpt_kit/_data/kit/tasks/public; P=$1; N=$2; shift 2
set -f
for g in "$@"; do
  I=""
  for t in $(ls $T | grep "^$g\."); do
    # bỏ task màn hình: có gui.local hoặc DISPLAY trong đề
    grep -qE "http://gui\.|DISPLAY=:" $T/$t/instruction.md || I="$I -i $t"
  done
  sh /src/dev/run.sh $P$g public 1 $N $I > /tmp/$P$g.plan 2>&1
done
