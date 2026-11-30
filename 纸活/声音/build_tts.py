#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
《纸活》对白轨生成器 —— 台词表 → 逐条音频 → 按分镜时间轴合成的对白轨

用法:
    python3 build_tts.py export                 # 导出 台词表.csv（唯一数据源，可直接手改）
    python3 build_tts.py check                  # 时长预算体检：哪句塞不进镜头
    python3 build_tts.py synth --provider say   # 合成（逐条）
    python3 build_tts.py concat --ep 1          # 按分镜时间轴拼成 EP01_dialogue.wav

设计原则:
  1. 台词表是唯一数据源，改台词只改 CSV，不改代码。
  2. 每个角色绑定一个 profile（音色/语速/气质），profile 不写在台词里，写在 VOICES 里。
  3. 音频文件名自带 集-镜-说话人，天然可追溯、可单条重跑。
  4. 合成完就测时长，超镜头就直接报警，不要等剪辑时才发现。
"""

import argparse
import csv
import json
import os
import re
import subprocess
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
CSV_PATH = os.path.join(HERE, "台词表.csv")
OUT = os.path.join(HERE, "out")

# ─────────────────────────────────────────────────────────────
# 角色声音档案（唯一需要你调的地方）
#   rate: 目标语速 字/秒；用于时长预算
# ─────────────────────────────────────────────────────────────
VOICES = {
    # 阿蘅 / 旁白：同一个 voice_id，两套表演参数 —— 这是全剧的支点
    "NAR": dict(name="阿蘅(旁白)", voice_id="AHENG", rate=3.6, gain=-20.0, semitones=0.0,
                note="回头看自己。气声45%，句尾一律下沉，零表演感。"),
    "AH":  dict(name="阿蘅(对白)", voice_id="AHENG", rate=4.3, gain=-18.0, semitones=0.0,
                note="贴麦，气声30%，语速偏慢，恐惧是渗出来的不是喊出来的。"),
    # 纸人：阿蘅 voice_id 的变体，绝不能用另一个音色
    "ZR":  dict(name="纸人妹妹",   voice_id="AHENG_VAR", rate=3.2, gain=-18.0, semitones=-1.5,
                note="同 voice_id，后期降调1.5半音+F0曲线压平+删气口+短混响。"),
    "LW":  dict(name="黑衣老妇",   voice_id="LW01", rate=3.0, gain=-18.0, semitones=-3.0,
                note="干涩像纸，带咳，全片仅2句。用预置/廉价克隆即可。"),
    "WP":  dict(name="外婆(录音)", voice_id="WP01", rate=3.4, gain=-19.0, semitones=-1.5,
                note="老年女声，后期做成磁带质感（带通300-3.4k+失真+底噪）。"),
    "BOSS": dict(name="老板娘",    voice_id="PRESET_F1", rate=4.6, gain=-19.0, semitones=1.0,
                 note="市井热情，一次性配角，用预置音色。"),
    "GUEST": dict(name="客人",     voice_id="PRESET_M1", rate=4.6, gain=-19.0, semitones=-3.5,
                  note="随意，一次性配角，用预置音色。"),
    "WOMAN": dict(name="年轻女人", voice_id="PRESET_F2", rate=4.4, gain=-18.0, semitones=0.5,
                  note="怯，哭腔。第六集，一次性。"),
    "EGG":  dict(name="彩蛋画外音", voice_id="AHENG_VAR", rate=3.0, gain=-22.0, semitones=-1.5,
                 note="纸人的声音压到几乎气声，贴耳，无混响。"),
}

# ─────────────────────────────────────────────────────────────
# 台词表  (集, 镜, 镜头时长s, 角色, 台词, 情绪, 表演提示, 是否出镜, 口型需求)
# ─────────────────────────────────────────────────────────────
DATA = [
    # ===== 第一集《回来》=====
    (1, "3",  8, "NAR", "外婆死的那天，柳溪下了七天雨。", "平静·回忆", "气声，句尾下沉", "N", "none"),
    (1, "4",  8, "NAR", "我是她唯一的外孙女，八年没回来过。", "平静·疏离", "像在念别人的事", "N", "none"),
    (1, "5",  8, "NAR", "她走得很安静。", "克制", "句尾几乎不落", "N", "none"),
    (1, "6",  8, "NAR", "安静到，没人知道她是什么时候走的。", "克制·寒意", "逗号后停0.4s", "N", "none"),
    (1, "9",  6, "NAR", "她给我留了三条规矩。", "陈述", "规矩二字加重", "N", "none"),
    (1, "10", 4, "NAR", "我以为是老人家的迷信。", "轻微自嘲", "", "N", "none"),
    (1, "14", 8, "LW",  "扎个新娘。全尺寸。要能站，能走，能笑。", "干涩·像纸", "三个短句，句间停0.3s", "Y", "partial"),
    (1, "15a", 6, "NAR", "我问她，给谁扎的。", "疑问·压着", "", "N", "none"),
    (1, "15b", 6, "LW",  "给铺子。", "干涩·极轻", "画外，几乎气声", "N", "none"),

    # ===== 第二集《点睛》=====
    (2, "1", 5, "NAR", "我做了三天。", "疲惫", "", "N", "none"),
    (2, "2", 6, "NAR", "做的时候才发现，我的手很熟。", "恍惚", "", "N", "none"),
    (2, "5", 5, "NAR", "像做过很多次。", "恍惚·轻", "音量再降一档", "N", "none"),
    (2, "8", 5, "NAR", "规矩说，不给自己扎的东西画眼睛。", "复述·犹豫", "", "N", "none"),
    (2, "9", 4, "NAR", "可这是给别人的。", "自我说服", "", "N", "none"),

    # ===== 第三集《妹妹》=====
    (3, "1", 5, "BOSS", "阿蘅啊，你妹妹真乖。", "热情·市井", "", "Y", "full"),
    (3, "2", 4, "AH",   "我没有妹妹。", "错愕·克制", "不要喊，压着说", "Y", "full"),
    (3, "3", 4, "BOSS", "哟，还害羞。", "打趣", "", "Y", "full"),
    (3, "4", 5, "NAR",  "我没有妹妹。", "重复·发冷", "比上一句更低更慢", "N", "none"),
    (3, "5", 6, "NAR",  "它回来了。而且它在干活。", "冷静·恐怖", "", "N", "none"),
    (3, "6", 4, "AH",   "你停下。", "命令·压着", "", "Y", "full"),
    (3, "8", 6, "GUEST", "谢谢妹妹。", "随意", "", "Y", "partial"),
    (3, "9", 4, "NAR",  "他们看得见它。", "意识到", "", "N", "none"),
    (3, "10", 4, "NAR", "看不见我。", "空白", "极轻", "N", "none"),
    (3, "12", 5, "NAR", "它的声音，和我一模一样。", "恐惧·确认", "最后四字放慢", "N", "none"),
    (3, "13", 4, "AH",  "你怎么出来的。", "质问·怕", "", "Y", "full"),
    (3, "18", 6, "ZR",  "姐姐，你不记得我了。", "平·亲昵", "无起伏，等长停顿", "Y", "partial"),
    (3, "19", 4, "AH",  "我不是你姐姐。", "否认·慌", "", "Y", "full"),
    (3, "20", 5, "ZR",  "你是。你只是忘了。", "平·笃定", "", "Y", "partial"),

    # ===== 第四集《第柒》=====
    (4, "1", 5, "NAR", "我以为那是蚊子咬的。", "迟钝", "", "N", "none"),
    (4, "13", 6, "NAR", "我八岁那年掉进柳溪。", "回忆", "", "N", "none"),
    (4, "14", 4, "NAR", "河神把我送回来的。", "反讽·空", "贴死4s，超了就砍「外婆说」", "N", "none"),

    # ===== 第五集《纸》=====
    (5, "1", 5, "NAR", "我剪开它。", "决绝·低", "", "N", "none"),
    (5, "2", 4, "AH", "你到底是什么。", "逼问", "", "Y", "full"),
    (5, "4", 6, "NAR", "里面是竹篾、浆糊，和一缕我的头发。", "崩塌", "两段之间停0.5s", "N", "none"),
    (5, "6", 5, "ZR", "你烧我，你自己也会烧起来。", "平·威胁", "不要演，越平越可怕", "Y", "partial"),
    (5, "8", 6, "NAR", "没有血。", "空白", "极轻，留白", "N", "none"),
    (5, "10", 6, "WP", "阿蘅，别怪外婆。", "苍老·歉意", "", "N", "none"),
    (5, "11", 6, "WP", "那年你掉进河里，捞上来就硬了。", "苍老·平静", "", "N", "none"),
    (5, "12", 5, "WP", "铺子不能没人。", "苍老·陈述", "这句是全集题眼，放慢", "N", "none"),
    (5, "13", 5, "WP", "外婆给你点了睛。", "苍老·轻", "", "N", "none"),
    (5, "14", 5, "AH", "那我是什么。", "崩溃前的静", "", "Y", "full"),
    (5, "15", 4, "WP", "你是阿蘅。你一直都是。", "苍老·温柔", "温柔到可怕", "N", "none"),

    # ===== 第六集《接单》=====
    (6, "1", 5, "NAR", "第七天，雨停了。", "松一口气", "", "N", "none"),
    (6, "2", 5, "NAR", "我坐在外婆坐过的位置上。", "认命", "", "N", "none"),
    (6, "4", 5, "WOMAN", "师傅，我想扎一个女儿。", "怯·请求", "", "Y", "full"),
    (6, "5", 4, "AH", "多大了。", "平", "已经不是在跟活人说话的语气", "Y", "full"),
    (6, "6", 3, "WOMAN", "八岁。", "", "", "Y", "full"),
    (6, "8", 5, "AH", "要能站，能走，能笑吗。", "平·复述", "与第1集老妇同一句，语气要呼应", "Y", "full"),
    (6, "9", 4, "WOMAN", "要。", "哽咽", "", "Y", "full"),
    (6, "11", 6, "NAR", "我蘸了红。", "平静", "", "N", "none"),
    (6, "15", 5, "NAR", "外婆说，不给自己扎的东西画眼睛。", "复述", "和第2集同句，这次更慢", "N", "none"),
    (6, "16", 4, "NAR", "可这是给别人的。", "陈述·恐怖", "和第2集同句，这次没有犹豫", "N", "none"),
    (6, "20", 6, "NAR", "以后，你就是姐姐了。", "温柔·恐怖", "和第3集纸人台词同源", "N", "none"),
    (6, "23", 3, "EGG", "第捌个。", "极轻·贴耳", "几乎气声，无混响", "N", "none"),
]

FIELDS = ["ep", "shot", "shot_dur", "role", "speaker", "text",
          "emotion", "delivery", "on_screen", "lip", "est_sec", "status", "audio"]

PUNCT = re.compile(r"[，。、：；！？—…「」『』（）,.!?:;\-\s]")


def nchars(s):
    return len(PUNCT.sub("", s))


def estimate(text, rate):
    """粗估时长：字数/语速 + 每个句读 0.25s 的气口"""
    segs = len([x for x in re.split(r"[，。！？；：]", text) if x.strip()])
    return round(nchars(text) / rate + 0.25 * max(segs - 1, 0), 2)


def rows():
    out = []
    for ep, shot, dur, role, text, emo, deliv, on, lip in DATA:
        v = VOICES[role]
        est = estimate(text, v["rate"])
        ratio = est / dur
        status = "OVER" if ratio > 1.0 else ("TIGHT" if ratio > 0.88 else "ok")
        out.append(dict(ep=ep, shot=shot, shot_dur=dur, role=role,
                        speaker=v["name"], text=text, emotion=emo,
                        delivery=deliv, on_screen=on, lip=lip,
                        est_sec=est, status=status,
                        audio=f"EP{ep:02d}/{ep}-{shot}_{role}.wav"))
    return out


# ───────────────────────── export ─────────────────────────
def cmd_export(a):
    rs = rows()
    with open(CSV_PATH, "w", newline="", encoding="utf-8-sig") as f:
        w = csv.DictWriter(f, fieldnames=FIELDS)
        w.writeheader()
        w.writerows(rs)
    print(f"写出 {CSV_PATH}  共 {len(rs)} 条")


def load():
    if not os.path.exists(CSV_PATH):
        return rows()
    with open(CSV_PATH, encoding="utf-8-sig") as f:
        return list(csv.DictReader(f))


# ───────────────────────── check ─────────────────────────
def cmd_check(a):
    rs = rows()
    total = sum(float(r["shot_dur"]) for r in rs)
    bad = [r for r in rs if r["status"] != "ok"]
    print(f"台词 {len(rs)} 条 | 有台词镜头总时长 {total:.0f}s\n")
    if not bad:
        print("全部在镜头时长内 ✓")
    else:
        print(f"{'集-镜':<10}{'角色':<12}{'镜头':>5}{'估算':>7}{'占比':>7}  {'台词'}")
        print("-" * 78)
        for r in bad:
            print(f"{r['ep']}-{r['shot']:<8}{r['role']:<12}{r['shot_dur']:>5}"
                  f"{r['est_sec']:>7}{r['est_sec']/float(r['shot_dur']):>7.0%}  "
                  f"{r['text']}")
        print("\nOVER = 一定超；TIGHT = 只能靠压语速硬塞，建议改台词或加时长。")


# ───────────────────────── synth ─────────────────────────
def run(cmd, **kw):
    p = subprocess.run(cmd, capture_output=True, **kw)
    if p.returncode != 0:
        raise RuntimeError(p.stderr.decode("utf-8", "ignore")[-500:])
    return p


def post(raw, dst, gain, atempo=1.0, semitones=0.0):
    """统一成 48k / 单声道 / 24bit；变调不变速 + 响度归一"""
    f = 2 ** (semitones / 12.0)
    chain = []
    if abs(semitones) > 0.01:
        chain += ["aresample=48000",
                  f"asetrate=48000*{f:.6f}",
                  "aresample=48000"]
        atempo = atempo / f
    if abs(atempo - 1) > 0.001:
        chain.append(f"atempo={max(0.5, min(atempo, 2.0)):.6f}")
    chain.append(f"loudnorm=I={gain}:TP=-2:LRA=7")
    af = ",".join(chain)
    run(["ffmpeg", "-y", "-v", "error", "-i", raw, "-af", af,
         "-ar", "48000", "-ac", "1", "-c:a", "pcm_s16le", dst])
    return float(run(["ffprobe", "-v", "error", "-show_entries",
                      "format=duration", "-of", "csv=p=0", dst]
                     ).stdout.strip())


def synth_say(text, dst, voice, rate):
    """仅用于节奏样带。macOS 实测只有 Tingting 支持中文，其它 zh_CN 名字会出空音频。
    语速按 字/秒 × 36 折算（实测 -r120≈3.8字/s、-r160≈4.1字/s、-r200≈4.7字/s）。"""
    tmp = dst + ".aiff"
    run(["say", "-v", "Tingting", "-r", str(int(rate * 36)), "-o", tmp, text])
    return tmp


def synth_openai(text, dst, voice, rate):
    """OpenAI 兼容 /v1/audio/speech：OpenAI、硅基流动、各类中转都走这个"""
    import urllib.request
    base = os.environ.get("TTS_BASE_URL", "https://api.openai.com/v1")
    r = urllib.request.Request(
        base.rstrip("/") + "/audio/speech",
        data=json.dumps({"model": os.environ.get("TTS_MODEL", "tts-1-hd"),
                         "input": text, "voice": voice,
                         "response_format": "wav", "speed": max(0.25, min(rate / 4.0, 4.0))}).encode(),
        headers={"Authorization": "Bearer " + os.environ["TTS_API_KEY"],
                 "Content-Type": "application/json"})
    with urllib.request.urlopen(r, timeout=120) as resp:
        open(dst + ".raw", "wb").write(resp.read())
    return dst + ".raw"


def synth_elevenlabs(text, dst, voice, rate):
    import urllib.request
    url = (f"https://api.elevenlabs.io/v1/text-to-speech/{voice}"
           "?output_format=wav_44100")
    body = {"text": text, "model_id": "eleven_multilingual_v2",
            "voice_settings": {"stability": 0.75, "similarity_boost": 0.9,
                               "style": 0.0, "use_speaker_boost": True}}
    r = urllib.request.Request(url, data=json.dumps(body).encode(),
                               headers={"xi-api-key": os.environ["ELEVEN_KEY"],
                                        "Content-Type": "application/json"})
    with urllib.request.urlopen(r, timeout=180) as resp:
        open(dst + ".raw", "wb").write(resp.read())
    return dst + ".raw"


def synth_edge(text, dst, voice, rate):
    """微软 Edge 朗读（免费、免 key、真神经音色）。仅用于样带/预览。
    实测 zh-CN-XiaoxiaoNeural：+0%→4.0字/s，-10%→3.6，-20%→3.2，线性良好。"""
    import asyncio
    try:
        import edge_tts
    except ImportError:
        sys.exit("缺 edge-tts：python3 -m pip install --user edge-tts")
    pct = max(-40, min(30, round((rate / 4.0 - 1) * 100)))
    mp3 = dst + ".mp3"

    async def go():
        await edge_tts.Communicate(text, voice, rate=f"{pct:+d}%").save(mp3)

    asyncio.run(go())
    return mp3


def synth_minimax(text, dst, voice, rate):
    """MiniMax T2A v2：voice_id 一次克隆全片复用，国内直连"""
    import urllib.request
    body = {"model": "speech-02-hd", "text": text, "stream": False,
            "voice_setting": {"voice_id": voice, "speed": max(0.5, min(rate / 4.0, 2.0)),
                              "vol": 1.0, "pitch": 0},
            "audio_setting": {"sample_rate": 48000, "format": "wav", "channel": 1}}
    r = urllib.request.Request(
        "https://api.minimax.chat/v1/t2a_v2?GroupId=" + os.environ["MINIMAX_GROUP"],
        data=json.dumps(body).encode(),
        headers={"Authorization": "Bearer " + os.environ["MINIMAX_KEY"],
                 "Content-Type": "application/json"})
    with urllib.request.urlopen(r, timeout=180) as resp:
        j = json.loads(resp.read())
    if j.get("base_resp", {}).get("status_code"):
        raise RuntimeError(j["base_resp"])
    open(dst + ".raw", "wb").write(bytes.fromhex(j["data"]["audio"]))
    return dst + ".raw"


def cmd_synth(a):
    rs = load()
    if a.ep:
        rs = [r for r in rs if str(r["ep"]) == str(a.ep)]
    if a.only:
        keep = set(a.only.upper().split(","))
        rs = [r for r in rs if r["role"].upper() in keep]

    if a.provider == "say":
        vmap = {k: "Tingting" for k in VOICES}
        fn = synth_say
    elif a.provider == "edge":
        # 预览用映射：音色差异靠 VOICES 的 semitones 在后期做，与正式流程一致
        vmap = {"AH": "zh-CN-XiaoxiaoNeural", "NAR": "zh-CN-XiaoxiaoNeural",
                "ZR": "zh-CN-XiaoxiaoNeural", "LW": "zh-CN-XiaoxiaoNeural",
                "WP": "zh-CN-XiaoxiaoNeural", "EGG": "zh-CN-XiaoxiaoNeural",
                "BOSS": "zh-CN-XiaoyiNeural", "WOMAN": "zh-CN-XiaoyiNeural",
                "GUEST": "zh-CN-YunxiNeural"}
        fn = synth_edge
    else:
        vmap = {k: v["voice_id"] for k, v in VOICES.items()}
        fn = {"openai": synth_openai, "elevenlabs": synth_elevenlabs,
              "minimax": synth_minimax}[a.provider]

    man = []
    for r in rs:
        dst = os.path.join(OUT, r["audio"])
        os.makedirs(os.path.dirname(dst), exist_ok=True)
        v = VOICES[r["role"]]
        speech_rate = v["rate"]
        raw = fn(r["text"], dst, vmap[r["role"]], speech_rate)

        shot = float(r["shot_dur"])
        # 超镜头就轻微加速，最多 +12%，再多就说明该改台词了
        atempo = 1.0
        probe = float(run(["ffprobe", "-v", "error", "-show_entries",
                           "format=duration", "-of", "csv=p=0", raw]
                          ).stdout.strip())
        if probe > shot * 0.98:
            atempo = min(probe / (shot * 0.95), 1.12)
        real = post(raw, dst, v["gain"], atempo, v["semitones"])
        if os.path.exists(raw):
            os.remove(raw)

        man.append({**r, "real_sec": round(real, 2),
                    "atempo": round(atempo, 3), "voice_id": vmap[r["role"]]})
        flag = "" if real <= shot else "  ⚠ 超镜头"
        print(f"{r['audio']:<28} {real:5.2f}s / {shot:.0f}s{flag}")

    with open(os.path.join(OUT, "manifest.json"), "w", encoding="utf-8") as f:
        json.dump(man, f, ensure_ascii=False, indent=2)
    print(f"\n{len(man)} 条 → {OUT}")


# ───────────────────────── concat ─────────────────────────
CN_NUM = "一二三四五六七八九十"


def episode_shots(ep):
    """从剧本 md 解析该集所有镜头的时长 {镜号: 秒}，用于真实时间轴"""
    path = ""
    for c in (os.path.join(HERE, "..", "..", "纸活-完整剧本.md"),
              os.path.join(HERE, "..", "纸活-完整剧本.md")):
        if os.path.exists(c):
            path = c
            break
    if not path:
        return {}
    txt = open(path, encoding="utf-8").read()
    for b in re.split(r"^## ", txt, flags=re.M):
        m = re.match(r".*?第([一二三四五六七八九十]+)集", b)
        if not m or CN_NUM.index(m.group(1)) + 1 != ep:
            continue
        shots = {}
        for line in b.splitlines():
            mr = re.match(r"^\|\s*(\d+)\s*\|\s*(\d+)s\s*\|", line)
            if mr:
                shots[mr.group(1)] = int(mr.group(2))
        if shots:
            return shots
    return {}


def cmd_concat(a):
    man = json.load(open(os.path.join(OUT, "manifest.json"), encoding="utf-8"))
    rows_ = [m for m in man if str(m["ep"]) == str(a.ep)]
    if not rows_:
        sys.exit(f"没有第 {a.ep} 集的音频，先 synth")

    shots = episode_shots(a.ep)
    if not shots:                              # 解析失败就退回"只有台词的镜头"
        shots = {}
        for m in rows_:
            shots[re.sub(r"[a-z]$", "", m["shot"])] = float(m["shot_dur"])

    # 按镜号把台词分组
    by_shot = {}
    for m in rows_:
        by_shot.setdefault(re.sub(r"[a-z]$", "", m["shot"]), []).append(m)

    starts, t = {}, 0.0
    for k in sorted(shots, key=int):
        starts[k] = t
        t += float(shots[k])
    total = t

    inputs, filters, labels = [], [], []
    for i, m in enumerate(rows_):
        base = re.sub(r"[a-z]$", "", m["shot"])
        # 同一镜头内多条台词，按出现顺序往后排
        idx = by_shot[base].index(m)
        offset = 0.25 + sum(x["real_sec"] + 0.15 for x in by_shot[base][:idx])
        d = int((starts.get(base, 0.0) + offset) * 1000)
        inputs += ["-i", os.path.join(OUT, m["audio"])]
        filters.append(f"[{i}:a]adelay={d}|{d},apad[a{i}]")
        labels.append(f"[a{i}]")

    filt = (";".join(filters) + ";" + "".join(labels) +
            f"amix=inputs={len(rows_)}:normalize=0,"
            f"atrim=0:{total:.3f},apad=pad_dur=1[out]")
    dst = os.path.join(OUT, f"EP{a.ep:02d}_dialogue.wav")
    run(["ffmpeg", "-y", "-v", "error", *inputs, "-filter_complex", filt,
         "-map", "[out]", "-ar", "48000", "-ac", "1", "-c:a", "pcm_s16le", dst])
    print(f"{dst}  片长 {total:.1f}s | {len(shots)} 个镜头 | {len(rows_)} 句台词")


# ───────────────────────── main ─────────────────────────
if __name__ == "__main__":
    p = argparse.ArgumentParser()
    sub = p.add_subparsers(dest="cmd", required=True)

    s = sub.add_parser("export"); s.set_defaults(fn=cmd_export)
    s = sub.add_parser("check"); s.set_defaults(fn=cmd_check)
    s = sub.add_parser("synth")
    s.add_argument("--provider", default="say",
                   choices=["say", "edge", "openai", "elevenlabs", "minimax"])
    s.add_argument("--ep", type=int)
    s.add_argument("--only", help="只跑某些角色，如 NAR,AH,ZR")
    s.set_defaults(fn=cmd_synth)
    s = sub.add_parser("concat"); s.add_argument("--ep", type=int, required=True)
    s.set_defaults(fn=cmd_concat)

    a = p.parse_args()
    a.fn(a)