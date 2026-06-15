# 大V舆情分析系统 — 项目上下文

## 一、项目概述

**项目路径**：`E:\Workspace\大V舆情分析`
**GitHub 仓库**：https://github.com/HYRXYT/daily-opinion-miner
**本地端口**：8001
**启动方式**：`cd E:\Workspace\大V舆情分析 && python main.py`（本地运行，非 Docker）
**UI 风格**：Anthropic 暖白色主题，Vue 3 CDN 单文件应用

## 二、核心功能

| Tab | 功能 | 说明 |
|-----|------|------|
| **博主管理** | 添加/删除博主 | 支持雪球、B站、小红书、东方财富 |
| **帖子浏览器** | 多栏浏览帖子+评论 | 左栏列表（分页30条）+ 右栏详情+评论区，支持筛选博主/平台/类型/时间 |
| **分析结果** | LLM 个股提取+舆论总结 | 勾选帖子 → LLM 分析 → 个股信号表+趋势总结 |
| **股票排行** | 综合评分排行 | 所有博主提及的股票按看多率排序 |
| **博主评分** | 涨停命中验证 | 涨停板 × 博主提及交叉比对，评分排行 |
| **设置** | LLM 配置 | OpenAI 格式，支持小米 MiMo 等 |

## 三、技术架构

```
Python FastAPI + Vue 3 CDN（单文件 index.html）
├── crawler/        爬取层（Playwright 绕过 WBF）
│   ├── xueqiu.py       雪球（WBI 签名 + Playwright）
│   ├── bilibili.py     B站（WBI 签名 + Playwright）
│   └── manager.py      爬取管理器
├── analyzer/       LLM 分析层
│   ├── opinion_analyzer.py   股票提取+趋势总结
│   └── prompts.py            Prompt 模板
├── service/        业务逻辑层
│   ├── blogger_service.py    博主管理
│   ├── scorer.py             涨停命中+博主评分
│   ├── opinion_service.py    帖子分析编排
│   └── dsa_bridge.py         原系统桥接
├── api/            API 层
│   ├── bloggers.py           博主 CRUD
│   ├── opinion.py            帖子+分析
│   ├── scorer.py             评分+画像
│   ├── ranking.py            股票排行
│   ├── config.py             LLM 配置
│   ├── realtime.py           SSE 实时采集
│   └── health.py             健康检查
├── storage/        存储层
│   ├── database.py           SQLite 初始化
│   └── repositories.py       数据访问
└── web/            前端
    └── index.html            Vue 3 单文件应用
```

## 四、数据库表

| 表名 | 说明 | 当前数据量 |
|------|------|-----------|
| bloggers | 博主信息 | 4 条 |
| posts | 帖子+评论 | ~200+ 条 |
| blogger_mentions | 提及的股票 | 140 条 |
| limit_up_daily | 每日涨停板 | 146 条 |
| hit_record | 涨停命中 | 0 条 |
| opinion_results | 分析结果 | 26 条 |
| blogger_profiles | 博主画像 | 0 条 |
| analysis_sessions | 分析会话 | 3 条 |

## 五、配置文件

**`.env`**（关键配置）：
```
OPENAI_API_KEY=tp-csyjhgmnunu27xt3nbt3jimzws0323slsxabezu9tfrg70ye
OPENAI_BASE_URL=https://token-plan-cn.xiaomimimo.com/v1
OPENAI_MODEL=mimo-v2.5-pro
DSA_API_URL=http://localhost:8000
PORT=8001
XUEQIU_COOKIE=<从浏览器获取>
```

**Xueqiu Cookie 获取方法**：
- 运行 `python get_xueqiu_cookie.py` 弹出浏览器
- 登录雪球后自动提取保存到 .env

## 六、关键依赖

```
FastAPI, uvicorn, litellm, requests, playwright, akshare, beautifulsoup4, pydantic, python-dotenv
```

## 七、已知问题

1. **Docker 中雪球不可用**：阿里云 WAF 在 Docker 无头浏览器中会触发滑动验证，只能本地运行
2. **B站 API 有 WAF**：需要 WBI 签名 + Playwright
3. **涨停命中率低**：博主提到的股票和涨停板暂无重合数据（需要更多时间积累）
4. **实时采集 SSE**：后台定时轮询 + EventSource 推送新帖子到前端

## 八、相关项目

- **AI股票跟单**（`E:\Workspace\AI股票跟单`）：大V分析系统的深度分析后端
  - 端口：8000
  - 通过 `service/dsa_bridge.py` 调用其 API
  - 功能：个股技术分析、K线、资金流、新闻、AI 决策报告

## 九、启动命令

```bash
# 启动
cd E:\Workspace\大V舆情分析 && python main.py

# 浏览器访问
http://localhost:8001/

# 获取雪球 Cookie
cd E:\Workspace\大V舆情分析 && python get_xueqiu_cookie.py

# 推送到 GitHub
cd E:\Workspace\大V舆情分析 && git add -A && git commit -m "描述" && git push
```

## 十、重构设计文档

完整设计文档位于：`C:\Users\Kylinception\.claude\plans\unified-crunching-eclipse.md`

包含：产品定位、技术架构、UI/UX 设计、金融分析专业设计、数据流、API 设计、实施步骤等。
