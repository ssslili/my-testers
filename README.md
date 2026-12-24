# 本地部署 UI 智能测试工具

**Codex / GPT 首次接入**　请先读 [AGENTS.md](AGENTS.md)。在本目录运行 `python bootstrap.py` 检查真机，再按 [GPT_MODE.md](GPT_MODE.md) 进行录音机冒烟。无需网关 Key。下文为独立的 API 模式。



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
