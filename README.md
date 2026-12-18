# dz-wx-knowledge_challenge

一个智能学习微信小程序,大模型生成你想学习的相关知识问题,或者你有自己的题库亦可上传。

> 🚧 **本仓库处于复现开发阶段(Phase 1 数据层进行中)**,正在以「开发者 + AI 协作」的企业级 Vibecoding 方式,复现开源项目 [liyupi/yu-ai-learn](https://github.com/liyupi/yu-ai-learn),并进行两项技术栈替换。完整带教步骤、人机分工、Git 节奏以及 OpenSpec 过程文档(proposal / design / tasks)均在开发者本地维护,按约定不随本仓库发布。

## 一、复现目标与技术栈调整

复现原项目的完整业务能力:一句话 AI 出题、联网搜索出题、闯关答题与即时讲解、AI 通关复盘报告、私有文档 RAG 知识库出题、AI 配图、微信静默登录与历史记录、Docker 部署上线。

在复现过程中完成两项技术替换:

| 层面 | 原项目 | 本仓库(复现) |
| --- | --- | --- |
| 前端框架 | Taro 4 + React 18 + TSX | **Taro 4 + Vue 3(`<script setup>` + TypeScript)** |
| 关系数据库 | MySQL 8 + aiomysql | **PostgreSQL 16 + asyncpg** |
| 向量数据库 | Chroma 本地向量库 | **pgvector(PostgreSQL 扩展,业务库/向量库合一)** |
| 向量集成 | langchain-chroma | langchain-postgres(PGVector) |
| 后端 / AI 编排 | FastAPI · LangChain · LangGraph · DeepSeek | 保持不变(平移) |
| 工程方法 | OpenSpec 规范驱动(SDD)+ AI 协作 Skills | 沿用并强制执行 |

**复现红线**:前后端 HTTP API 契约(请求路径、请求体、统一响应体 `{code,message,data}`、字段命名)与原项目保持一致,只替换内部实现,不改变用户可见行为。

## 二、目录结构(规划)

```text
dz-wx-knowledge_challenge/
├── frontend/          # Taro 4 + Vue3 + TypeScript 微信小程序(Phase 4 建立)
├── backend/           # FastAPI + LangChain/LangGraph + PostgreSQL/pgvector(Phase 1~3)
├── .github/
│   ├── prompts/       # /opsx:propose、apply、explore、archive 提示词
│   └── skills/        # OpenSpec 各阶段 Agent Skills
├── docs/              # 运行、部署与设计文档(随阶段补充)
└── LICENSE            # 沿用上游 MIT 协议
```

## 三、企业开发工作流(本仓库强制遵守)

1. **分支模型(GitHub Flow)**:`main` 为受保护主干,只接受 Pull Request 合并;每个任务在 `feature/p<阶段>-<名称>` 分支开发。
2. **提交规范(Conventional Commits)**:`<type>(<scope>): <subject>`,例如 `feat(db): 迁移 schema 至 PostgreSQL 并启用 pgvector`。
3. **规范驱动(OpenSpec SDD)**:每个功能性变更先 `/opsx:propose` 产出 `proposal.md` / `design.md` / `tasks.md` / `specs`,人工评审后再 `/opsx:apply` 由 AI 实现,合入后 `/opsx:archive` 归档。
4. **人机分工**:人负责需求决策、密钥管理、代码 Review 与合并;AI 负责起草提案、生成/迁移代码、跑测试与起草提交信息。**AI 不得直接推送 main、不得绕过 PR;所有 AI 产出必须经人工 Review diff 后才能合入。**
5. **小步提交、频繁推送**:一个阶段按模块拆成多个语义化提交并推送,保证每一步可回滚。

> 复现整体分为 P0 基建 → P1 数据层 → P2 后端 → P3 向量层 → P4 前端 Vue3 → P5 测试联调 → P6 部署六个阶段;各阶段详细计划、验收标准与 OpenSpec 变更文档由开发者在本地维护,并按小步 Pull Request 推进,不提交到本仓库。

## 四、本地运行

> ⏳ 工程仍在搭建中。Phase 1 完成后这里会补充 PostgreSQL + pgvector 的 `docker compose` 启动方式、后端环境变量与启动命令;Phase 4 完成后补充 Taro Vue3 小程序的安装与微信开发者工具导入步骤。

## 五、上游来源与许可

本项目基于 [liyupi/yu-ai-learn](https://github.com/liyupi/yu-ai-learn)(MIT License)进行学习性复现与技术栈迁移,原始版权声明保留在 [LICENSE](./LICENSE) 中。复现产生的修改与新增代码以本仓库为准。
