# 日笺 · Dayfolio

日笺是一款本地优先的中文 AI 手账。打开当天的页面，在同一个输入框里安排工作、留下一段随笔，或找回以前写过的事。数据保存在自己的 SQLite 数据库里。网页可独立使用，macOS 也可以用原生窗口打开。

![日笺桌面预览，展示日历、待办、番茄钟与聊天输入框](docs/dayfolio-preview.png)

## 可以怎样用

| 在输入框里说 | 日笺会做什么 |
| --- | --- |
| 明天下午有两小时，要改简历、复习 SQL，先帮我排一下 | 给出带日期的计划；回复「按这个安排保存」后写入 Todo |
| 记日记：今天第一次把自己的项目讲清楚了 | 保存冒号后的原话，可以在「思考随笔」中编辑 |
| 我哪天提过讲项目这件事 | 在本地记录中查找，返回日期、匹配片段和原文入口 |
| 查一下最新的技术资料 | 配置搜索服务后返回可点击来源；未配置时会提示当前能力 |

- **任务与回顾**　可以勾选、改期或编辑待办。每周日北京时间 21:00，服务用已完成的任务和保存的随笔生成周报，附原文入口。自动总结需要配置 DeepSeek，服务重新启动后会补发到期的周报。
- **番茄钟**　每轮专注 25 分钟，短休息 5 分钟，每四轮可长休息 15 分钟。支持暂停、继续、重置和刷新恢复。
- **个性化**　上传自己的照片，侧栏和输入框会随背景取色。智能伙伴有 26 个动作，支持拖动、缩放和点击切换；输入时它会捧起书。
- **聊天**　Enter 发送，Shift + Enter 换行。支持流式回复、停止和重新生成。任务和日记独立于聊天保存。

## 快速开始

需要 Python 3.9 或更高版本。日常使用无需安装 Node.js。以下命令在 macOS 或 Linux 终端运行。

```bash
git clone https://github.com/wangnn0506/dayfolio.git
cd dayfolio
python3 -m venv .venv
. .venv/bin/activate
python -m pip install -r assistant/requirements.txt
python -m uvicorn main:app --app-dir assistant --host 127.0.0.1 --port 8765
```

打开 [本机日笺](http://127.0.0.1:8765/journal/)。首次启动会创建空手账。无需密钥即可试用手动待办、随笔、本地检索和番茄钟。服务面向本机单用户，请使用默认回环地址和单个 worker。

**macOS 桌面窗口**　也可在项目根目录运行 `./start.command` 启动服务。安装 Xcode Command Line Tools 后，运行 `./build.command`，再打开生成的 `日笺.app`。应用通过相邻的启动脚本定位项目，请将它保留在仓库目录中。

## 配置 AI 与联网搜索

在项目根目录执行一次，再在文本编辑器里打开 `assistant/.env`，填写自己的密钥。

```bash
(umask 077 && cp -n assistant/.env.example assistant/.env)
```

| 环境变量 | 用途 |
| --- | --- |
| `DEEPSEEK_API_KEY` | 启用自然语言分类、问答、润色与周报 |
| `DEEPSEEK_MODEL` | 填写账号可用的 Chat Completions 模型 ID |
| `TAVILY_API_KEY` | 启用 Tavily 通用网页检索 |
| `SEARCH_PROVIDER` | 可选 `tavily` 或 `stackoverflow`；后者仅检索公开技术问答 |
| `DAYNOTE_DB` | 可选，自定义 SQLite 文件路径 |
| `CONTEXT_THRESHOLD` | 触发旧对话摘要的消息数，默认 16；保留最近四条原文 |

修改后重启服务。模型和搜索分别配置。模型调用会向 DeepSeek 发送处理请求所需的对话上下文或相关原文；外部搜索只发送提取的关键词与检索参数。[助手配置与例子](assistant/README.md)

## 数据和备份

任务、随笔、会话、周报和上传的背景保存在 `assistant/data/daynote.sqlite3`。停止服务后复制整个 `assistant/data/` 目录即可备份；恢复时在服务停止期间放回该目录。侧栏偏好、伙伴位置与番茄钟进度保存在当前浏览器或桌面窗口的本地存储。默认时区为 `Asia/Shanghai`。

旧版 macOS 手账的默认数据库首次发现 `~/Library/Application Support/Dayfolio/days.json` 时会导入旧记录，并保留原文件。

## 开发与测试

后端在 `assistant/`，使用 FastAPI、SQLite 和 SSE；前端在 `web/`，由同一服务直接提供 HTML、CSS 和 JavaScript；`native/` 包含 macOS 的 Swift 窗口。

激活虚拟环境后运行后端回归。测试使用临时数据库。

```bash
cd assistant
python -m unittest discover -s tests -v
```

浏览器验收还需要 Node.js 和 Chrome。在同一目录运行以下命令；Linux 可将 `CHROME_PATH` 改为本机 Chrome 或 Chromium 可执行文件。

```bash
npm install --no-save --package-lock=false playwright-core
CHROME_PATH="/Applications/Google Chrome.app/Contents/MacOS/Google Chrome" python tests/run_browser.py
```

默认回归无需 API 密钥。真实模型和搜索联调需单独启用，见[助手测试说明](assistant/README.md#测试)。欢迎通过 Issue 提交反馈，或按[贡献指南](CONTRIBUTING.md)提交修改。

## 许可证

原创程序代码采用 [MIT License](LICENSE)。仓库保留当前版本的伙伴图集、背景和图标。图片与第三方标识的授权范围见[素材说明](ASSETS.md)。
