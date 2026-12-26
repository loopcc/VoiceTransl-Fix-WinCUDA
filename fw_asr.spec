# -*- mode: python ; coding: utf-8 -*-
# faster-whisper（CTranslate2）听写 worker：独立于主程序的子运行时，
# 产物落到 vt-final\fw_asr\（fw_asr.exe + _internal\），由 app.spec 整目录打入发行包。

from PyInstaller.utils.hooks import collect_data_files, collect_dynamic_libs

datas = collect_data_files('faster_whisper')  # 含 assets/silero_vad_v6.onnx
binaries = collect_dynamic_libs('ctranslate2')  # ctranslate2.dll / cudnn64_9.dll / libiomp5md.dll

a = Analysis(
    ['fw_asr.py'],
    pathex=[],
    binaries=binaries,
    datas=datas,
    hiddenimports=['ctranslate2', 'tokenizers', 'faster_whisper', 'onnxruntime'],
    hookspath=[],
    hooksconfig={},
    runtime_hooks=[],
    excludes=['PyQt-Fluent-Widgets', 'PyQt5', 'torch', 'torchaudio', 'PIL', 'av', 'av',
              'pandas', 'scipy', 'numba', 'llvmlite', 'matplotlib', 'pydantic', 'pydantic_core', 'hf_xet'],
    noarchive=False,
    optimize=0,
)
# onnxruntime-directml 残留的 DirectML.dll（18 MB）不参与推理，去掉省体积
a.binaries = [b for b in a.binaries if 'directml' not in b[0].lower()]

# onnxruntime-directml 残留的 DirectML.dll（18 MB）不参与推理，去掉省体积
a.binaries = [b for b in a.binaries if 'directml' not in b[0].lower()]

pyz = PYZ(a.pure)

exe = EXE(
    pyz,
    a.scripts,
    [],
    exclude_binaries=True,
    name='fw_asr',
    debug=False,
    bootloader_ignore_signals=False,
    strip=False,
    upx=True,
    console=True,
    disable_windowed_traceback=False,
    argv_emulation=False,
    target_arch=None,
    codesign_identity=None,
    entitlements_file=None,
)
coll = COLLECT(
    exe,
    a.binaries,
    a.datas,
    strip=False,
    upx=True,
    upx_exclude=[],
    name='fw_asr',
)
