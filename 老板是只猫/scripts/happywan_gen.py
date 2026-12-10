#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
HappyWan 单镜生成器（百炼业务空间或北京 Token Plan）

用途：
  把《老板是只猫》的分镜首帧图 + 提示词，提交成异步任务，轮询到完成，
  下载 mp4，并把参数写进同名 .json，保证任何一条都能追溯（仓库规范）。

用法：
  export TOKEN_PLAN_API_KEY="sk-sp-..."          # 套餐专属 Key，不是普通百炼 Key

  # 文生视频，5 秒，9:16，720P
  python3 happywan_gen.py --name S1-01 --prompt "雨夜写字楼大堂..." --duration 5

  # 首帧生视频（推荐：首帧即最终景别）
  python3 happywan_gen.py --name S4-17 --image ../../参考图/关键帧/S4-17.png \
      --prompt "七只猫围坐长桌，只有橘猫缓慢眨眼，其余静止" --duration 5 --resolution 720P

  # 参考生视频（多张定妆图锁角色）
  python3 happywan_gen.py --name S4-24 --task-type reference \
      --ref 猫_正面.png --ref 会议室.png \
      --prompt "图1 坐在长桌主位，图2 是它身后的会议室，它缓慢转头看向镜头"

注意：
  - 模型 ID 只有 happywan（套餐支持列表里没有 happywan-prime）。
  - 普通百炼使用 DASHSCOPE_API_KEY、DASHSCOPE_WORKSPACE_ID 和 DASHSCOPE_REGION。
  - Token Plan 使用套餐专属 TOKEN_PLAN_API_KEY。
  - 最长 45 秒，默认 24fps，video_url 24 小时过期，必须当次下载。
"""

import argparse
import base64
import json
import mimetypes
import os
import re
import sys
import time
import urllib.error
import urllib.request
from pathlib import Path

DEFAULT_BASE = "https://token-plan.cn-beijing.maas.aliyuncs.com"
SUBMIT_PATH = "/api/v1/services/aigc/video-generation/video-synthesis"
TASK_PATH = "/api/v1/tasks/{task_id}"


def data_url(path: Path) -> str:
    mime = mimetypes.guess_type(path.name)[0] or "image/png"
    raw = path.read_bytes()
    if len(raw) > 30 * 1024 * 1024:
        raise SystemExit(f"图片超过 30MB，请先压缩：{path}")
    return f"data:{mime};base64,{base64.b64encode(raw).decode()}"


def media_url(value: str) -> str:
    if value.startswith(("http://", "https://", "oss://", "data:")):
        return value
    p = Path(value).expanduser()
    if not p.is_file():
        raise SystemExit(f"找不到媒体文件：{value}")
    return data_url(p)


def request(url: str, key: str, payload=None) -> dict:
    headers = {"Authorization": f"Bearer {key}"}
    data = None
    if payload is not None:
        headers["Content-Type"] = "application/json"
        headers["X-DashScope-Async"] = "enable"
        data = json.dumps(payload, ensure_ascii=False).encode()
    req = urllib.request.Request(url, data=data, headers=headers)
    try:
        with urllib.request.urlopen(req, timeout=60) as r:
            return json.loads(r.read().decode())
    except urllib.error.HTTPError as e:
        body = e.read().decode(errors="replace")
        raise SystemExit(f"HTTP {e.code}\n{body}")


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--name", required=True, help="镜号，用作文件名，如 S4-17")
    ap.add_argument("--prompt", default="", help="提示词，≤25000 字符")
    ap.add_argument("--image", help="首帧图（本地路径或 URL）")
    ap.add_argument("--ref", action="append", default=[], help="参考图，可重复，顺序即 图1/图2")
    ap.add_argument("--model", default="happywan")
    ap.add_argument("--resolution", default="720P", choices=["480P", "720P", "1080P"])
    ap.add_argument("--ratio", default="adaptive",
                    help="adaptive/9:16/16:9/1:1/3:4/4:3/21:9；编辑与延长必须 adaptive")
    ap.add_argument("--duration", type=int, default=5, help="-1 智能时长，或 2-45")
    ap.add_argument("--task-type", default="auto",
                    choices=["auto", "reference", "edit", "extend"])
    ap.add_argument("--silent", action="store_true", help="不生成音频轨")
    ap.add_argument("--out", default="out", help="输出目录")
    ap.add_argument("--poll", type=int, default=10, help="轮询间隔秒")
    ap.add_argument("--timeout", type=int, default=1800)
    ap.add_argument("--base", help="覆盖对应账户的服务地址")
    ap.add_argument("--dry-run", action="store_true", help="验证媒体和参数，不发送请求")
    args = ap.parse_args()

    key = os.environ.get("DASHSCOPE_API_KEY")
    if key:
        workspace = os.environ.get("DASHSCOPE_WORKSPACE_ID", "")
        region = os.environ.get("DASHSCOPE_REGION", "cn-beijing")
        if not args.base and not all(re.fullmatch(r"[a-zA-Z0-9-]+", value)
                                     for value in (workspace, region)):
            ap.error("请配置 DASHSCOPE_WORKSPACE_ID 和正确的 DASHSCOPE_REGION")
        base = args.base or f"https://{workspace}.{region}.maas.aliyuncs.com"
    else:
        key = os.environ.get("TOKEN_PLAN_API_KEY") or os.environ.get("ANTHROPIC_AUTH_TOKEN")
        base = args.base or os.environ.get("TOKEN_PLAN_BASE", DEFAULT_BASE)
    if not key and not args.dry_run:
        ap.error("请配置百炼 DASHSCOPE_API_KEY 或套餐 TOKEN_PLAN_API_KEY")
    if not args.prompt and not (args.image or args.ref):
        raise SystemExit("prompt 与媒体素材至少要有一个")

    media = []
    if args.image:
        media.append({"type": "first_frame", "url": media_url(args.image)})
    for r in args.ref:
        media.append({"type": "reference_image", "url": media_url(r)})

    payload = {
        "model": args.model,
        "input": {"prompt": args.prompt},
        "parameters": {
            "reference_task_type": args.task_type,
            "resolution": args.resolution,
            "ratio": args.ratio,
            "duration": args.duration,
            "audio": not args.silent,
            "watermark": False,
        },
    }
    if media:
        payload["input"]["media"] = media

    print(f"[submit] {args.name}  model={args.model} {args.resolution} "
          f"{args.ratio} {args.duration}s media={len(media)}")
    if args.dry_run:
        return 0
    resp = request(base.rstrip("/") + SUBMIT_PATH, key, payload)
    task_id = resp["output"]["task_id"]
    print(f"[task]   {task_id}  status={resp['output'].get('task_status')}")

    deadline = time.time() + args.timeout
    result = None
    while time.time() < deadline:
        time.sleep(args.poll)
        data = request(base.rstrip("/") + TASK_PATH.format(task_id=task_id), key)
        status = data["output"]["task_status"]
        print(f"[poll]   {status}")
        if status == "SUCCEEDED":
            result = data
            break
        if status in {"FAILED", "CANCELED", "UNKNOWN"}:
            print(json.dumps(data, ensure_ascii=False, indent=2))
            return 1
    if result is None:
        raise SystemExit("轮询超时；task_id 24 小时内仍可查询")

    out_dir = Path(args.out)
    out_dir.mkdir(parents=True, exist_ok=True)
    mp4 = out_dir / f"{args.name}.mp4"
    with urllib.request.urlopen(result["output"]["video_url"], timeout=300) as r:
        mp4.write_bytes(r.read())

    record = {
        "shot": args.name,
        "model": args.model,
        "task_id": task_id,
        "request": payload,
        "usage": result.get("usage", {}),
        "video": str(mp4),
        "created_at": time.strftime("%Y-%m-%dT%H:%M:%S%z"),
    }
    if result["output"].get("last_frame_url"):
        record["last_frame_url"] = result["output"]["last_frame_url"]
    (out_dir / f"{args.name}.json").write_text(
        json.dumps(record, ensure_ascii=False, indent=2), encoding="utf-8")

    print(f"[done]   {mp4}  {result.get('usage', {})}")
    return 0


if __name__ == "__main__":
    sys.exit(main())