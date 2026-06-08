# -*- coding: utf-8 -*-
"""与现有股票分析系统的 API 桥接"""
import logging
import os
from typing import List, Dict, Any, Optional

import requests

logger = logging.getLogger(__name__)


class DSABridge:
    """与 AI股票跟单系统的 HTTP API 通信"""

    def __init__(self, base_url: Optional[str] = None):
        self.base_url = (base_url or os.getenv("DSA_API_URL", "http://localhost:8000")).rstrip("/")

    def submit_analysis(self, stock_codes: List[str]) -> Dict[str, Any]:
        """批量提交股票到现有分析系统"""
        results = {}
        for code in stock_codes:
            try:
                resp = requests.post(
                    f"{self.base_url}/api/v1/analysis/analyze",
                    json={"stock_code": code, "report_type": "detailed"},
                    timeout=30,
                )
                if resp.status_code in (200, 201, 202):
                    data = resp.json()
                    results[code] = {"status": "submitted", "task_id": data.get("task_id", "")}
                    logger.info("提交分析: %s -> %s", code, data.get("task_id", "ok"))
                else:
                    results[code] = {"status": "error", "code": resp.status_code, "detail": resp.text[:200]}
                    logger.warning("提交分析失败: %s (status=%s)", code, resp.status_code)
            except requests.ConnectionError:
                results[code] = {"status": "error", "detail": "无法连接到分析系统，请确认 AI股票跟单 系统正在运行"}
                logger.error("无法连接到分析系统: %s", self.base_url)
                break
            except Exception as e:
                results[code] = {"status": "error", "detail": str(e)}
                logger.error("提交分析异常: %s - %s", code, e)

        return results

    def check_health(self) -> bool:
        """检查分析系统是否在线"""
        try:
            resp = requests.get(f"{self.base_url}/api/v1/health", timeout=5)
            return resp.status_code == 200
        except Exception:
            return False

    def get_analysis_result(self, task_id: str) -> Optional[Dict[str, Any]]:
        """查询分析任务结果"""
        try:
            resp = requests.get(
                f"{self.base_url}/api/v1/analysis/status/{task_id}",
                timeout=10,
            )
            if resp.status_code == 200:
                return resp.json()
        except Exception as e:
            logger.error("查询分析结果失败: %s - %s", task_id, e)
        return None

    def get_stock_history(self, stock_code: str, days: int = 30) -> Optional[Dict]:
        """获取股票历史分析报告"""
        try:
            resp = requests.get(
                f"{self.base_url}/api/v1/history",
                params={"stock_code": stock_code, "limit": 5},
                timeout=10,
            )
            if resp.status_code == 200:
                return resp.json()
        except Exception as e:
            logger.debug("获取历史报告失败: %s - %s", stock_code, e)
        return None

    def get_market_review(self) -> Optional[Dict]:
        """获取大盘复盘"""
        try:
            resp = requests.post(
                f"{self.base_url}/api/v1/analysis/market-review",
                timeout=60,
            )
            if resp.status_code in (200, 202):
                return resp.json()
        except Exception as e:
            logger.debug("获取大盘复盘失败: %s", e)
        return None
