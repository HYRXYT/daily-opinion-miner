# -*- coding: utf-8 -*-
"""大V舆情分析系统 - 主入口"""
import os
import uvicorn
from dotenv import load_dotenv

load_dotenv()

if __name__ == "__main__":
    port = int(os.getenv("PORT", "8001"))
    uvicorn.run("api.app:app", host="0.0.0.0", port=port, reload=False)
