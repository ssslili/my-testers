# GPT 真机测试

保留 run_test.cmd 的 API 流程。GPT 模式由当前 Codex 会话负责计划、读图、操作与判定，命令行只提供工具。无需 llm_key.txt。运行前确认 adb devices 和已安装包。依赖 Python、ADB 与已授权手机。

可直接向 Codex 提示「请按 GPT_MODE.md 执行录音机冒烟，使用新的批次名，逐条核验截图后生成报告」。

在仓库根目录执行，每次换一个 RUN 名。多设备时在 init 末尾追加序列号。

~~~cmd
run_gpt.cmd init demo01 testcases/recorder_gpt.md com.android.soundrecorder
run_gpt.cmd list demo01
run_gpt.cmd launch demo01
run_gpt.cmd snap demo01 TC-01
~~~

逐条读取步骤与预期。查看返回的 PNG，按当前截图实际分辨率计算坐标，执行 run_gpt.cmd tap demo01 X Y。每次关键状态变化后对相应用例 snap，等待计时变化再截图。不要沿用其他设备坐标。录音仅限测试现场，结束后只播放新条目，不改动历史文件。

用 run_gpt.cmd judge demo01 TC-01 PASS "实测内容" 记录真实观察。与预期不符用 FAIL，无法操作用 BLOCKED 并写明原因。不可根据截图存在直接判通过。命令不会自动请求模型。补充说明可写在 results/gpt_demo01/notes.md。

执行 run_gpt.cmd report demo01，查看 results/gpt_demo01/summary.md 与 findings.json。退出码 0 表示全部通过。报告复用 check_cases.py 并关闭 API 二次复核。截图可能含隐私，分享前请检查。
