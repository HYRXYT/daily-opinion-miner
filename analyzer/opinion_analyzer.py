# -*- coding: utf-8 -*-
"""LLM 舆情分析器"""
import json
import logging
import os
import re
from datetime import datetime
from typing import List, Optional

import litellm

from analyzer.prompts import (
    OPINION_ANALYSIS_SYSTEM_PROMPT,
    SENTIMENT_SUMMARY_SYSTEM_PROMPT,
    build_analysis_prompt,
    build_sentiment_prompt,
)
from crawler.models import OpinionResult, classify_board

logger = logging.getLogger(__name__)


def _extract_json(text: str) -> str:
    """从 LLM 输出中提取 JSON"""
    # 尝试找到 ```json ... ``` 代码块
    m = re.search(r"```(?:json)?\s*\n?(.*?)```", text, re.DOTALL)
    if m:
        return m.group(1).strip()
    # 尝试找到 [ ... ] 数组
    m = re.search(r"\[.*\]", text, re.DOTALL)
    if m:
        return m.group(0)
    return text.strip()


def analyze_posts(posts: List[dict], model: Optional[str] = None) -> List[OpinionResult]:
    """用 LLM 分析博主帖子，提取股票和态度"""
    if not posts:
        return []

    model = model or os.getenv("OPENAI_MODEL", "mimo-v2.5-pro")
    base_url = os.getenv("OPENAI_BASE_URL", "")
    api_key = os.getenv("OPENAI_API_KEY", "")

    # 组装帖子文本
    lines = []
    for p in posts:
        blogger = p.get("blogger_name", "未知")
        content = p.get("content", "")
        pub_time = p.get("publish_time", "")
        if isinstance(pub_time, datetime):
            pub_time = pub_time.strftime("%Y-%m-%d %H:%M")
        lines.append(f"[{blogger} | {pub_time}] {content}")

    posts_text = "\n".join(lines)

    # 如果帖子太多，截断
    if len(posts_text) > 8000:
        posts_text = posts_text[:8000] + "\n...(已截断)"

    try:
        wire_model = f"openai/{model}"
        response = litellm.completion(
            model=wire_model,
            api_key=api_key,
            api_base=base_url,
            messages=[
                {"role": "system", "content": OPINION_ANALYSIS_SYSTEM_PROMPT},
                {"role": "user", "content": build_analysis_prompt(posts_text)},
            ],
            temperature=0.3,
            max_tokens=4000,
        )

        raw_output = response.choices[0].message.content
        logger.info("LLM 分析完成，输出长度: %d", len(raw_output))

        # 解析 JSON
        json_str = _extract_json(raw_output)
        items = json.loads(json_str)

        results = []
        for item in items:
            if not isinstance(item, dict):
                continue
            stock_code = str(item.get("stock_code", "")).strip()
            if not stock_code:
                continue

            attitude = item.get("attitude", "讨论")
            if attitude not in ("看好", "看空", "中性", "讨论"):
                attitude = "讨论"

            confidence = float(item.get("confidence", 0.5))
            confidence = max(0.0, min(1.0, confidence))

            results.append(OpinionResult(
                stock_code=stock_code,
                stock_name=item.get("stock_name", ""),
                attitude=attitude,
                confidence=confidence,
                key_points=item.get("key_points", []),
                risk_signals=item.get("risk_signals", []),
                mentioned_by=item.get("mentioned_by", []),
                mention_count=int(item.get("mention_count", 1)),
                board_type=classify_board(stock_code),
            ))

        # 合并同一只股票的多次提及
        merged = _merge_results(results)
        logger.info("分析结果: %d 只股票", len(merged))
        return merged

    except json.JSONDecodeError as e:
        logger.error("LLM 输出 JSON 解析失败: %s\n原始输出: %s", e, raw_output[:500])
        return []
    except Exception as e:
        logger.error("LLM 分析失败: %s", e)
        return []


def _merge_results(results: List[OpinionResult]) -> List[OpinionResult]:
    """合并同一股票的多个分析结果"""
    by_code = {}
    for r in results:
        key = r.stock_code
        if key in by_code:
            existing = by_code[key]
            existing.mention_count += r.mention_count
            existing.mentioned_by.extend(r.mentioned_by)
            existing.key_points.extend(r.key_points)
            existing.risk_signals.extend(r.risk_signals)
            # 取更高的置信度
            if r.confidence > existing.confidence:
                existing.confidence = r.confidence
                existing.attitude = r.attitude
            if not existing.stock_name and r.stock_name:
                existing.stock_name = r.stock_name
        else:
            by_code[key] = r

    return list(by_code.values())


def analyze_sentiment(posts: List[dict], model: Optional[str] = None) -> str:
    """LLM 分析舆论趋势，返回自然语言总结"""
    if not posts:
        return "暂无帖子数据。"

    model = model or os.getenv("OPENAI_MODEL", "mimo-v2.5-pro")
    base_url = os.getenv("OPENAI_BASE_URL", "")
    api_key = os.getenv("OPENAI_API_KEY", "")

    lines = []
    for p in posts:
        blogger = p.get("blogger_name", "未知")
        content = p.get("content", "")
        pub_time = p.get("publish_time", "")
        if isinstance(pub_time, datetime):
            pub_time = pub_time.strftime("%Y-%m-%d %H:%M")
        platform = p.get("platform", "")
        lines.append(f"[{blogger} | {platform} | {pub_time}] {content}")

    posts_text = "\n".join(lines)
    if len(posts_text) > 10000:
        posts_text = posts_text[:10000] + "\n...(已截断)"

    try:
        wire_model = f"openai/{model}"
        response = litellm.completion(
            model=wire_model,
            api_key=api_key,
            api_base=base_url,
            messages=[
                {"role": "system", "content": SENTIMENT_SUMMARY_SYSTEM_PROMPT},
                {"role": "user", "content": build_sentiment_prompt(posts_text)},
            ],
            temperature=0.5,
            max_tokens=2000,
        )
        return response.choices[0].message.content.strip()
    except Exception as e:
        logger.error("趋势总结分析失败: %s", e)
        return f"分析失败: {str(e)[:100]}"
