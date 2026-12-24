# Godot 3D Web 上线就绪标准 (Release Readiness Criteria · RRC)

| 维度 | 权重 | 必要标准（自动门禁 + 人工试玩） |
| --- | --- | --- |
| **Godot 3D 技术与测试** | 25 | `Godot --headless --import` 零错误，`res://tests/test_runner.tscn` 全部通过，渲染器锁定 `gl_compatibility` |
| **Web 导出与包体** | 20 | 单线程 WebGL 导出成功，含 `index.html` / `.wasm` / `.pck` / `.js`，压缩包体积 ≤ 35 MB |
| **Chrome WebGL 实测** | 25 | 无头 Chrome 真实加载，零 Console/Page Error，`<canvas>` 非纯色白/黑屏，键盘交互后产出实机截图 |
| **Blender 3D PBR 资产** | 15 | 全部 `.glb` 满足面数预算（≤ 25,000）、存在 UV (`TEXCOORD_0`) 与 `pbrMetallicRoughness`、附带四视角转盘图 |
| **代码生成音效 DSP** | 15 | 44.1 kHz 16-bit WAV，峰值 < -0.3 dBFS（零削波），RMS > -45 dBFS（非静音），可由 `audio/scripts/*.py` 复现 |
| **人工试玩（制作人）** | 审批门禁 | 具备开始/游玩/暂停设置/胜利重开完整闭环，无软锁，制作人在 `/play/{ticket}/` 实玩打分并记录下轮迭代反馈 |
