# 中安 AI 报价系统

基于大语言模型的 ISO 认证服务智能报价系统，支持 HTTP API 和钉钉机器人两种接入方式。

## 功能

- **智能聊天报价**：通过自然语言描述认证需求，AI 自动提取参数并计算报价
- **多轮对话**：支持分步骤收集报价信息，会话隔离，互不干扰
- **钉钉机器人**：通过 Stream 模式接入钉钉，群聊内按用户隔离会话
- **直接核价 API**：提供 REST API 直接调用核价引擎
- **前端助手**：配套聊天 UI 页面

## 技术栈

- **后端**：Python / FastAPI / uvicorn
- **AI**：DeepSeek API
- **机器人**：钉钉 Stream 模式 (dingtalk-stream)
- **测试**：pytest

## 快速开始

```bash
cd 工程代码/backend

# 安装依赖
pip install -r requirements.txt

# 配置环境变量
cp .env.example .env
# 编辑 .env，填入 DEEPSEEK_API_KEY 等配置

# 启动服务
python -m uvicorn app.main:app --reload --port 8000
```

访问 `http://127.0.0.1:8000/health` 确认服务正常。

## API 接口

| 方法 | 路径 | 说明 |
|------|------|------|
| POST | `/api/chat/message` | 发送聊天消息 |
| GET | `/api/chat/session` | 查询会话状态 |
| DELETE | `/api/chat/session` | 重置会话 |
| POST | `/api/quote/calculate` | 直接核价 |
| GET | `/api/quote/options` | 获取报价选项（体系、风险等级等） |
| GET | `/health` | 健康检查 |

### 聊天报价示例

```bash
curl -X POST http://127.0.0.1:8000/api/chat/message \
  -H "Content-Type: application/json" \
  -d '{"message":"焊接材料生产，24人，做QEH三体系，初审，没有特殊情况"}'
```

### 直接核价示例

```bash
curl -X POST http://127.0.0.1:8000/api/quote/calculate \
  -H "Content-Type: application/json" \
  -d '{
    "systems": ["Q", "E", "H"],
    "emp": 24,
    "risks": {"Q": "L2", "E": "L2", "H": "L2"},
    "audit_type": "initial",
    "manday_adjustments": {
      "reduce_conditions": [],
      "increase_conditions": [],
      "penalty_systems": [],
      "confirmed": true,
      "notes": "无明显特殊增减人日情况"
    }
  }'
```

## 运行测试

```bash
cd 工程代码/backend
python -m pytest -q
```

## 钉钉机器人配置

1. 在钉钉开放平台创建应用，启用机器人能力
2. 消息接收模式选择 Stream 模式
3. 将 `DINGTALK_CLIENT_ID` 和 `DINGTALK_CLIENT_SECRET` 填入 `.env`
4. 设置 `DINGTALK_BOT_ENABLED=true`
5. 启动后端，自动建立 Stream 长连接

## 项目结构

```
工程代码/
├── backend/
│   ├── app/
│   │   ├── main.py              # FastAPI 入口
│   │   ├── models/schemas.py    # 数据模型
│   │   ├── routers/
│   │   │   ├── chat.py          # 聊天接口
│   │   │   └── quote.py         # 核价接口
│   │   └── services/
│   │       ├── chat_engine.py       # 聊天引擎
│   │       ├── calculator.py        # 价格计算
│   │       ├── knowledge_prompt.py  # 知识库与 Prompt
│   │       ├── deepseek_client.py   # DeepSeek 客户端
│   │       └── dingtalk_bot.py      # 钉钉机器人
│   ├── tests/
│   ├── requirements.txt
│   └── .env.example
├── frontend/
│   └── chat_assistant_ui.html   # 聊天助手页面
└── 结构化上下文/                  # 业务规则文档
```
