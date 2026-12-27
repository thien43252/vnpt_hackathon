#!/bin/sh
# sh /src/dev/run.sh <tên job> <đường dẫn task> <số lượt mỗi task> <song song> [cờ thêm cho track2 run...]
# SMALL=v-flash (hoặc v-swift): dùng model nhỏ cho mọi vai trò, không gọi V Pro.
# Mặc định chạy dưới giới hạn giả lập của vòng 2 (simagent.py); AGENT=vharness.agent:VAgent để bỏ giả lập.
# KEYNO=2 (mặc định): key thứ hai, được dùng tới 100% hạn mức ngày. KEYNO=1: key gốc trong .env.team, từ 27/12 người dùng cho dùng tối đa 25% mỗi model (canh dừng ở 24% để không vượt).
D=/var/lib/docker/volumes/vnpt_kit/_data; cd $D/kit
J=$1; P=$2; K=$3; N=$4; shift 4
KEYNO=${KEYNO:-2}; M=${SMALL:-v-pro}; touch $D/key2_jobs
if [ "$KEYNO" = 2 ]; then PRE=k2_; CAP=97; ENVF=$D/.env.key2; else PRE=; CAP=24; ENVF=$D/kit/.env.team; fi
# Khóa: tệp chứa ngày (khóa trong ngày đó) hoặc chữ "luon" (khóa đến khi xóa tệp).
L=$(cat $D/$PRE$M"_lock" 2>/dev/null)
if [ "$(cat $D/mo_khoa 2>/dev/null)" = "$(TZ=UTC-7 date +%F)" ]; then L=; fi      # mo_khoa chứa ngày hôm nay: mọi chốt ngừng tác dụng đến 00:00
if [ "$L" = luon ] || [ "$L" = "$(TZ=UTC-7 date +%F)" ]; then echo "$M đang khóa ($D/$PRE${M}_lock: $L). Không chạy."; exit 1; fi
C=$M; if [ "$KEYNO" = 1 ]; then C="v-pro v-flash v-swift"; fi      # key 1: canh cả ba model
for m in $C; do
  if ! cat /proc/[0-9]*/cmdline 2>/dev/null | tr '\0' ' ' | grep -q "guard.py $CAP $m $KEYNO"; then setsid nohup python3 /src/dev/guard.py $CAP $m $KEYNO > /tmp/guard_$m$KEYNO.out 2>&1 & sleep 1; fi
done
if [ "$KEYNO" = 2 ]; then echo "$J" >> $D/key2_jobs; fi
if [ -n "$SMALL" ]; then set -- --ak model=$SMALL --ak gui_model=$SMALL --ak review_model=$SMALL --ak read_model=$SMALL "$@"; fi
AGENT=${AGENT:-vdev.simagent:SimAgent}
# SimAgent không tính thời gian chờ hạn mức phút của key vào 570 giây (vòng 2 có hạn mức riêng cho từng task), nên cần nới giới hạn bên ngoài
T2=track2; case $AGENT in *SimAgent) T2="python /src/dev/track2_dev.py";; esac
$T2 run -p tasks/$P --agent-import-path $AGENT -k $K -n $N --job-name $J --env-file $ENVF "$@" > /tmp/$J.out 2>&1 || tail -30 /tmp/$J.out
python /src/dev/score.py jobs/$J
