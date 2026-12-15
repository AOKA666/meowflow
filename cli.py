from __future__ import annotations

import argparse
import asyncio
import sys
from pathlib import Path

from backend.engine.pipeline import create_batch_projects, run_project_pipeline
from backend.engine.sfx_library import ensure_builtin_audio_assets
from backend.models import BatchCreateRequest


async def _run_cli(dishes: list[str], shots: int, use_llm: bool) -> None:
    ensure_builtin_audio_assets()
    print(f"[MewFlows CLI] 准备批量生成 {len(dishes)} 条视频，每条 {shots} 镜...")
    req = BatchCreateRequest(
        dishes=dishes,
        auto_run=False,
        shot_count=shots,
        use_llm=use_llm,
    )
    projects = await create_batch_projects(req)
    for idx, proj in enumerate(projects, start=1):
        print(f"\n[{idx}/{len(projects)}] 开始流水线：{proj.title} ({proj.project_id})")
        res = await run_project_pipeline(proj.project_id)
        if res.status == "completed":
            print(f"  ✅ 完成！成片：{res.final_video_path}")
            print(f"  🎬 剪映草稿：{res.jianying_draft_path}")
        else:
            print(f"  ❌ 失败：{res.error_message}")


def main() -> None:
    parser = argparse.ArgumentParser(description="MewFlows 批量萌宠短剧自动化命令行工具")
    sub = parser.add_subparsers(dest="cmd")

    p_batch = sub.add_parser("batch", help="批量产出多道菜的 9:16 竖屏成片与剪映草稿")
    p_batch.add_argument("dishes", nargs="+", help="菜品主题列表，例如：古法叫花鸡 辣椒炒鸡 铁锅炖胖头鱼")
    p_batch.add_argument("--shots", type=int, default=12, help="每条视频分镜数量 (6-20)")
    p_batch.add_argument("--no-llm", action="store_true", help="强制使用内置免费爆点模板引擎")

    args = parser.parse_args()
    if args.cmd == "batch":
        asyncio.run(_run_cli(args.dishes, args.shots, use_llm=not args.no_llm))
    else:
        parser.print_help()
        sys.exit(0)


if __name__ == "__main__":
    main()
