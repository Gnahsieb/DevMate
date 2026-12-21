# DevMate

DevMate 是一款 Windows 桌面开发工作台。把后端、Service、前端、手机端和看板放进同一个方案，就能批量打开开发工具、运行组件、打包发布，还可以管理 SVN 工作副本或用 AI 辅助开发。

## 下载与使用

1. [下载 Windows x64 免安装版 DevMate.exe](https://github.com/Gnahsieb/DevMate/releases/latest/download/DevMate.exe)，放进一个可写的独立文件夹，双击运行。无需安装 Python。
2. 进入「项目管理」→「新建方案」，选择项目总目录，勾选组件并保存。按项目需要安装对应的开发工具。
3. AI 服务可选。使用远程模型时，对话、附件和按需读取的项目内容可能发送至所选服务。请只在可信项目中允许写入和运行测试。

配置和对话默认保存在程序旁的 `data/` 目录中。更新前请先退出应用，在原目录替换 EXE，并保留自己的数据。分享时请直接转发[版本下载页](https://github.com/Gnahsieb/DevMate/releases/latest)。

[系统功能说明](系统功能说明.md) · [AI 模型与权限说明](AI模型使用说明.md)

## 配置开发工具

打开左下角「设置 → 开发工具」。三个工具分别选择 `devenv.exe`、`Code.exe`、`HBuilderX.exe`，也可以粘贴包含对应程序的目录。HBuilderX 运行 Android 还需要同目录的 `cli.exe`。

点击「自动检测」会把检测到的路径填入输入框。点击「保存路径」后，当前工作区的所有方案共用这些路径。清空某一项并保存后，该工具会在使用时自动查找。路径保存在工作区的 `data/settings.json` 中。

## 源码启动（Windows x64）

安装 Python 3.12 后，在源码根目录打开 PowerShell，依次运行以下命令。

```powershell
python -m pip install --target vendor-stable -r requirements.txt
$env:PYTHONPATH = (Resolve-Path vendor-stable).Path
python manager.py
```

## 项目管理

打开工作台后，左侧按项目列出对话，右键可置顶、重命名、复制、导出或删除。在「项目管理」切换或新建方案，为后端、Service、前端、手机端和看板配置路径与命令。右上方的「保存」仅保存配置，「一键执行」会保存并按勾选项打开工具和运行组件。设置页提供“白色”和“数码宝贝”两套皮肤。

新方案在明确保存前只是草稿。配置保存在 `data/projects.json`，皮肤保存在 `data/settings.json`。历史产物和每次发布日志保存在 `发布包/<方案>/<端>/<时间戳>/`。每端的“打开最新”只优先打开成功发布的目录。

发布窗口支持“取消发布”：会终止构建进程及其子进程，日志记录“发布已取消”；取消后的产物目录可能不完整，不会被“打开最新”当作成功版本。发布窗口使用独立的动态进度卡片和构建日志区，忙碌遮罩不再重复显示角色动画。

小鲸娘现在是独立于主界面的透明置顶窗口，项目管理器缩小或最小化后仍会显示，且不会额外占用一个普通任务栏入口。宠物支持点击互动和自由拖拽；拖到屏幕左右边缘会自动缩成探头状态，健康提醒触发时才会完整出现。设置页可分别启用喝水提醒与站立提醒，并设置 5–240 分钟的提醒间隔。提醒会使用专门的喝水或伸展动作，开关与间隔保存在 `data/settings.json`。

后端和 Service 用 Visual Studio 执行“不调试运行”，发布使用完整 `dotnet publish -c Release`。前端默认路径为 `Web\Front`，发布命令 `npm run build:prod`；看板发布命令 `npm run build`。两者通过 Vue CLI 的 `--dest` 直接构建到本次发布目录，不清理工作区原有的 `dist`。手机端由 HBuilderX CLI 导入并运行到 Android，不提供发布操作。

如果组件配置了以管理员权限启动，Windows 可能弹出 UAC 确认。该设置不影响发布。

每个方案的“SVN 设置”可单独指定工作副本目录、启用每日首次打开自动更新，并显示从 `.svn/wc.db` 读取的仓库地址。更新、查看改动、提交历史、仓库浏览与提交通过本机 TortoiseSVN 窗口执行；提交窗口会从对应端的 `AGENTS.md` 最新记录预填日志，最终提交前请检查文件与文字。每日启动记录保存在 `data/svn-state.json`。TortoiseSVN 的更新窗口若需要登录或处理冲突，需在该窗口完成；程序只记录窗口结束，不能据此判定仓库更新成功。开发调试时可设置 `PROJECT_MANAGER_DISABLE_AUTO_SVN=1` 避免触发自动更新。

若出现 `Can't open registry key 'Software\\Tigris.org\\Subversion\\config'`，检查是否从受限调试环境启动了程序；此环境可能禁止读取用户注册表。程序会在调用前检查并显示原因。请从普通 PowerShell 手动运行 `manager.py` 验证 TortoiseSVN。

## DevMate 工作台

选中项目后，在输入框描述需求，按 Enter 开始。左下角「＋」添加资料、限定本轮目录或打开执行设置。旁边可切换「完全访问」「默认权限」「只读」，初始为当前项目完全访问。执行期间可排队一条补充需求。点击「已执行 … 步」展开命令和输出，改动可在本轮回复下方撤回。测试以当前 Windows 账户运行，只用于可信项目。

**项目 Agent** 使用工作台已选的模型。普通消息交给模型判断对话意图，源码需要由模型主动请求。进入开发任务后，模型可分步规划、检索、编辑、选择测试、分析诊断和修复。每次写入都要重新验证本版改动。展开「验收结果」能看到每个条件引用的真实文件或命令，未完成项留在原对话中供继续处理。

输入 `/` 搜索技能。`/ask` 只读分析，`/review` 在对话内预览差异，`/test` 只运行测试，`/scope` 调整组件和验证方式。个人技能放在 `data/skills/<技能名>/SKILL.md`，在各项目中通过 `/技能名` 调用。详见 [操作与权限说明](AI模型使用说明.md)。

`skill_commands.py` 只解析开头的显式命令，`ui_text.py` 仅供 `/replace` 使用。`workbench.py` 负责模型选择项目工具时的对话衔接，`agent_bridge.py` 管理权限和 Qt 事件，`coding_agent.py` 负责模型操作循环，`agent_protocol.py` 校验单步 JSON 操作并说明需要纠正的格式，`agent_plan.py` 管理验收条件和本次改动的证据。`agent_workspace.py` 管理文件和加密备份，`agent_attachments.py` 处理显式添加的资料。`agent_tests.py` 检测测试入口并管理进程树，`agent_commands.py` 解析定向检查，`agent_verification.py` 对照诊断并汇总结果。通过 `python -m unittest discover -s tests` 运行测试。

本地模式可使用 `/plan`、`/replace` 和 `/test`。通过输入框下方的模型菜单或「设置 → AI 模型」配置兼容 Chat Completions 的服务后，可持续对话、按需查阅项目代码、修改多文件功能并根据报错修复。历史消息可按项目和内容查找。

「项目管理」与会话共用工作台侧栏。模型请求显示实时用时，流式回复支持独立代码块和表格。点击代码块可复制或保存源码，文件卡片可保存文档，多份文件可打包为 ZIP。原始回复仍存于对话记录，展示时解析旧记录，无需迁移数据。

回复解析、语法着色和文件生成分别位于 `reply_blocks.py`、`source_colors.py` 和 `reply_files.py`。模型按带有 `filename="文件名"` 的 Markdown 代码块返回材料。程序仅接受文件名建议，由用户选择最终路径。文件导出只用 Python 标准库和 PySide6，无需本机安装 Office。

## 开发

源码为 `manager.py` 和 `qml/Main.qml`，依赖 Python 3.12、PySide6 6.8.3、PyInstaller 6.16。若在项目内安装依赖，设置 `PYTHONPATH=vendor-stable` 后运行 `python manager.py`。

构建无控制台的单文件程序。保留旧入口，以兼容按窗口标题查找程序的脚本。

```powershell
$env:PYTHONPATH = (Resolve-Path vendor-stable).Path
python -m PyInstaller --noconfirm --clean 项目管理器.spec
Copy-Item -LiteralPath 'dist\项目管理器.exe' -Destination 'dist\DevMate.exe'
```

打包前确认 `vendor-stable/PySide6/plugins/platforms/qwindows.dll` 和 `vendor-stable/PySide6/qml/QtQuick` 均存在。构建后验证实际主窗口。`DevMate.exe` 的标题为「DevMate」，兼容入口 `项目管理器.exe` 的标题为「项目管理器」。

安装包默认安装到 `%LOCALAPPDATA%\ProjectManager\DevMate.exe`。预览版本存放在该目录下各自的版本文件夹中。程序读取同目录 `workspace-location.txt` 指定的工作区，从该目录读取配置并写入发布包。没有此文件时使用程序所在目录。

生成双击安装包时，先构建应用，再运行以下命令。

```powershell
$payload = (Resolve-Path 'dist\DevMate.exe').Path
$icon = (Resolve-Path 'project-manager.ico').Path
$downloads = Join-Path $env:USERPROFILE 'Downloads'
python -m PyInstaller --noconfirm --onefile --windowed --name DevMate安装包 --icon $icon --runtime-tmpdir '%LOCALAPPDATA%\ProjectManager\SetupTemp' --add-data "$payload;payload" --add-data "$icon;payload" --distpath $downloads --specpath build installer.py
```

从下载目录双击安装包。安装包更新当前用户安装目录中的程序与桌面快捷方式。已有安装继续使用已登记的工作区。
