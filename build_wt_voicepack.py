#!/usr/bin/env python
# index-tts-20/build_wt_voicepack.py
import os, sys, argparse, json

_THIS_DIR = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, _THIS_DIR)

# 可迁移引导（必须在 huggingface_hub / indextts 首次 import 之前执行）：
#   1) 把 HF 缓存固定到项目内 hf_download/hub（绝对路径，不再依赖当前目录）；
#   2) 清除 site-packages 里指向他机的 indextts editable 安装（防 import 错代码）；
#   3) 删除损坏的 FST 规则缓存（tagger_cache），让 wetext 下次自动重建（修复 "Read failed"）。
from wtvoice import portable
portable.setup_hf_env()
portable.ensure_selfhealed()

from wtvoice import task_table, builder
from wtvoice.tts_engine import TTSEngine, DEFAULT_PARAMS

OVERRIDES_PATH = os.path.join(os.path.dirname(os.path.abspath(__file__)), 'wtvoice', 'overrides.json')


def load_overrides():
    if os.path.exists(OVERRIDES_PATH):
        with open(OVERRIDES_PATH, encoding='utf-8') as f:
            return json.load(f)
    return {}


def parse_args():
    ap = argparse.ArgumentParser(description='战争雷霆语音包自动化工具')
    ap.add_argument('--voice', default='', help='参考音色 wav 路径')
    ap.add_argument('--xlsx', default='', help='台词对照 xlsx 路径')
    ap.add_argument('--fmod', default='', help='FMOD 工程根目录（只读对文件名）')
    ap.add_argument('--out-table', default='voice_table.csv', help='对照表 CSV 路径')
    ap.add_argument('--out-dir', default='voicepack_build', help='构建目录')
    ap.add_argument('--lang', default='english_us')
    ap.add_argument('--tier', default='both', choices=['high', 'med', 'both'])
    ap.add_argument('--vws-chars', default='betty,rita,xiao906')
    ap.add_argument('--max-retries', type=int, default=3)
    ap.add_argument('--max-auto-retries', type=int, default=3,
                    help='自动修复异常音频的最大重试次数（0=关闭自动修复）')
    ap.add_argument('--no-auto-fix', action='store_true', help='关闭自动修复重试（推荐提示仍会出现）')
    ap.add_argument('--candidates', type=int, default=3, help='候选对比组数（2-3）')
    ap.add_argument('--silence-trim', type=int, default=0, metavar='0-100',
                    help='去静音强度（0=关闭；剪首尾空白并把过长停顿压短）')
    ap.add_argument('--volume', type=float, default=1.0, metavar='0.5-3.0',
                    help='音量增益倍数（1.0=不变，如 1.1 提升 10%、0.9 降低 10%）')
    ap.add_argument('--dry-run', action='store_true', help='只出计划不跑 TTS')
    ap.add_argument('--build-bank', action='store_true',
                    help='用 FMOD Studio 命令行编译工程生成 .bank（然后退出）')
    ap.add_argument('--banks', default='', metavar='bank1,bank2',
                    help='配合 --build-bank：只编译指定 bank（逗号分隔，默认 en_us 3 个）')
    ap.add_argument('--wt-sound', default='', metavar='PATH',
                    help='配合 --build-bank：把生成的 bank（含多国籍版本）复制到战雷 sound 文件夹（指定路径）')
    ap.add_argument('--wt-auto', action='store_true',
                    help='配合 --build-bank：自动查找战雷 sound 文件夹并复制')
    ap.add_argument('--regen-table', action='store_true', help='强制重新生成对照表')
    ap.add_argument('--ffmpeg', default='')
    ap.add_argument('--model-dir', default='checkpoints')
    ap.add_argument('--cfg-path', default='checkpoints/config.yaml')
    ap.add_argument('--device', default=None)
    ap.add_argument('--no-fp16', action='store_true', help='禁用 FP16')
    ap.add_argument('--emo-text', action='store_true',
                    help='根据文本自动推断情感（IndexTTS 原生 use_emo_text）')
    ap.add_argument('--no-vram-opt', action='store_true',
                    help='关闭显存优化（默认把 FP32 子模型转 FP16 减显存；如遇精度问题可关）')
    for k, v in DEFAULT_PARAMS.items():
        ap.add_argument('--' + k.replace('_', '-'), type=float if isinstance(v, float) else int,
                        default=v)
    return ap.parse_args()


# 涉及文件路径的参数：解析后按项目根绝对化（相对路径不再依赖「当前工作目录」）
_PATH_ARGS = ('voice', 'xlsx', 'fmod', 'out_table', 'out_dir', 'wt_sound',
              'ffmpeg', 'model_dir', 'cfg_path')


def absolutize_args(args):
    """把命令行相对路径参数按项目根绝对化；绝对路径/空值原样保留。"""
    for n in _PATH_ARGS:
        v = getattr(args, n, None)
        if v:
            setattr(args, n, portable.absolutize(v))
    return args


def generate_table(args, overrides, vws_chars):
    """步骤 1：生成对照表（首次或 --regen-table），生成后退出。"""
    if not args.xlsx or not args.fmod:
        print('首次运行需要 --xlsx 与 --fmod 以生成对照表')
        sys.exit(1)
    entries = task_table.generate(args.xlsx, args.fmod, lang=args.lang,
                                  tier=args.tier, vws_chars=vws_chars, overrides=overrides)
    task_table.write_csv(args.out_table, entries)
    print(f'对照表已生成: {args.out_table}（{len(entries)} 行）')
    print('请用 Excel/WPS 打开，填写「我要输入的文本」或「导入wav路径」，留空则不合成。')
    sys.exit(0)


def read_entries(args, vws_chars):
    """步骤 2：读对照表并重扫 fmod 填充 target_paths。"""
    entries = task_table.read_csv(args.out_table)
    if not entries:
        print('对照表为空')
        sys.exit(1)
    if args.fmod:
        from wtvoice.fmod_map import scan, _find_base
        mapping = scan(args.fmod, lang=args.lang, tier=args.tier, vws_chars=vws_chars)
        for e in entries:
            if e.key in mapping:
                e.target_paths = mapping[e.key]
        # alarm_radar 告警语音（Assets 根，中文文件名）：加入列表，合成后直接替换 FMOD 音频
        from wtvoice.models import VoiceEntry
        assets = _find_base(args.fmod)
        for text in ('敌方雷达锁定。', '敌导弹接近。'):
            path = os.path.join(assets, f'{text}.wav')
            if os.path.exists(path):
                entries.append(VoiceEntry(key=f'{text}.wav', ref_text=text,
                                          input_text=text, section='custom',
                                          target_paths=[path], volume_boost=3.0))
    return entries


def build_builder(args, vws_chars):
    return builder.Builder(out_dir=args.out_dir, lang=args.lang, tier=args.tier,
                           vws_chars=vws_chars, max_retries=args.max_retries,
                           ref_voice=args.voice, ffmpeg=args.ffmpeg,
                           max_auto_retries=0 if args.no_auto_fix else args.max_auto_retries,
                           n_candidates=max(2, min(3, args.candidates)),
                           silence_trim=args.silence_trim,
                           volume_gain=args.volume,
                           fmod_root=args.fmod)


def build_engine(args, vram_opt=None):
    """构造 TTS 引擎。vram_opt 显式传入时优先（Web UI 选模式用），否则取 args 默认。"""
    return TTSEngine(model_dir=args.model_dir, cfg_path=args.cfg_path,
                     device=args.device, is_fp16=not args.no_fp16,
                     use_emo_text=args.emo_text,
                     vram_opt=not args.no_vram_opt if vram_opt is None else vram_opt)


def main():
    args = absolutize_args(parse_args())
    vws_chars = [c.strip() for c in args.vws_chars.split(',') if c.strip()]
    overrides = load_overrides()
    if args.build_bank:
        from wtvoice.fmod_build import (build_bank, DEFAULT_EN_BANKS,
                                        replicate_language_banks,
                                        find_wt_sound_folder, copy_to_wt)
        banks = ([b.strip() for b in args.banks.split(',') if b.strip()]
                 if args.banks else DEFAULT_EN_BANKS)
        print('编译 bank:', ', '.join(banks))
        fmod = portable.resolve('fmod')
        ok, out = build_bank(os.path.join(fmod, 'sounds.fspro'), banks=banks)
        print(out[-3000:] if len(out) > 3000 else out)
        if ok:
            sound_dir = os.path.join(fmod, 'Build', 'sound')
            copied = replicate_language_banks(sound_dir, fmod)
            if copied:
                print(f'已复制多国籍版本 {len(copied)} 个 bank（_zh/_ru 等）')
            wt = args.wt_sound or (find_wt_sound_folder() if args.wt_auto else None)
            if wt:
                n, msg = copy_to_wt(sound_dir, wt)
                print(msg)
            elif args.wt_auto:
                print('未自动找到战雷 sound 文件夹，可用 --wt-sound 指定路径')
        sys.exit(0 if ok else 1)
    if args.regen_table or not os.path.exists(args.out_table):
        generate_table(args, overrides, vws_chars)
    entries = read_entries(args, vws_chars)
    b = build_builder(args, vws_chars)
    if args.dry_run:
        print('\n'.join(b.dry_run(entries)))
        sys.exit(0)
    needs_tts = any(e.input_text and not e.import_wav for e in entries)
    if needs_tts and not args.voice:
        print('有需合成的文本行，需要 --voice 参考音色（若全部走导入wav 则可不填）')
        sys.exit(1)
    engine = build_engine(args)
    stats = b.run(entries, engine=engine)
    skip_path = b.write_skip_list()
    print('统计:', stats)
    if skip_path:
        print('跳过清单:', skip_path)


if __name__ == '__main__':
    main()
