# my-testers｜Android 真机分级测试

把下面的任务发给有终端、ADB 和读图能力的 Codex 会话。替换应用和范围即可。无需专用 Skill 或额外网关 Key。先读 [AGENTS.md](AGENTS.md)；设备命令和取证参见 [GPT_MODE.md](GPT_MODE.md)。

> 从 https://github.com/ssslili/my-testers 获取项目，按仓库指引对【应用名或包名】执行【L0～L4 选一级】，重点测【范围】。用例为【文件路径或自动生成】。先确认设备和包名，再预览计划并执行。逐条保存真实证据，保留已有用户数据。给出等级、执行统计、缺陷、未验证范围和报告路径。

## 本次变化与等级选择

新增 plan、start、discover、observe、finish，复用原来的截图、judge、report 和 verify。每批写入等级与 coverage.json；原 init 和 API 入口仍可使用。GPT 模式由当前 Agent 操作和读图，启动命令只创建批次，不会在后台自行调用模型。

|等级|目标|如何确定范围|
|---|---|---|
|L0 接入验证|确认能启动、截图、出报告|自动生成 1 条启动取证任务，无需业务用例|
|L1 冒烟测试|核心功能是否可用|只取标记 L1 的用例|
|L2 功能测试|主要业务流程|累计 L1、L2|
|L3 完整回归|功能、异常、边界、兼容性|累计 L1～L3，缺少任一类别时拒绝启动|
|L4 探索测试|AI 根据界面自主寻找潜在问题|独立探索，不依赖固定用例，按场景设预算|

L0 不计入业务覆盖。L3 的“完整”限于当前库和声明范围，类别齐全不能证明没有漏测。L4 可在任一级之后单独开批。等级与缺陷严重度、P0/P1/P2 优先级独立。

## 常用命令（Windows PowerShell）

在仓库根目录执行。Python 3.10+。其他终端可用 `python scripts/cases/gpt.py` 替代 `.\run_gpt.cmd`。输入的包名必须对应设备已安装的应用。示例以录音机为例，不会自动切换到其他模块。

~~~powershell
$pkg = "com.android.soundrecorder"
python bootstrap.py --offline
python -m unittest discover -s tests -v
python bootstrap.py --package $pkg
.\run_gpt.cmd devices
~~~

仅当预检 READY 后执行真机任务。多机时在 bootstrap 和 start 末尾添加 `--serial 设备序列号`。Windows 缺少 ADB 且获准下载时可运行 `python bootstrap.py --install-adb --package $pkg`。仅做 plan 和离线测试无需手机。

### 1. 预览后选一个等级启动

~~~powershell
.\run_gpt.cmd plan L0 $pkg
.\run_gpt.cmd plan L1 $pkg
.\run_gpt.cmd plan L2 $pkg
.\run_gpt.cmd plan L3 $pkg
.\run_gpt.cmd plan L4 $pkg --goal "检查空搜索与返回路径" --budget 6
~~~

plan 不写文件。下列 start **选一行**，每次换新的批次名。录音机默认使用 [分级样例](testcases/recorder_levels.md)，L1、L2、L3 分别为 5、9、15 条，其他应用不限制固定数量。

~~~powershell
.\run_gpt.cmd start link01 L0 $pkg
.\run_gpt.cmd start smoke01 L1 $pkg
.\run_gpt.cmd start flow01 L2 $pkg
.\run_gpt.cmd start regression01 L3 $pkg
.\run_gpt.cmd start explore01 L4 $pkg --goal "检查空搜索与返回路径" --budget 6
~~~

### 2. L0～L3 按计划执行

以下以 link01 为例。L1～L3 依次读 list 中每条用例，按真实控件操作，再截图、判断。只有确认首屏和包名正确时才执行示例 PASS 行。发现偏差写 FAIL，无法继续写 BLOCKED 并说明原因。

~~~powershell
.\run_gpt.cmd list link01
.\run_gpt.cmd launch link01
.\run_gpt.cmd snapshot link01 TC-01
.\run_gpt.cmd judge link01 TC-01 PASS "首屏已显示且截图可打开"
.\run_gpt.cmd report link01
.\run_gpt.cmd verify link01
~~~

常用操作为 `tap-id RUN 完整资源ID`、`tap-text RUN "按钮文字"`、`tap RUN X Y`、`back RUN`、`wait RUN 秒数`、`snap RUN 用例ID`。RUN 代表批次名。动态界面优先 snap，按最新截图确认位置。历史录音机 5 条专用验收才使用 `verify RUN --recorder`。新分级批次始终用 `verify RUN`，内置录音机库会自动校验前五条 PASS 的截图数。

### 3. OSClock 和同事自己的应用

**OSClock** 使用 com.android.deskclock，先确认手机上对应的应用，避免选到 Google 时钟。仓库按包名自动选取 [OSClock 分级库](testcases/osclock_levels.md)，L1 为 4 条，L2 累计 6 条，L3 累计 9 条。以下为独立批次，plan 只预览，start 后由会话按 list 执行。

~~~powershell
$pkg = "com.android.deskclock"
python bootstrap.py --package $pkg
.\run_gpt.cmd plan L3 $pkg
.\run_gpt.cmd start clock01 L3 $pkg
.\run_gpt.cmd list clock01
.\run_gpt.cmd launch clock01
~~~

先阅读用例的全局前提。TC-01～09 的 PASS 截图下限依次为 1、2、1、1、4、2、3、3、1。TC-05 留下的本轮暂停读数在 TC-08 复位；只跑 L2 时由 Agent 在取证后复位本轮秒表。不要清除原有计时记录。执行完使用 report clock01 和 verify clock01。当前覆盖四个入口、秒表、城市搜索、无匹配、零点和英文 12 小时制布局。未覆盖闹钟响铃、倒计时到期、跨时区和重启恢复。

**其他应用**

把示例包名换成实际值。L0、L4 无需文件。L1～L3 需传入 Markdown、CSV、TSV 或 XLSX。没有用例时，由会话先分析入口和需求、生成并保存分级文件，再执行 plan。不要把录音机用例用于其他包。

~~~powershell
$pkg = "org.example.notes"
.\run_gpt.cmd plan L2 $pkg --cases "testcases/notes.md"
.\run_gpt.cmd start notes01 L2 $pkg --cases "testcases/notes.md"
~~~

在原有“模块”字段中写 `最低等级/类别/功能名`，类别为功能、异常、边界、兼容性。编号必须唯一。每个累计等级至少一条，L1 必须包含功能。表格型文件使用相同的模块值。示例可另存为 notes.md。

~~~markdown
## TC-01 打开笔记
- 模块: L1/功能/列表
- 步骤: 1) 打开应用 2) 查看列表
- 预期结果: 出现列表或空状态和新建入口。

## TC-02 搜索已有测试笔记
- 模块: L2/功能/搜索
- 前置条件: 存在名称已知的测试笔记。
- 步骤: 1) 搜索该名称 2) 打开命中项 3) 返回
- 预期结果: 内容和标题相符，返回后列表可用。
~~~

做 L3 时继续补充 L3/异常/搜索、L3/边界/输入、L3/兼容性/大字体等场景，按真实产品规格写预期。已有未分级文件仍用 `run_gpt.cmd init RUN 文件 包名` 全量执行，避免自动猜测范围。

### 4. L4 无预设用例探索

先执行上方 L4 start，再由 Agent 查看首屏，自主优先选择未验证的入口和状态。预算按**场景数**计算，默认 10，范围 1～150。一个场景可含多个动作。先登记再操作，discover 返回 EX-001 等编号。同一时刻仅开放一条场景。以下为发现搜索入口后的示例，按真实界面替换，不要直接照抄结论。

~~~powershell
.\run_gpt.cmd launch explore01
.\run_gpt.cmd observe explore01
.\run_gpt.cmd discover explore01 "搜索" "空查询返回" "打开搜索，不输入内容再返回" "原列表恢复"
.\run_gpt.cmd snapshot explore01 EX-001
~~~

按实际页面操作，在关键状态再次 snap 或 snapshot。读图后用 `judge explore01 EX-001 PASS "实际观察"` 或 FAIL、BLOCKED。检查异常事件和新发现，再决定下一个 discover。发现疑似缺陷时记录操作顺序、预期、实际和复现条件。不得为凑预算反复点击或修改用户数据。没有新方向、达到目标或预算用完时结束。

~~~powershell
.\run_gpt.cmd finish explore01 "核心入口已检查" "未连接外设，未测蓝牙路由"
.\run_gpt.cmd report explore01
.\run_gpt.cmd verify explore01
~~~

至少判定一项后才能 finish，结束后不能追加。已判定的 PASS/FAIL 转存为 generated_cases.md 候选，人工复核后可用 init 回归，纳入分级库前补齐模块标签。探索统计只表示本批登记的场景，不能推算应用整体覆盖率。

## 怎样验收

查看 `results/gpt_批次名/` 下的 summary.md、findings.json、coverage.json、cases.json、run_info.json 和 cases/。分级报告显示等级、模块、实际判定数及状态；L4 另有目标、停止原因、未验证项。report 非全通过时仍要执行 verify。

- report 退出码 0 表示全部 PASS，2 表示存在其他判定。verify 为 COMPLETE 时仍可能有 FAIL。
- verify 遇到阻塞返回 2，证据缺失、未执行或统计不一致返回 1。截图是否真正支持结论需要 Agent 和复核人查看。
- 保留已有文件，仅使用获准的测试数据。录音、权限变更、删除、外发和付费等动作需有明确授权。

## 原有 API 模式

基于真机（1 台单机 / 2 台双机）的 APK 自动化 UI 测试工具：支持现有用例回归、冒烟门禁、新用户盲测、失败重测，自动截图取证并输出可追溯报告。

## 快速开始

详细操作见 `docs/本地部署测试工具.txt`，介绍 PPT 见 `docs/本地部署UI测试工具介绍.pptx`。

```cmd
cd /d D:\QA\my-testers
echo sk-hm-你的key> llm_key.txt
adb devices
set "APK=你的APK路径.apk"
run_test.cmd cases testcases\xlink_smoke.md "%APK%" 25
```

## 主要命令

- `run_test.cmd`：交互菜单
- `run_test.cmd cases <用例文件> [APK路径] [每条轮数]`：按用例测试（支持 .md/.csv/.xlsx）
- `run_test.cmd new [APK路径] [轮数]`：新用户探索测试（无需用例，清空应用数据）
- `run_test.cmd retest <上次结果目录> [APK路径] [轮数]`：只重测上次未通过用例

## 目录说明

- `run_test.cmd` / `setup_env.cmd` / `llm_key.txt`：唯一入口与配置
- `testcases/`：测试用例与模板（`xlink_smoke.md`、`xlink_selftest.md`、`示例-模板.*`）
- `briefs/`：测试规则（`testcase.md`、`newuser.md`、`verify_case.md`）
- `scripts/`：预检、导入、执行、校验、对端应答等脚本
- `results/`：测试结果（不入库）

模型默认 `deepseek-flash`，在 `setup_env.cmd` 中一行切换；`LICENSE` / `NOTICE` 沿用上游开源许可。
