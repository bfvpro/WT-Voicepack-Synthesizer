# -*- coding: utf-8 -*-
# 启动器：环境自检 → FMOD 路径 → 启动 Web UI。
# 由「启动语音包UI.bat」调用；所有中文提示都放在这里（.bat 保持纯 ASCII 避免编码坑）。
#
#   python launcher.py               启动 Web UI（先自检）
#   python launcher.py --check       只做环境自检并输出报告（供「检查环境.bat」）
#   python launcher.py <args...>     把参数透传给 run_webui.py（如 --help）
import os
import subprocess
import sys

ROOT = os.path.dirname(os.path.abspath(__file__))
os.chdir(ROOT)
if ROOT not in sys.path:
    sys.path.insert(0, ROOT)


def _setup_console():
    """把控制台切到 UTF-8，避免中文/符号（✓✗ 等）在 GBK 控制台报错或乱码。
    运行时设置，不影响 .bat 文件解析。"""
    if os.name == 'nt':
        try:
            import ctypes
            ctypes.windll.kernel32.SetConsoleOutputCP(65001)
            ctypes.windll.kernel32.SetConsoleCP(65001)
        except Exception:
            pass
    for s in (sys.stdout, sys.stderr):
        if s is not None and hasattr(s, 'reconfigure'):
            try:
                s.reconfigure(encoding='utf-8', errors='replace')
            except Exception:
                pass


_setup_console()


def _human_mb(size):
    return f'{size / 1024 / 1024:.1f} MB'


def _health_check_report():
    """自愈 + 关键文件检查，返回 True=通过。"""
    from wtvoice import portable
    portable.ensure_selfhealed()   # 清 editable 污染 + 删损坏 FST 缓存
    total, missing = portable.health_report()
    if missing:
        print('环境自检未通过，缺少以下 %d 项：' % len(missing))
        for label, rel in missing:
            print('  - %s: %s' % (label, rel))
        return False
    return True


def check_and_report():
    """完整自检报告（供「检查环境.bat」双击运行）。"""
    print('=' * 56)
    print('   学浅的战雷语音包合成器 · 环境自检')
    print('=' * 56)
    print('项目根目录:', ROOT)
    print()
    _warn_chinese_path()
    ok = _health_check_report()
    print()
    # 逐个模型缓存明细
    print('[模型缓存明细]')
    from wtvoice import portable
    hub = portable.resolve('hf_download', 'hub')
    for label, rel in (('MaskGCT 语义编码器', 'models--amphion--MaskGCT'),
                       ('Campplus 说话人', 'models--funasr--campplus'),
                       ('BigVGAN 声码器', 'models--nvidia--bigvgan_v2_22khz_80band_256x'),
                       ('W2V-BERT', 'models--facebook--w2v-bert-2.0')):
        d = os.path.join(hub, rel)
        size = ''
        if os.path.isdir(d):
            sz = sum(os.path.getsize(os.path.join(dp, f)) for dp, _dn, fns in os.walk(d) for f in fns)
            size = '（%s）' % _human_mb(sz)
        print('  %s %s %s' % ('✓' if os.path.isdir(d) else '✗', label, size))
    print()
    print('=' * 56)
    if ok:
        print('结论：环境完整，可直接双击「启动语音包UI.bat」使用。')
    else:
        print('结论：以上 ✗ 项需补全。请确认整个文件夹复制完整，或重新打包。')
    print('=' * 56)
    return 0 if ok else 1


def read_fmod_path():
    """读取 fmod_path.txt 里的 FMOD 工程路径；缺失/为空用默认 fmod。"""
    try:
        with open(os.path.join(ROOT, 'fmod_path.txt'), encoding='utf-8-sig', errors='replace') as f:
            p = f.read().strip()
        if p:
            return p
    except OSError:
        pass
    return 'fmod'


def _warn_chinese_path():
    """中文路径会让 pynini 文本正则化失败（Read failed），需醒目提示。"""
    from wtvoice import portable
    if portable.path_is_ascii():
        return
    print('!' * 60)
    print('【警告】当前文件夹所在的完整路径含有中文/非英文字符！')
    print('  路径: %s' % portable.PROJECT_ROOT)
    print('  文本正则化引擎(pynini)无法读取中文路径，放在中文目录下合成必然报')
    print('  「Read failed」。请把整个文件夹移到纯英文/数字路径（如 D:\\WT-Voicepack）')
    print('  后再运行。文件夹名字本身是英文的即可，可以放在任意英文路径下。')
    print('!' * 60)
    print()


def main():
    args = sys.argv[1:]
    if args and args[0] == '--check':
        return check_and_report()

    _warn_chinese_path()

    if not _health_check_report():
        print()
        print('请确认整个文件夹复制完整后再启动。')
        return 1

    if args:
        # 透传参数模式：python launcher.py --help 等
        return subprocess.call([sys.executable, os.path.join(ROOT, 'run_webui.py')] + args)

    # 正常启动：带默认 FMOD 路径
    fmod = read_fmod_path()
    cmd = [sys.executable, os.path.join(ROOT, 'run_webui.py')]
    if fmod:
        cmd += ['--fmod', fmod]
    print('正在启动 Web UI（FMOD 工程: %s）...' % fmod)
    print('浏览器打开后即可开始合成；参考音色可在页面内点击/拖拽上传切换；Ctrl+C 退出')
    return subprocess.call(cmd)


if __name__ == '__main__':
    try:
        sys.exit(main())
    except KeyboardInterrupt:
        sys.exit(0)
