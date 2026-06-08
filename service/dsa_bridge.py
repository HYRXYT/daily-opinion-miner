# -*- coding: utf-8 -*-
"""原系统桥接"""
import logging, os, requests
from typing import Any, Dict, List, Optional

logger = logging.getLogger(__name__)


class DSABridge:
    def __init__(self, base_url: Optional[str] = None):
        self.base_url = (base_url or os.getenv("DSA_API_URL", "http://localhost:8000")).rstrip("/")

    def check_health(self) -> bool:
        try:
            return requests.get(f"{self.base_url}/api/v1/health", timeout=5).status_code == 200
        except: return False

    def submit_analysis(self, stock_codes: List[str]) -> Dict[str, Any]:
        from typing import List, Dict, Any
        results = {}
        for code in stock_codes:
            try:
                r = requests.post(f"{self.base_url}/api/v1/analysis/analyze",
                    json={"stock_code": code}, timeout=30)
                if r.status_code in (200, 201, 202):
                    results[code] = {"status": "submitted", "task_id": r.json().get("task_id", "")}
                else:
                    results[code] = {"status": "error", "detail": r.text[:200]}
            except requests.ConnectionError:
                results[code] = {"status": "error", "detail": "无法连接分析系统"}
                break
            except Exception as e:
                results[code] = {"status": "error", "detail": str(e)[:200]}
        return results


from typing import List, Dict, Any
