# -*- coding: utf-8 -*-
"""LLM 分析引擎"""
import json
import logging
import os
import re
from typing import List, Optional

import litellm

from analyzer.prompts import (
    MENTION_EXTRACTION_PROMPT, SENTIMENT_SUMMARY_SYSTEM_PROMPT,
    build_analysis_prompt, build_sentiment_prompt)
from crawler.models import classify_board, OpinionResult

logger = logging.getLogger(__name__)


def extract_mentions(posts: List[dict]) -> List[OpinionResult]:
    """从帖子中提取股票提及"""
    if not posts:
        return []
    model = os.getenv("OPENAI_MODEL", "mimo-v2.5-pro")
    base_url = os.getenv("OPENAI_BASE_URL", "")
    api_key = os.getenv("OPENAI_API_KEY", "")

    lines = []
    for p in posts:
        lines.append(f"[{p.get('blogger_name','')}|{str(p.get('publish_time',''))[:10]}] {p.get('content','')}")
    text = "\n".join(lines)[:8000]

    try:
        resp = litellm.completion(
            model=f"openai/{model}", api_key=api_key, api_base=base_url,
            messages=[
                {"role": "system", "content": MENTION_EXTRACTION_PROMPT},
                {"role": "user", "content": build_analysis_prompt(text)},
            ], temperature=0.1, max_tokens=2000)
        raw = resp.choices[0].message.content.strip()
        m = re.search(r"\[.*\]", raw, re.DOTALL)
        if m:
            items = json.loads(m.group(0))
            results = []
            for item in items:
                if isinstance(item, dict) and item.get("stock_code"):
                    for p in posts:
                        results.append(OpinionResult(
                            stock_code=item["stock_code"],
                            stock_name=item.get("stock_name", ""),
                            attitude=item.get("attitude", "讨论"),
                            confidence=0.8,
                            key_points=[],
                            risk_signals=[],
                            mentioned_by=[{"blogger": p.get("blogger_name", "")}],
                            mention_count=1,
                            board_type=classify_board(item["stock_code"])))
            return _merge_results(results)
    except Exception as e:
        logger.error("LLM 分析失败: %s", e)
    return []


def _merge_results(results: List[OpinionResult]) -> List[OpinionResult]:
    by_code = {}
    for r in results:
        if r.stock_code in by_code:
            existing = by_code[r.stock_code]
            existing.mention_count += r.mention_count
            existing.mentioned_by.extend(r.mentioned_by)
        else:
            by_code[r.stock_code] = r
    return list(by_code.values())


def summarize_sentiment(posts: List[dict]) -> str:
    """生成舆论趋势总结"""
    if not posts:
        return ""
    model = os.getenv("OPENAI_MODEL", "mimo-v2.5-pro")
    base_url = os.getenv("OPENAI_BASE_URL", "")
    api_key = os.getenv("OPENAI_API_KEY", "")

    lines = []
    for p in posts:
        lines.append(f"[{p.get('blogger_name','')}|{str(p.get('publish_time',''))[:10]}] {p.get('content','')}")
    text = "\n".join(lines)[:10000]

    try:
        resp = litellm.completion(
            model=f"openai/{model}", api_key=api_key, api_base=base_url,
            messages=[
                {"role": "system", "content": SENTIMENT_SUMMARY_SYSTEM_PROMPT},
                {"role": "user", "content": build_sentiment_prompt(text)},
            ], temperature=0.5, max_tokens=2000)
        return resp.choices[0].message.content.strip()
    except Exception as e:
        logger.error("趋势总结失败: %s", e)
        return f"分析失败: {str(e)[:100]}"
