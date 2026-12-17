# 本地 UI Agent 测试操作文档（Windows + 真机/模拟器）

适用：A17 平台应用 APK（minSdk 37）及任意 Android APK 的黑盒 UI/UX 探索测试。
测试形态：`run_agent.sh` 用 adb 驱动一台设备，GLM agent 读取 `AGENT_BRIEF.md` + 角色 persona，看截图自主操作，输出报告。全程不经过 GitHub。

---

## 一、一次测试包含什么

**输入**
- 1 个 APK（仓库根目录 `app.apk`）
- 1 个角色 persona（`personas.json` 中一条：人设 aim/目标/语言/字体/深浅色/设备）
- 1 台设备（真机或模拟器，`adb devices` 可见）

**过程（脚本自动完成）**
1. `adb wait-for-device`，按 persona 设置 locale / font_scale / 暗色模式
2. `aapt2` 从 APK 读真实包名，校验包名字符
3. `adb install -r -g app.apk`
4. 启动 app（`monkey -p <pkg> LAUNCHER`），清 logcat
5. 启动 `claude -p`：agent 用 `screen.py`（截图+界面树+崩溃日志+无障碍检查）、`adb input tap/swipe/keyevent`、`type.py` 自主探索，按 `AGENT_BRIEF.md` 写报告
6. 启动前会 `pm clear` 清掉被测 app 数据；**更换的字体/深色/语言不会自动还原**

**输出（都在 `results/<persona>/`）**
- `report.md`：总评 + 问题清单（严重度/复现步骤/实际/期望/截图号）+ 布局检查 + persona 打分
- `findings.json`：机器可读问题列表
- `NN.png` + `NN.xml`：每步半分辨率截图与界面树（提取的异常另存 `_*.txt`）
- `actions.tsv` / `trace.json`：点击/输入轨迹
- 外层 `results/agent-output.json`（轮次、token 用量、估算费用）、`agent-errors.txt`、`local-run.log`

---

## 二、从 clone 到找到报告：逐步操作与命令

### 环境（每台机器只做一次）

```bash
# 1. clone 测试框架仓库
cd /z
git clone https://github.com/ssslili/my-testers.git my-testers-ssslili
cd /z/my-testers-ssslili

# 2. 检查工具（缺哪个装哪个）
git --version && openssl version        # Git Bash 自带
adb version                              # platform-tools
python -c "import PIL; print(PIL.__version__)"   # pip install pillow
claude --version                         # npm install -g @anthropic-ai/claude-code
ls $ANDROID_HOME/build-tools/*/aapt2     # 读 APK 包名用

# 3. Windows 补 python3 入口（Git Bash 只有 python）
printf '#!/bin/sh\nexec python "$@"\n' > /usr/bin/python3 && chmod +x /usr/bin/python3

# 4. 本地化补丁：确认 run_agent.sh 已去掉 --tools、使用 bypassPermissions
grep -n "permission-mode" scripts/android/run_agent.sh
# 应看到 --permission-mode bypassPermissions（而不是 --tools "$AGENT_TOOLS" --allowedTools "$ALLOWED"）
# 若没有，把两处 "--tools ... --allowedTools ..." 替换为 "--permission-mode bypassPermissions"
```

### 准备被测应用

```bash
# 5. 放 APK（必须叫 app.apk，放仓库根目录）
cp /path/to/XLink.apk /z/my-testers-ssslili/app.apk

# 6. 查看包名/版本/minSdk（确认设备 API 满足 minSdk）
AAPT2=$(ls $ANDROID_HOME/build-tools/*/aapt2 | sort -V | tail -1)
"$AAPT2" dump badging app.apk | head -5
"$AAPT2" dump packagename app.apk
```

### 准备设备

```bash
# 7. 真机：USB 调试开启并授权，解锁屏幕
adb devices          # 状态应为 device；多台设备时 export ANDROID_SERIAL=<serial>
adb shell getprop ro.build.version.sdk   # A17 = 37

# 模拟器（可选）：先启动模拟器，确认 adb devices 出现 emulator-5554
```

### 准备角色（换应用时必做，见第三节）

```bash
# 8. 编辑 personas.json，新增/修改 persona 的 goal/profile/device
#    本地修改即生效，不需要提交推送
```

### 启动测试

```bash
# 9. 设置环境变量并启动（各变量作用见行内注释）
cd /z/my-testers-ssslili
export PERSONA=a17                      # personas.json 里的 id
export APP_ID=com.comm.xlink            # 期望包名（会被 APK 真实包名覆盖）
export DEVICE="APE403 real phone"       # 写进 prompt 的设备描述
export LOCALE=en-US FONT_SCALE=1.0 THEME=dark INCREASE_CONTRAST=false
export COLOR_FILTER= NETWORK= BLOCK_HOSTS= MAP=none RECORD_VIDEO=false
export GEO="25.03,102.71"               # 必传，脚本 set -u；真机上无效但必须设
export BRIEF=AGENT_BRIEF.md NET_DELAY= NET_SPEED=   # 必传
export MODEL=GLM-5.3-Flash
export LLM_BASE_URL="$ANTHROPIC_BASE_URL"
export LLM_API_KEY="$ANTHROPIC_AUTH_TOKEN"
export FORCE_PROMPT_CACHING_5M=1 ANDROID_HOME=/e/SDK

bash scripts/android/run_agent.sh > results/local-run.log 2>&1
```

常见可选开关：`MAP=robot`（无模型先扫界面）、`MAP=robot+agent`（机器人过不去的表单才叫模型）、`RECORD_VIDEO=true`（录屏）、`REPLAY_PATH=true`（跑完无模型回放）。
预计 10~30 分钟；运行期间不要操作被测手机。

### 查看报告

```bash
# 10. 检查运行是否成功
tail -20 results/local-run.log        # 看到 "Agent finished (exit 0), N files"

# 11. 看报告（按顺序 triage）
cat results/a17/report.md             # 结论与问题清单
cat results/a17/findings.json         # 机器可读问题列表
ls  results/a17/                      # NN.png / NN.xml / actions.tsv / trace.json
# 12. 核对证据：打开对应 NN.png + NN.xml，确认问题真实、无触摸偏移/环境误报
#     需要时真机手工复现后再立单
# 13. 看用量/异常（费用与失败原因）
python -c "import json;d=json.load(open('results/agent-output.json'));print(d['num_turns'],d['usage'],d['total_cost_usd'])"
cat results/agent-errors.txt
```

### 备选：云端运行（不占本机设备，需 GitHub 侧允许）

```bash
gh workflow run agent-testers.yml --repo ssslili/my-testers \
  -f android_personas=a17 -f ios_personas=none \
  -f android_build='curl -sL -H "Authorization: Bearer $BUILD_ARGS_SECRET" -o app.apk https://raw.githubusercontent.com/ssslili/OSFMRadio/main/XLink.apk' \
  -f apk_path=app.apk -f app_id=com.comm.xlink \
  -f llm_base_url="$ANTHROPIC_BASE_URL" -f model=GLM-5.3-Flash
gh run watch <run_id> --repo ssslili/my-testers --exit-status
bash scripts/collect.sh <run_id>     # 解密到 runs/<run_id>/<persona>/results/<persona>/report.md
```

云端用的是仓库里已推送的 `personas.json`，本地改完需 commit/push 后才生效。

---

## 三、不同 Android 模块的 APK 怎么测

脚本对 APK 一视同仁，差异只在 **persona、设备条件、启动方式**。

### 1. 每次换应用先确认三件事

```bash
AAPT2=$(ls $ANDROID_HOME/build-tools/*/aapt2 | sort -V | tail -1)
"$AAPT2" dump badging app.apk | grep -E "package:|sdkVersion|targetSdk|launchable-activity"
```

| 要确认 | 影响 | 处理 |
|---|---|---|
| minSdk / targetSdk | minSdk 37 平台应用普通模拟器装不上 | 用 API 37 真机或 A17 模拟器 |
| 包名、MAIN/LAUNCHER Activity | 脚本用 `monkey -p <pkg>` 启动；无 launcher 入口会启动失败 | 报告中 agent 会自己尝试 `adb shell am start -n <pkg>/<activity>`；例如 XLink 的 LauncherAlias `enabled=false`，需 `am start -n com.comm.xlink/.ui.MainActivity` |
| 是否平台特权/依赖硬件 | 依赖 priv-app 白名单、蓝牙、FM 天线的模块在模拟器上会出环境误报 | 以真机结果为准 |

### 2. 按模块类型调整角色与设备

| 模块示例 | persona 建议 | 设备/环境要点 |
|---|---|---|
| XLink（蓝牙互联） | 蓝牙配件用户，goal：打开主界面→设备发现/配对→聊天/通话→设置 | 真机 + 另一台附近设备在场（脚本只驱动一台）；暗色主题 |
| OSFMRadio（FM） | 通勤听广播用户，goal：打开→搜台→保存电台→切换/调频/退出 | 真机 + 插耳机（FM 需要耳机天线） |
| Settings / MtkSettings | 普通新用户，goal：浏览并修改几项设置→返回验证是否生效 | 真机；可切换 `LOCALE`、`FONT_SCALE=1.3`、`THEME=dark` 做多语言/大字体交叉测试 |
| 普通三方/平台 UI 应用 | 按应用目标自定义，例如“注册→登录→发布内容→搜索→设置” | 模拟器或真机均可 |

### 3. 需要自己更新角色内容吗？

**需要。** `personas.json` 自带 24 个角色（anna、malik 等）是为 demo/LocalSend 写的，`goal` 与 A17 平台应用不匹配，直接套用 agent 会按错误目标探索：

- **最少改动**：新增一条 persona 或只改 `goal` 字段，让它贴合被测应用主流程；
- **建议新增独立 id**（如 `a17_xlink`、`a17_fm`），避免不同模块互相覆盖报告目录（结果按 `results/<PERSONA>/` 隔离）；
- 必填字段：`id`（唯一）、`platform`="android"、`profile`（人设，影响探索风格）、`goal`（具体任务，含要尝试的功能和页面）、`locale`、`device.android_api` 必须是字符串 `"37.0"`（云端拼镜像用；本地不敏感但也建议保持）；
- `device.font_scale`/`theme` 可选（1.0/1.3、dark/light），用于覆盖大字/深色场景；
- 本地测试直接改本地 `personas.json` 即可；只有云端测试才需要 `git add personas.json && git commit -m "..." && git push`。

---

## 四、注意事项速查

- 测试前手机解锁且 `adb devices` 为 `device`；只连一台或设 `ANDROID_SERIAL`
- 脚本会 `pm clear` 清空被测 app 数据并改字体/深色/语言，跑完手动恢复
- 报告是探索式启发结论，**必须对照 `NN.png/NN.xml` 人工 triage**，有已知误报（触摸偏移、模拟器环境差异）
- 失败先看 `results/agent-errors.txt` 和 `results/agent-output.json`：
  - `auth` → 网关 key 失效；`unrecognized_model` 是 Claude Code 不识别模型名的告警，不影响调用
  - 没生成 report.md 但有 BLOCKED.md → agent 工具缺失或模型提前放弃
- 费用：见 `results/agent-output.json` 的轮次与 usage；估算 `total_cost_usd` 偏高，实际以网关账单为准；省费用可缩窄 persona goal、调低 `--max-turns`、`MAP=robot`、`REPLAY_TRACES` 无模型回放
