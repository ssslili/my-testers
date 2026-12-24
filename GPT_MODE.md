# GPT 真机模式

**分级任务请先读 [README](README.md)。** 新入口为 plan LEVEL PACKAGE 和 start RUN LEVEL PACKAGE。L0 只验接入，L1～L3 累计选例，L4 使用 observe、discover 和 finish。所有分级批次执行 verify RUN，不要加 --recorder。下方为原 init 流程。

把以下请求交给具备终端、截图查看与 ADB 权限的 Agent 即可。命令行提供设备工具，由会话读图决策。

> 请从 https://github.com/ssslili/my-testers 克隆项目，按 AGENTS.md 自主部署，用 GPT 模式执行 Android 测试机的完整录音机冒烟测试。允许短时录音和回放新文件，保留历史数据，验证报告并返回结果。

## 标准流程（PowerShell）

以下用 demo01 表示新批次。每次换一个唯一名称，只用字母、数字、下划线、短横线。终端中按实际情况逐条运行。可用 python scripts/cases/gpt.py 代替 .\run_gpt.cmd。

~~~powershell
python bootstrap.py
.\run_gpt.cmd init demo01 testcases/recorder_gpt.md com.android.soundrecorder
.\run_gpt.cmd info demo01
.\run_gpt.cmd list demo01
.\run_gpt.cmd launch demo01
.\run_gpt.cmd snapshot demo01 TC-01
~~~

init 多机时末尾加序列号。snapshot 输出 PNG、可用时的 XML 和控件信息。动态界面用 snap 快速截 PNG，避免等待 UI 空闲。若界面树缺失、滞后或不匹配，以最新 PNG 为准。使用会话图片查看能力打开截图。若本机文件读取受到限制，可用获授权的本机 Python 直接读取本批 PNG 交给会话查看。缩放预览后须按实际宽高分别换算坐标。

|步骤|操作与观察|PASS 所需截图下限|
|---|---|---|
|TC-01|确认录音列表与开始按钮，记住原首项以辨认新增文件。|1|
|TC-02|点开始。若有权限弹窗，按授权范围处理。录制中间隔约 2 秒截两张，确认计时递增，记录数值。|2|
|TC-03|点击暂停，稳定后取图，至少等 2 秒再取图，确认两次计时相同。恢复后再等约 2 秒取第三张，确认计时增长。|3|
|TC-04|停止后拍保存弹窗，点击 Save 或保存，拍列表，核对新条目及非零时长。自动保存机型可取停止前与列表图。|2|
|TC-05|只播放刚新增的条目，间隔约 2 秒取两张播放进度图，及时暂停或确认播放结束。|2|

以上为连续场景。为缩短录音时间，可把已确认的动作与 wait、snap 在同一终端中顺序执行，命令失败立即停下检查。每步判定依据来自本次真实证据。若控件未响应，重新取图后最多再试两次，禁止盲点。若前置失败，对无法执行的后续项写 BLOCKED 并说明原因。

## 常用动作

~~~text
run_gpt.cmd devices
run_gpt.cmd tap-id RUN 完整资源ID
run_gpt.cmd tap-text RUN "完整文本或内容描述"
run_gpt.cmd tap RUN X Y
run_gpt.cmd wait RUN 2
run_gpt.cmd swipe RUN X1 Y1 X2 Y2
run_gpt.cmd back RUN
run_gpt.cmd snap RUN TC-02
run_gpt.cmd logcat RUN TC-02
run_gpt.cmd judge RUN TC-02 PASS "替换为真实计时变化与操作结果"
~~~

RUN 必须替换为本轮批次。tap-id 和 tap-text 只允许唯一匹配。judge 取 PASS、FAIL 或 BLOCKED，记录实际观察并尝试保存上次判定以来目标包的 am_crash / am_anr 事件。日志不可用时记录告警，事件窗口只提供初筛线索，不能替代完整日志。若出现异常先保留证据，核实发生时间。每条只判定一次。

## 汇总与独立验收

~~~powershell
.\run_gpt.cmd report demo01
.\run_gpt.cmd verify demo01 --recorder
~~~

results/gpt_demo01 下核对 summary.md、findings.json、run_info.json 和 cases。report 复用 check_cases.py，关闭 API 二次复核，全部通过返回 0，否则 2。verify 离线复核文件、编号、统计、判定、截图链接和 PNG 完整性。COMPLETE 表示证据齐备且无阻塞，仍须检查 FAIL 和截图语义。BLOCKED 返回 2，INVALID 返回 1。其他应用用自己的用例文件和包名，verify 省略 --recorder。

离线自检可运行 python bootstrap.py --offline 和 python -m unittest discover -s tests -v。两者均不会启动应用。报告和截图仅保留在本机，分享前检查隐私。
