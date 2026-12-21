# AGENTS.md

## 正式架构

正式入口为无控制台的 `项目管理器.exe`。`manager.py` 是 PySide6 后端，管理配置、IDE 启动、进程和后台发布；`qml/Main.qml` 是界面。旧版 WinForms 文件保存在 `legacy-winforms/`，仅供排查，不要用来实现新功能。

## 数据与兼容

- `data/projects.json` 是方案数组；加载时兼容旧 `value/Count` 包装并按 ID 去重。现有方案和历史 `发布包/` 不得无故删除。
- `data/settings.json` 仅使用“白色”和“数码宝贝”皮肤；皮肤选择在独立设置页。
- 新建方案保持内存草稿，只有有效保存或执行后写盘；写盘使用临时文件替换。
- 数据路径相对于 EXE 目录。QML 和 PNG 资源在打包后相对于 PyInstaller `_MEIPASS`。

## 功能约束

- 五端默认路径为 `Web\Backend`、`Service`、`Web\Front`、`App`、`Kanban`。
- Visual Studio 的默认运行方式是 `Debug.StartWithoutDebugging`；HBuilderX 通过同目录 `cli.exe` 启动、导入、运行 Android；前端和看板运行各自配置的命令。
- C# 发布找可运行入口 `.csproj` 并完整执行 `dotnet publish -c Release`，不能只复制最新 DLL。前端使用 `npm run build:prod`，看板使用 `npm run build`；手机端无发布。
- 前端和看板发布需给 Vue CLI 传 `--dest <本次发布目录>/dist`，直接生成产物，不清理各项目工作区旧 `dist`；成功日志和完整产物都在同一个时间戳目录。
- 后台任务用 Qt 信号回传状态和日志。进程标准输出与错误合并到 `publish.log`，以退出码判定构建结果。UI 必须保持响应。
- 发布取消必须终止构建进程树，日志写明“发布已取消”，且不得把部分产物标记为发布成功；重试使用独立时间戳目录。
- “打开最新”优先打开有成功发布日志的时间戳目录。主窗口与 EXE 使用鲸鱼娘图标。
- SVN 设置按方案保存在 `projects.json`，每日自动更新记录在 `data/svn-state.json`。仓库 URL 只读工作副本的 `.svn/wc.db`；更新与提交使用 TortoiseSVN 窗口。提交日志从对应端的 `AGENTS.md` 提取为可编辑草稿，最终提交由用户在 TortoiseSVN 确认。调试时可用 `PROJECT_MANAGER_DISABLE_AUTO_SVN=1` 禁用自动更新。
- 发布、打开项目和 SVN 更新的等待界面使用 `qml/assets/` 的鲸鱼娘角色动作、随机提示气泡。测试启动时避免对用户工作副本触发真实 SVN 更新或提交。

## 构建与验证

使用 Python 3.12、PySide6 6.8.3 和 PyInstaller 6.16。`vendor-stable/` 是项目内隔离依赖；构建命令见 README。修改后至少检查旧配置中的方案和五端、草稿保存、主题切换、目录选择、打开/运行、发布日志、最终单文件 EXE 无控制台启动。旧版 EXE 已备份在 `legacy-winforms/`。

打包前必须确认 `vendor-stable/PySide6/plugins/platforms/qwindows.dll` 和 `vendor-stable/PySide6/qml/QtQuick` 存在。只检查进程存活不足以证明启动成功，必须确认实际主窗口标题为“项目管理器”，且没有 Qt 平台插件错误对话框。
