"""Chỉ dùng khi phát triển với SimAgent: gọi `track2 run` như thường nhưng nới giới hạn thời gian bên ngoài gấp 4,
vì SimAgent tự giữ đồng hồ 570 giây và không tính thời gian chờ hạn mức phút của key. Batch nộp luôn dùng lệnh track2 gốc."""
import sys

from track2 import cli

sys.exit(cli.main(sys.argv[1:], exec_harbor=lambda args, cwd, env: cli.run_harbor([*args, "--agent-timeout-multiplier", "4"], cwd, env)))
