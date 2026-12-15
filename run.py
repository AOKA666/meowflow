from __future__ import annotations

import uvicorn

if __name__ == "__main__":
    print("=" * 60)
    print("  MewFlows · AI萌宠田园短剧批量自动化工厂")
    print("  Studio 控制台地址: http://127.0.0.1:8000")
    print("=" * 60)
    uvicorn.run("backend.main:app", host="127.0.0.1", port=8000, reload=True)
