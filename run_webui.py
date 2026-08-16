#!/usr/bin/env python
# index-tts-20/run_webui.py
import os, sys, argparse, webbrowser

import build_wt_voicepack  # noqa: F401  执行模块级可迁移引导（HF 缓存/editable 污染/FST 自愈）
from build_wt_voicepack import read_entries, build_builder, build_engine, absolutize_args
from wtvoice import websession
from wtvoice.webapp import AppServer


def parse_args():
    ap = argparse.ArgumentParser(description='战争雷霆语音包 试听确认 Web UI')
    ap.add_argument('--voice', default='', help='参考音色 wav 路径')
    ap.add_argument('--out-table', default='voice_table.csv', help='对照表 CSV 路径')
    ap.add_argument('--out-dir', default='voicepack_build', help='构建目录')
    ap.add_argument('--fmod', default='', help='FMOD 工程根目录（只读对文件名）')
    ap.add_argument('--lang', default='english_us')
    ap.add_argument('--tier', default='both', choices=['high', 'med', 'both'])
    ap.add_argument('--vws-chars', default='betty,rita,xiao906')
    ap.add_argument('--max-retries', type=int, default=3)
    ap.add_argument('--max-auto-retries', type=int, default=3)
    ap.add_argument('--no-auto-fix', action='store_true', help='关闭自动修复重试（推荐提示仍会出现）')
    ap.add_argument('--candidates', type=int, default=3, help='候选对比组数（2-3）')
    ap.add_argument('--silence-trim', type=int, default=0, metavar='0-100',
                    help='去静音强度（0=关闭；可在页面滑块实时调节）')
    ap.add_argument('--volume', type=float, default=1.0, metavar='0.5-3.0',
                    help='音量增益倍数（1.0=不变；可在页面滑块实时调节）')
    ap.add_argument('--ffmpeg', default='')
    ap.add_argument('--model-dir', default='checkpoints')
    ap.add_argument('--cfg-path', default='checkpoints/config.yaml')
    ap.add_argument('--device', default=None)
    ap.add_argument('--no-fp16', action='store_true', help='禁用 FP16')
    ap.add_argument('--no-vram-opt', action='store_true',
                    help='关闭显存优化（默认把 FP32 子模型转 FP16 减显存）')
    ap.add_argument('--emo-text', action='store_true',
                    help='根据文本自动推断情感（IndexTTS 原生；页面勾选框可实时切换）')
    ap.add_argument('--port', type=int, default=8765, help='HTTP 端口（默认 8765）')
    return ap.parse_args()


def main():
    args = absolutize_args(parse_args())
    if not os.path.exists(args.out_table):
        print(f'未找到对照表 {args.out_table}')
        print('请先用 build_wt_voicepack.py 生成：python build_wt_voicepack.py --xlsx 台词.xlsx --fmod 工程目录')
        sys.exit(1)

    vws_chars = [c.strip() for c in args.vws_chars.split(',') if c.strip()]
    entries = read_entries(args, vws_chars)
    b = build_builder(args, vws_chars)

    # 参考音色无需启动时设置：页面内可随时点击/拖拽上传并切换
    session = websession.WebSession()
    session.start_stdout_tee()
    # 运行模式设置（开始时在页面选择）；engine_factory 读它决定是否显存优化
    settings = {'vram_opt': not args.no_vram_opt}
    def _ef():
        return build_engine(args, vram_opt=settings['vram_opt'])
    server = _start_server(session, b, _ef, entries,
                           args.out_dir, args.port, table_path=args.out_table,
                           fmod_root=args.fmod, settings=settings)
    url = f'http://127.0.0.1:{server.server_address[1]}'
    print('语音包 Web UI 已启动: ' + url)
    print('浏览器将自动打开；Ctrl+C 退出')
    try:
        webbrowser.open(url)
    except Exception:
        pass
    try:
        server.serve_forever()
    except KeyboardInterrupt:
        print('已退出')


def _start_server(session, builder, engine_factory, entries, out_dir, port,
                  table_path=None, fmod_root='', settings=None):
    """端口被占自动 +1，最多尝试 10 个端口。"""
    for p in range(port, port + 10):
        try:
            return AppServer(('127.0.0.1', p), session, builder, engine_factory,
                             entries, out_dir, table_path=table_path,
                             fmod_root=fmod_root, settings=settings)
        except OSError:
            continue
    raise SystemExit(f'无法绑定端口 {port}~{port + 9}')


if __name__ == '__main__':
    main()
