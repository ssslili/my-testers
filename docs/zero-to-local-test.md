# 从零开始：手上有且只有一个 APK 的本地测试操作手册（Windows）

本手册假定你：只有 Windows 电脑 + 一个要测的 APK，不认识脚本。按顺序照做即可。
测试全程在本机 Windows 上完成（所有命令都在 **Git Bash** 窗口里执行），手机/模拟器只作为被 `adb` 控制的设备，不需要联网到 GitHub。

---

## 0. 先理解三个名词

| 名词 | 是什么 | 本机位置 |
|---|---|---|
| **Git Bash** | Windows 上的命令行窗口，能跑 `.sh` 脚本、自带 git/openssl | 开始菜单搜索 "Git Bash" |
| **adb** | Android 调试桥，在 Windows 上向真机/模拟器装 APK、点击、截屏 | `E:\SDK\platform-tools\adb.exe` |
| **模拟器** | 在 Windows 上运行的“虚拟 Android 手机”，不是手机硬件 | `E:\SDK\emulator\emulator.exe` + 系统镜像文件 |

**路径写法**：Git Bash 里 `E:\SDK` 写成 `/e/SDK`，`Z:\` 写成 `/z/`。

---

## 1. 获取测试仓库（需要权限吗？）

测试仓库 `https://github.com/ssslili/my-testers` 是 **public（公开）仓库**，**clone 不需要登录 GitHub、不需要任何权限**。

```bash
cd /z
git clone https://github.com/ssslili/my-testers.git my-testers-ssslili
cd /z/my-testers-ssslili
ls
```

- 只有“云端跑 GitHub Actions”才需要 `gh auth login` 和仓库密钥；**本地部署完全不需要**。
- 本机已有这个仓库（`Z:\my-testers-ssslili`），可直接用；新电脑才需要 clone。

---

## 2. 检查/安装 Windows 本机工具

所有工具都装在 Windows 上，在 Git Bash 里调用：

```bash
export ANDROID_HOME=/e/SDK
export PATH="$PATH:/e/SDK/platform-tools:/e/SDK/emulator:/e/SDK/cmdline-tools/latest/bin"

git --version
openssl version
adb version
python --version
claude --version
ls "$ANDROID_HOME"/build-tools/*/aapt2
```

| 工具 | 用途 | 没有时怎么装（Windows） |
|---|---|---|
| Git for Windows | 提供 Git Bash、git、openssl | https://git-scm.com/download/win |
| Python 3 + Pillow | 截图缩放、解析界面树 | python.org 安装并勾选 Add to PATH；然后 `python -m pip install pillow` |
| adb + Android SDK | 连设备、安装 APK、读包名 | Android Studio 或 commandline-tools；本机在 `E:\SDK` |
| Claude Code CLI | 发起 AI 测试员会话 | 先装 Node.js，再 `npm install -g @anthropic-ai/claude-code` |
| 模型网关凭据 | 让 Claude Code 调公司模型 | 见第 5 步 |

本机现状：以上都已安装。注意 `ANDROID_HOME` 默认可能是空的，每次新开 Git Bash 都要 `export ANDROID_HOME=/e/SDK` 并加 PATH。

---

## 3. 两个 Windows 必需的本地化处理

### 3.1 补 `python3` 入口（为什么需要）

脚本里写的是 `python3 scripts/android/screen.py ...`，但 Windows 上安装的 Python 命令叫 `python.exe`，没有 `python3`，直接跑会报 `python3: command not found`。

做一个“中转小程序”（shim）：当你输入 `python3` 时，它实际调用 `python`。

```bash
# 检查是否已有
which python3 || true

# 如果没有，创建：
printf '#!/bin/sh\nexec python "$@"\n' > /usr/bin/python3 && chmod +x /usr/bin/python3

# 验证
python3 --version
```

- `/usr/bin/python3` 在 Windows 上实际是 `E:\Git\Git\usr\bin\python3`，只对 Git Bash 有效。
- 仓库里 `scripts/android/shim/python3` 是同一个作用（`run_agent.sh` 会把 shim 目录加到 PATH），两者有其一即可。

### 3.2 本地化补丁 `--permission-mode`（为什么需要）

原版 `scripts/android/run_agent.sh` 是给 GitHub 的 Linux 环境写的，其中启动 agent 的两行是：

```bash
--tools "$AGENT_TOOLS" --allowedTools "$ALLOWED"
```

在 Windows 本机的 Claude Code CLI（2.1.346）里有两个问题：
1. 传 `--tools` 会把 Bash 工具从工具表里丢掉，agent 没法执行 adb；
2. 本机设置 `defaultMode: auto` 在无人值守模式会拒发 Bash 权限。

所以要替换成：

```bash
--permission-mode bypassPermissions
```

**检查当前仓库是否已打好补丁：**

```bash
cd /z/my-testers-ssslili
grep -n "permission-mode" scripts/android/run_agent.sh
```

- 看到两行 `--permission-mode bypassPermissions` → 已打好（本机现状）。
- 如果是新 clone 的仓库，执行下面的命令打补丁：

```bash
sed -i 's/--tools "$AGENT_TOOLS" --allowedTools "$ALLOWED"/--permission-mode bypassPermissions/g' scripts/android/run_agent.sh
grep -n "permission-mode\|allowedTools" scripts/android/run_agent.sh
```

最后输出应只看到两行 `permission-mode`，没有 `allowedTools`。

---

## 4. 准备 APK 和读出它的信息

### 4.1 把一个 APK 放到仓库根目录

脚本固定从当前目录读名为 **`app.apk`** 的文件（名字不能改）：

```bash
cd /z/my-testers-ssslili
cp "E:/你存放APK的目录/你的应用.apk" app.apk
ls -lh app.apk
```

### 4.2 查看包名、minSdk、启动页（必须换成本次 APK 的实际值）

```bash
AAPT2=$(ls "$ANDROID_HOME"/build-tools/*/aapt2 | sort -V | tail -1)
"$AAPT2" dump badging app.apk | grep -E "^package:|sdkVersion|targetSdk|launchable-activity"
```

示例输出（XLink）：
```
package: name='com.comm.xlink' versionCode='37' versionName='17' ... compileSdkVersion='37'
minSdkVersion:'36'
targetSdkVersion:'37'
launchable-activity: name='com.comm.xlink.ui.LauncherAlias' ...
```

**哪些要替换、哪些不用：**

| 命令中的内容 | 是否要替换 | 说明 |
|---|---|---|
| `app.apk` | 不替换 | 文件名固定 |
| `E:/你存放APK的目录/你的应用.apk` | **替换** | 换成你实际的 APK 路径 |
| `com.comm.xlink`（下文 `APP_ID`） | **替换** | 换成上面 `package: name=` 里的值 |
| `a17` / `xlink_bt`（下文 `PERSONA`） | **替换** | 换成你在 `personas.json` 里的角色 id |
| `ANDROID_HOME=/e/SDK` | 按本机实际改 | 查 SDK 位置：`where adb` 往上一级 |

`minSdkVersion` 决定设备最低 API：比如 `minSdkVersion:'36'` 需要 Android 16+；A17 平台应用通常是 36/37，选 API 37 设备最稳。

---

## 5. 配好模型网关变量（具体填什么）

脚本用 `scripts/llm_env.sh` 把 Claude Code 的请求转发到 Anthropic 兼容网关，需要 3 个变量：

| 变量 | 含义 | 本机实际值来源 |
|---|---|---|
| `LLM_BASE_URL` | 网关地址 | 当前 Claude Code 环境变量 `ANTHROPIC_BASE_URL`（本机为 `https://hmapp.sprocomm.com:6443/hm-api/ai-hub`） |
| `LLM_API_KEY` | 网关 key | 当前环境变量 `ANTHROPIC_AUTH_TOKEN`（`sk-hm-` 开头，**不要贴到聊天/代码里**） |
| `MODEL` | 模型名，必须支持看图片 | 本机用 `GLM-5.3-Flash` |

在本机 Git Bash 里确认：

```bash
echo "$ANTHROPIC_BASE_URL"
echo "${ANTHROPIC_AUTH_TOKEN:+已设置}"   # 输出“已设置”即可，不要打印明文
```

如果输出为空（新机器/没配过）：需要向管理员要公司网关地址和 key，然后手动：

```bash
export LLM_BASE_URL="https://hmapp.sprocomm.com:6443/hm-api/ai-hub"
export LLM_API_KEY="<向管理员获取，或从你自己 Claude Code 配置里找 ANTHROPIC_AUTH_TOKEN>"
export MODEL="GLM-5.3-Flash"
```

也可换其他 Anthropic 兼容服务商（如 Z.ai 的 GLM、OpenRouter、Kimi 等），填对应 base URL 和模型名；模型必须支持图像输入（测试员靠截图操作）。

---

## 6. 准备设备：真机 或 模拟器（二选一）

### 6.1 真机（推荐，尤其平台应用）

1. 手机打开开发者选项和 USB 调试，用 USB 连电脑，手机弹窗点“允许调试”
2. Git Bash 里验证：

```bash
adb devices
# 输出类似：
# E676F00202610290372    device
```

状态必须是 `device`（不是 `offline`/`unauthorized`）。同时连了多台设备时，后面启动测试前要 `export ANDROID_SERIAL=<序列号>`。

### 6.2 模拟器（没有真机时）

**需要三样东西**（都可装在 Windows 上）：

1. 模拟器程序：`E:\SDK\emulator\emulator.exe`
2. 系统镜像（相当于“虚拟手机里的 Android 系统文件”）：一个目录，位于 `E:\SDK\system-images\<android版本>/<镜像类型>/<CPU架构>/`
   本机已有：`E:\SDK\system-images\android-37.2\google_apis_playstore_ps16k\x86_64\`
3. AVD（虚拟设备配置，指定屏幕分辨率/内存等）：文件在 `C:\Users\Administrator\.android\avd\`
   本机已有：`Small_Phone.avd` + `Small_Phone.ini`（720x1280，Android 37.2，x86_64）

**怎么选镜像**：
- 先看第 4 步 APK 的 `minSdkVersion` / `targetSdkVersion`，镜像 API 必须 **≥ minSdk**，尽量与 targetSdk 一致；
- A17 平台应用选 `android-37.*`（本机是 37.2）的 `x86_64` 镜像；
- 有没有可用镜像：`sdkmanager --list | grep 37`（或者在 Android Studio 的 SDK Manager 里看）；
- 本机已装镜像查看：`ls "$ANDROID_HOME/system-images"`。

**查看/创建 AVD**：

```bash
# 查看已有虚拟设备
/e/SDK/emulator/emulator.exe -list-avds

# 如果要新建（包名以 sdkmanager --list 查到的为准）
avdmanager.bat create avd -n xlink_api37 -k "system-images;android-37.2;google_apis_playstore_ps16k;x86_64" -d pixel_8
```

**启动模拟器（在另一个 Git Bash 窗口保持运行）：**

```bash
export ANDROID_HOME=/e/SDK
/e/SDK/emulator/emulator.exe -avd Small_Phone &
```

等待开机：

```bash
adb wait-for-device
adb shell getprop sys.boot_completed   # 输出 1 表示开机完成
adb devices                            # 出现 emulator-5554   device
```

- **模拟器必须先启动好**，再执行第 8 步测试脚本；`run_agent.sh` 自己不会启动模拟器（云端 workflow 才会）。
- 真机和模拟器都连着时，在启动测试的命令里加 `export ANDROID_SERIAL=emulator-5554`。
- 本机注意：模拟器这台机器之前只建好了 `Small_Phone`，Windows 下 headless 启动曾崩溃（139），图形界面启动尚未验证；**已验证可用的路径是真机**。依赖蓝牙/FM 等硬件或平台 priv-app 权限的应用，模拟器结果不代表真机，建议真机测。

---

## 7. 根据你的 APK 生成/修改角色（personas.json）

**需要自己改。** `personas.json` 自带角色（anna、malik…和 a17）的 `goal` 是写给别的应用的，直接拿 `a17` 测你的 app，agent 会按错误目标乱逛。要为你的 APK 写一条新角色：

- 建议每个应用一个独立 `id`（如 `xlink_bt`、`fm_a17`、`settings_a17`），报告会落在 `results/<id>/`，互不覆盖；
- `goal` 要写成用户能完成的具体任务链，贴合此 APK 的界面；
- `profile` 写用户画像，影响探索风格；
- `locale`/`theme`/`font_scale` 可用来测多语言、深色、大字体；
- `device.android_api` 写字符串（本地影响不大，云端拼镜像需要）。

用命令安全追加（把 `id/profile/goal` 换成你自己的）：

```bash
cd /z/my-testers-ssslili
python - <<'EOF'
import json
p = {
    "id": "xlink_bt",
    "platform": "android",
    "profile": "Bluetooth accessory owner, 28, uses earbuds daily, expects smooth pairing and clear connection status.",
    "goal": "Explore the XLink app, open its main screen, try the Bluetooth pairing flow, then go through every page and setting you can reach; report anything confusing, broken or missing feedback.",
    "locale": "en-US",
    "geo": [40.7128, -74.006],
    "device": {
        "name": "Pixel 8, Android 17 (API 37.0)",
        "profile": "pixel_8",
        "android_api": "37.0",
        "font_scale": 1.0,
        "theme": "dark"
    }
}
data = json.load(open("personas.json", encoding="utf-8"))
data = [x for x in data if x.get("id") != p["id"]] + [p]
json.dump(data, open("personas.json", "w", encoding="utf-8"), ensure_ascii=False, indent=2)
print("persona saved:", p["id"])
EOF
```

其他模块的 goal 示例：
- FM 收音机：`"Open the FM radio app, scan for stations, save a station to favorites, change frequency and volume, then exit and reopen it."`
- 设置：`"Open Settings, browse the main categories, change a few settings such as display and sound, then go back and check whether the changes took effect."`
- 任意新 APK：先自己在手机上点一遍主流程，把步骤写成 goal。

---

## 8. 在 Windows 的 Git Bash 里启动测试

先确认：设备已连好（`adb devices` 有且只有一台目标设备）、`app.apk` 已放好、persona id 已存在。然后**在同一个 Git Bash 窗口**执行（把 `<...>` 换成你的值）：

```bash
cd /z/my-testers-ssslili
export ANDROID_HOME=/e/SDK
export PATH="$PATH:/e/SDK/platform-tools:/e/SDK/emulator"

# —— 本次要改的 3 个实际值 ——
export PERSONA=xlink_bt                 # 第 7 步的 id
export APP_ID=com.comm.xlink            # 第 4 步查到的包名
export DEVICE="APE403 real phone"       # 随便描述，写进给模型的提示里
# 如同时连多台设备，再加：export ANDROID_SERIAL=<目标设备序列号>

# —— 其余固定值照抄 ——
export LOCALE=en-US FONT_SCALE=1.0 THEME=dark INCREASE_CONTRAST=false
export COLOR_FILTER= NETWORK= BLOCK_HOSTS= MAP=none RECORD_VIDEO=false
export GEO="25.03,102.71" BRIEF=AGENT_BRIEF.md NET_DELAY= NET_SPEED=   # 必传，不能省
export MODEL=GLM-5.3-Flash
export LLM_BASE_URL="$ANTHROPIC_BASE_URL"
export LLM_API_KEY="$ANTHROPIC_AUTH_TOKEN"
export FORCE_PROMPT_CACHING_5M=1

# 启动（前台跑，日志同时显示；Ctrl+C 不中止后台 agent，建议另开窗口看日志）
bash scripts/android/run_agent.sh 2>&1 | tee results/local-run.log
```

建议先建目录（脚本会自动建 `results/<persona>/`，但日志文件所在目录需存在）：

```bash
mkdir -p results
```

可选变量：`MAP=robot` 先用不花钱的机器人扫界面；`RECORD_VIDEO=true` 录屏；`REPLAY_PATH=true` 跑完无模型回放。运行约 10~30 分钟，期间不要碰被测手机；脚本会清空被测 app 数据并改设备字体/深色/语言设置。

---

## 9. 找到并查看测试报告

运行成功时日志最后应出现：

```
Agent finished (exit 0), N files
```

报告位置：`Z:\my-testers-ssslili\results\<你的 PERSONA>/`

```bash
cd /z/my-testers-ssslili
ls -lt results/xlink_bt/          # 按时间看产物
cat results/xlink_bt/report.md    # 主报告：问题清单+严重度+复现步骤+截图编号+打分
cat results/xlink_bt/findings.json# 机器可读问题列表
```

| 文件 | 内容 |
|---|---|
| `report.md` | 总评、问题列表、严重度、复现步骤、persona 评价/评分 |
| `findings.json` | `{"score":5,"issues":[{"title","severity","screen","screens"}]}` |
| `NN.png` / `NN.xml` | 每一步的半分辨率截图和界面树（核对证据用） |
| `actions.tsv` / `trace.json` | 点击/输入轨迹 |
| `results/agent-output.json` | `num_turns`、token 用量、估算费用 |
| `results/agent-errors.txt` | 模型/CLI 错误信息 |

**验收步骤**：打开 `report.md` → 对每条 blocker/major 打开对应 `NN.png` + `NN.xml` 确认（有已知误报，如触摸点偏移）→ 必要时真机手工复现 → 再决定立单。

失败排查：

```bash
cat results/agent-errors.txt
tail -30 results/local-run.log
cat results/agent-output.json | python -c "import json,sys; d=json.load(sys.stdin); print(d.get('num_turns'), d.get('result','')[:300])"
```

- 出现 `auth`/`401`：`LLM_API_KEY` 填错或网关 key 失效；
- 出现 `unrecognized_model`：只是 Claude Code 不认识 GLM 模型名的告警，不影响调用；
- 没有 `report.md` 但有 `BLOCKED.md`：agent 没拿到 Bash 工具（检查第 3.2 步补丁）或模型提前放弃。

---

## 10. 一页速查（以 XLink 为例的完整命令）

```bash
# 1) 取仓库（公开，无需登录）
cd /z && git clone https://github.com/ssslili/my-testers.git my-testers-ssslili && cd my-testers-ssslili

# 2) 工具与 Windows 适配
export ANDROID_HOME=/e/SDK
export PATH="$PATH:/e/SDK/platform-tools:/e/SDK/emulator:/e/SDK/cmdline-tools/latest/bin"
which python3 || { printf '#!/bin/sh\nexec python "$@"\n' > /usr/bin/python3; chmod +x /usr/bin/python3; }
sed -i 's/--tools "$AGENT_TOOLS" --allowedTools "$ALLOWED"/--permission-mode bypassPermissions/g' scripts/android/run_agent.sh

# 3) 放 APK 并读包名
cp "E:/你的路径/XLink.apk" app.apk
AAPT2=$(ls "$ANDROID_HOME"/build-tools/*/aapt2 | sort -V | tail -1)
"$AAPT2" dump badging app.apk | grep -E "^package:|sdkVersion|launchable-activity"

# 4) 设备（真机只插 USB；模拟器则先启动：/e/SDK/emulator/emulator.exe -avd Small_Phone &）
adb devices

# 5) 角色（persona）、模型与启动
bash scripts/android/run_agent.sh 2>&1 | tee results/local-run.log   # 变量见第 8 步，必须逐个 export

# 6) 看报告
cat results/<PERSONA>/report.md
cat results/<PERSONA>/findings.json
```
