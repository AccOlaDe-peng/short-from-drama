# 《纸活》对白轨 · 使用说明

从 `纸活-完整剧本.md` 抽出全部 54 句台词，生成一条**和分镜时间轴对齐**的对白轨。

```
台词表.csv  ──synth──▶  out/EP0X/X-X_ROLE.wav  ──concat──▶  out/EP0X_dialogue.wav
     ▲                        （逐条可重跑）                    （贴着镜头时间）
     └── 唯一数据源，改台词只改这里
```

---

## 三步跑通

```bash
cd 纸活/声音

python3 build_tts.py export            # 1. 从代码里的台词表导出 CSV（已生成，可跳过）
python3 build_tts.py check             # 2. 体检：哪句塞不进镜头
python3 build_tts.py synth --provider edge --ep 1   # 3. 合成第 1 集
python3 build_tts.py concat --ep 1     # 4. 拼成 EP01_dialogue.wav
```

全部跑完：

```bash
python3 build_tts.py synth --provider edge \
  && for e in 1 2 3 4 5 6; do python3 build_tts.py concat --ep $e; done
```

**6 集总长 604 秒**（约 10 分钟），和剧本设定一致。

只看某个角色：

```bash
python3 build_tts.py synth --only NAR,AH,ZR     # 只跑阿蘅/旁白/纸人
```

---

## 当前状态：edge 神经音色样带

`out/` 里现在是 **微软 Edge 朗读（edge-tts）** 生成的样带：真神经音色，免费，不需要 key。

- 用途：听节奏、卡时长、判断哪句台词别扭、给剪辑做参照
- 不用于成片：它没有"表演"，情绪是平的；阿蘅的嗓音也不是为你这个角色选的
- 依赖：`python3 -m pip install --user edge-tts`（已装）、`ffmpeg`

**音色分配是刻意的：阿蘅 / 旁白 / 纸人共用同一个底嗓**（Xiaoxiao），只靠 `semitones` 做后期变调。
这正是正式流程的做法——先验证"一个声音三套参数"成不成立，再去花时间克隆。

| 角色 | 预览音色 | 变调 |
|---|---|---|
| 阿蘅（对白 / 旁白） | Xiaoxiao | 0 |
| 纸人 | Xiaoxiao | −1.5 半音 |
| 黑衣老妇 | Xiaoxiao | −3 半音 |
| 外婆（录音） | Xiaoxiao | −3 半音（再叠磁带滤波） |
| 老板娘 / 年轻女人 | Xiaoyi | 0 / +1 |
| 客人 | Yunxi（男） | 0 |

`semitones` 走的是 `asetrate + atempo` 变调不变速，已用 220Hz 测试音验证过：
输入 220Hz → 输出 201.7Hz（−1.5 半音精确），时长误差 0.14%。

## 换正式音色

`--provider` 支持四种。前三个需要环境变量。

### MiniMax（国内直连，推荐先试）

```bash
export MINIMAX_KEY=xxx MINIMAX_GROUP=xxx
python3 build_tts.py synth --provider minimax
```

- 10 秒素材即可克隆，`voice_id` 全片复用
- `speech-02-hd`，48k 输出，中文最稳的一档
- 420 字的总量，成本几块钱

### ElevenLabs（质量上限最高）

```bash
export ELEVEN_KEY=xxx
python3 build_tts.py synth --provider elevenlabs
```

- 需要把 `VOICES` 里的 `voice_id` 换成真实 ID
- 420 字 ≈ $0.13，成本可忽略
- 批量合成时建议加 `previous_text` / `next_text` 做 request stitching，否则逐句合成会有韵律断裂（当前脚本没做，正式跑之前补上）

### OpenAI 兼容接口

```bash
export TTS_BASE_URL=https://api.xxx.com/v1 TTS_MODEL=xxx TTS_API_KEY=xxx
python3 build_tts.py synth --provider openai
```

国内的硅基流动、各类中转都走这个格式。

### 本地部署（GPT-SoVITS / CosyVoice / IndexTTS）

这几种没有统一的 HTTP 格式，建议起一个本地服务再走 `openai` 分支，或者直接在 `synth_*` 里加一个函数。**本地部署的唯一优势是"音色永不因供应商升级而漂移"**——6 集跨几个月的项目，这一点值钱。

---

## 目录

```
纸活/声音/
├── 声音圣经.md          角色声音的完整规格（改声音看这个）
├── 台词表.csv           54 句台词 + 情绪 + 表演提示 + 时长预算（改台词看这个）
├── build_tts.py         合成/拼接工具
└── out/
    ├── EP01/ 1-3_NAR.wav ...   逐条音频，文件名 = 集-镜-角色
    ├── EP01_dialogue.wav       第 1 集对白轨（贴着分镜时间）
    └── manifest.json           合成清单：估算/实际时长、变调、voice_id
```

---

## 时间轴是怎么算的

`concat` 会**从剧本 md 里直接解析每集所有镜头的时长**（不只是有台词的镜头），按镜号累加出真实起点，再把每条台词放在 `镜头起点 + 0.25s`。

所以对白轨的时间轴 = 分镜表的时间轴。你后面按分镜生成的视频，直接就能对上。

如果剧本改了镜头时长，重跑 `concat` 即可，不用改代码。

---

## 接进视频

```
1. 先出对白轨（现在这步）
2. 再生成视频（哑片为主，不要用视频模型自带的配音）
3. 正脸镜头（全片不到 10 个）用 LatentSync / 即梦对口型
4. 对白轨 + 环境层 + 音效层 → 终混
5. -14 LUFS / -1 dBTP 出母版
```

**顺序不能反。** 先出带口型的视频再配音，等于全部返工。

第 6 集第 23 镜的彩蛋「第捌个」用的是纸人的变体，注意它必须听起来像阿蘅，不能像第三个人。