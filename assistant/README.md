# 日序 · 个人 AI 助手

在日笺手账日期下方给「日笺助手」发消息，即可在同页安排工作、保存日记、查找个人记录和公开资料。后端使用 FastAPI + SQLite，前端是同源的 HTML、CSS 和 JavaScript。日常运行无需 Node 或前端构建。

## 启动

见[统一项目说明](../README.md)。模型配置位于本模块的 `.env`。

## 配置

修改 `assistant/.env` 后重启。已导出的进程环境变量优先。

| 变量 | 用途 |
| --- | --- |
| DEEPSEEK_API_KEY | 模型服务密钥。留空即可使用基础本地功能 |
| DEEPSEEK_MODEL | 默认 deepseek-flash，可填写账户可用的 Chat Completions 模型 |
| TAVILY_API_KEY | 通用公开网页检索密钥。配置后自动使用 Tavily |
| SEARCH_PROVIDER | 可指定 tavily，或使用无需密钥的 stackoverflow 检索 Stack Overflow 公开技术问答。全部留空时关闭联网检索 |
| CONTEXT_THRESHOLD | 历史消息超过此条数时压缩，默认 16，最小 4 |
| DAYNOTE_DB | 可选 SQLite 文件路径，建议填绝对路径。默认 data/daynote.sqlite3 |

可选的 Stack Overflow 检索通过 `SEARCH_PROVIDER=stackoverflow` 开启。若要搜索一般网页，配置 Tavily 并选择 `tavily`。没有搜索服务时，询问最新消息会得到明确的能力提示。没有模型密钥时，联网检索直接呈现来源和检索片段。跨天排程、自由对话、日记润色和基于原文的模型总结需要 DeepSeek。

服务端调用 DeepSeek 的 `POST /chat/completions`，以 Bearer 认证。理解意图使用 JSON 输出，流式回答读取 `choices[].delta.content` 并等待 `data: [DONE]`；忽略推理字段和 SSE 空行。公开网页检索使用独立服务。服务端只向搜索服务传递当前问题提取的关键词及检索参数。使用 DeepSeek 时，相关对话上下文、需润色的原文或用于回顾的日记会发送给 DeepSeek。密钥始终留在后端。[DeepSeek 接入文档](https://api-docs.deepseek.com/) · [流式接口](https://api-docs.deepseek.com/api/create-chat-completion/) · [Tavily Search](https://docs.tavily.com/documentation/api-reference/endpoint/search) · [Stack Exchange Search](https://api.stackexchange.com/docs/advanced-search)

## 常用操作

- **自动识别**。配置 DeepSeek 后，直接说“明天下午把简历发给小林”即可添加待办。分享当天的经历会按原话记入随笔，普通知识问题直接在聊天中回答。
- **先排后存**。发送“明天下午有两小时，要改简历、复习 SQL，先帮我排一下”，可查看具体日期、分配时段和估时假设。回复“按这个安排保存”后，排入时段的项目才出现在任务清单。有明确时长且排不下的项目会标为需推迟。
- **管理任务**。发送“添加任务：周五前交周报”“完成任务：交周报”“延期任务：交周报到下周五”“修改任务：交周报改为提交周报终稿”。匹配到多项时，回复界面列出的编号。也可直接点开任务编辑、改期，或勾选完成。改期会清空旧时段。
- **写日记**。发送“记日记：今天第一次把自己的项目讲清楚了”。冒号后的原话写入当天日记，同一天再次记录会另起一行追加。在手账中选择日期，点击“思考随笔”里的记录即可编辑。发送“整理一下今天的日记”查看润色稿，“确认替换”才写入。如果原文已变更，旧稿无法覆盖新内容。
- **回顾**。发送“做上周回顾”。结果依据该自然周的已保存日记，并附日期和原记录入口。本地模式返回日期和原文摘录。
- **搜索**。发送“我哪天提过讲项目这件事”“找一下我上周提到的面试准备”，或“本地搜索：SQL”。结果包含记录类型、日期、片段和可打开的原记录。发送“联网搜索：FastAPI 最近有什么技术问题”可查公开来源。
- **聊天**。Enter 发送，Shift+Enter 换行。页面只显示本次助手回复，刷新后清空展示。生成期间可点击停止，部分回复和会话上下文保存在本机。重新生成仅针对当前会话的最后一条回复。可点击本次回复下方的「重新生成」。

所有相对日期基于服务端收到消息时的 Asia/Shanghai 日期，周一为每周第一天。手账内未指定日期的直接添加任务默认安排到所选日期。“周五”取今天或下一个周五，“下周五”取下一个自然周的周五。

## 数据与实现

| 文件 | 职责 |
| --- | --- |
| main.py | HTTP 路由、事务写入、请求去重、流式消息与状态 |
| assistant_core.py | 操作意图、规划草稿、日期解析、个人记录搜索、回顾 |
| providers.py | DeepSeek 与独立搜索服务适配 |
| system_prompt.txt | 身份、职责、隐私与信息不足时的处理方式 |
| storage.py | SQLite 初始化与事务 |
| ../web/assistant.js | 同页助手和流式客户端 |
| tests/ | 后端回归、浏览器验收和可选的外部 API 验证 |

SQLite 单独保存 sessions、messages、tasks、diaries。删除会话仅级联删除该会话消息。任务和日记可以通过左侧入口跨会话访问。备份时先停止服务，再复制整个 `data/` 目录。密钥、数据库和虚拟环境已加入 .gitignore。

聊天 POST 只包含 session_id、message、request_id。后端加载该会话历史，超过阈值时对较早消息做有长度上限的摘录摘要，最近四条保留原文。正式记录从 SQLite 读取。业务写入和回执在同一事务提交。相同请求重试时复用原回复；已执行的写入在重新生成时重放回执，以避免重复创建。停止发生在事务提交之后时，已保存的记录仍保留。

## 测试

在项目根目录激活虚拟环境，进入 `assistant/` 后执行。测试使用临时 SQLite 文件，不触碰日常数据。

```bash
python -m unittest discover -s tests -v
```

浏览器回归需要 Node.js、playwright-core 和本机 Chrome。运行器会创建临时数据库、选择空闲端口、启动和关闭测试服务。macOS 示例：

```bash
npm install --no-save --package-lock=false playwright-core
export CHROME_PATH="/Applications/Google Chrome.app/Contents/MacOS/Google Chrome"
python tests/run_browser.py
```

实际调用公共搜索 API 的可选测试需要互联网。结果会随公开内容变化。

```bash
python tests/live_search.py
LIVE_SEARCH=1 python tests/run_browser.py
```

浏览器测试在统一手账页面验证确认保存、返回原文、日历日期、草稿分离、流式停止、刷新恢复、重新生成和移动端输入。

在测试命令前设置 `LIVE_INTENT=1` 可使用真实 DeepSeek 验证分类与问答，`LIVE_WEEK=1` 验证周总结，`LIVE_SUNDAY=1` 用模拟的周日时间验证真实模型生成与投递。以上三个开关一次使用一个，均使用临时数据库和本机配置的模型密钥，可能产生 API 费用。
