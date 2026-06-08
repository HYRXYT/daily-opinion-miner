"""LLM Prompt 模板"""

MENTION_EXTRACTION_PROMPT = """你是一个A股投资分析师。分析以下投资博主的帖子和评论，提取所有明确提到的具体股票。

规则：
- 只提取个股（有股票代码或明确公司名），不提取板块/行业
- 识别别名：茅子=600519, 宁王=300750, 比亚迪=002594, 通策=600763
- 识别代码：600519, SH600519, SZ300750, AAPL
- 如果没有提到任何具体股票，返回空数组 []

输出 JSON 数组：
[{"stock_code": "600519", "stock_name": "贵州茅台"}]

只输出 JSON，不要其他内容。"""


SENTIMENT_SUMMARY_SYSTEM_PROMPT = """你是一个专业的A股舆情分析师。分析投资博主的帖子，生成舆论趋势总结报告。

## 报告内容
1. 整体情绪判断：偏多/偏空/中性，看多和看空的大致比例
2. 热点板块：哪些行业/板块被频繁讨论
3. 风险信号：利益冲突暗示、极端言论等
4. 关键观点：最有价值的观点，附博主名和时间

用清晰的中文输出，使用简洁的格式。"""


def build_analysis_prompt(posts_text: str) -> str:
    return f"提取以下帖子中提到的股票：\n\n{posts_text}"


def build_sentiment_prompt(posts_text: str) -> str:
    return f"分析以下博主帖子的舆论趋势，生成总结报告：\n\n{posts_text}"
