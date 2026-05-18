# AGENTS.md

## Project Overview

This repository is the "中安 AI 报价系统".

- Backend: FastAPI service under `工程代码/backend`
- Frontend: static debug pages under `工程代码/frontend`
- Pricing engine: `工程代码/核价计算引擎`
- Product docs: `需求文档`

The current backend flow is:

1. Frontend sends chat messages to `POST /api/chat/message`
2. DeepSeek extracts or updates `quote_context`
3. Backend merges the context
4. Backend calls the pricing engine when the context is complete
5. DeepSeek rewrites the quote into customer-friendly language

## Working Rules

- Keep changes narrow and aligned with the existing architecture.
- Do not reintroduce local rule-based fallback logic unless the user explicitly asks for it.
- Do not move secrets into code or docs. Keep all API keys in `工程代码/backend/.env`.
- If an API or response shape changes, update the matching file under `需求文档/接口文档/` in the same change.
- Preserve the pricing formula behavior unless the user explicitly asks to change the calculation rules.
- Do not revert unrelated user changes.

## Backend Conventions

- Main app entry: `工程代码/backend/app/main.py`
- Chat router: `工程代码/backend/app/routers/chat.py`
- Quote router: `工程代码/backend/app/routers/quote.py`
- Chat engine: `工程代码/backend/app/services/chat_engine.py`
- DeepSeek client: `工程代码/backend/app/services/deepseek_client.py`
- Prompt builder: `工程代码/backend/app/services/knowledge_prompt.py`
- Calculator: `工程代码/backend/app/services/calculator.py`

The chat service is session-based and keeps state in memory. The important structured state is `quote_context`, not a separate explicit stage machine.

## Documentation Rules

- Any interface change must be reflected in:
  - `需求文档/接口文档/聊天接口.md`
  - `需求文档/接口文档/报价接口.md`
- If workflow or product logic changes, update `需求文档/开发计划.md` as well.

## Testing and Verification

Run backend tests from the backend directory:

```bash
cd 工程代码/backend
python3 -m pytest -q
```

For focused checks, run the relevant test file directly, for example:

```bash
python3 -m pytest -q tests/test_chat_api.py
```

If you change the API surface, verify the FastAPI routes and response payloads against the tests and docs.

## Path Discipline

- Verify the live filesystem path before editing.
- Prefer the actual current workspace paths over assumed folder names.
- Keep generated artifacts and temporary scripts out of the repo unless they are intentionally part of the solution.

