# XLink 冒烟用例（5 条，单机可跑，约 5~10 分钟）

说明：只覆盖启动主界面、总开关、扫描、设置页、Chats 页五个核心入口，用于快速冒烟回归。
完整回归请用 testcases\xlink_selftest.md。

全局前置条件: 被测设备已安装本轮 XLink.apk，测试使用测试数据。

## TC-01 启动进入 Discover 主界面

- 模块: 冒烟
- 步骤: 1) 观察当前界面，连续按 Back/点返回直到出现 Discover 页面 2) 检查标题、总开关、底部标签 3) 点 Chats 再点 Discover 切回
- 预期结果: 正常启动无崩溃/白屏；显示 XLink 标题、总开关与说明文案、底部 Discover/Chats 标签，且可正常来回切换。
- 优先级: blocker

## TC-02 总开关显隐附近设备区域

- 模块: 冒烟
- 步骤: 1) 在 Discover 观察总开关状态 2) 若开启则点击关闭，等 2 秒观察 Nearby devices 区域 3) 再点击开启，等 2 秒观察区域恢复与扫描
- 预期结果: 关闭后 Nearby devices 标题、扫描图标、列表/空状态全部隐藏；开启后区域恢复并开始扫描；无崩溃。
- 优先级: major

## TC-03 打开设置页并返回

- 模块: 冒烟
- 步骤: 1) 在 Discover 点右上角图标，点 Settings 2) 观察标题、My device name 行、Add XLink to homescreen 开关 3) 点返回箭头回到上一页
- 预期结果: 进入 XLink Settings 页面，显示 My device name 及当前名称、Add XLink to homescreen 及开关；返回后回到上一页，无崩溃。
- 优先级: major

## TC-04 扫描附近设备或空状态

- 模块: 冒烟
- 步骤: 1) 确认总开关开启，点击扫描图标 2) 等待约 10 秒扫描结束 3) 观察列表或空状态
- 预期结果: 扫描期间无崩溃；无对端显示 No devices discovered nearby.；有对端显示设备行（昵称 + Call/Message），同一设备不重复；扫描自动结束且列表保留。
- 优先级: major

## TC-05 Chats 页与返回

- 模块: 冒烟
- 步骤: 1) 点击底部 Chats 标签 2) 观察空状态 No chats 或会话列表（昵称/摘要/时间） 3) 按返回箭头/系统返回回到 Discover
- 预期结果: Chats 页正常打开，空列表显示 No chats、非空显示会话行；能从 Chats 返回 Discover；无崩溃。
- 优先级: major
