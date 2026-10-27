# Blackhole 视觉参考与实现说明

- 作品：[Blackhole](https://fragcoord.xyz/s/bdf4dchf)
- 作者：Xor
- 核查日期：2026-10-27
- 核查位置：原作 About、Export → Code 与 [FragCoord Terms](https://fragcoord.xyz/terms)。
- Export 明确显示 “No license specified”。平台条款没有替作者授予一项通用的商业复用许可。

本项目没有嵌入 iframe、远程着色器或原作导出文件。blackhole.frag 将参考作品的五段数学映射展开为本地、可读的 WebGL 1 实现：视口归一化、偏心有理透镜、对数旋转、九次反馈叠加、光密度转移。保留了决定流场结构的映射关系，重写了实现组织和输出色彩，并加入有限值保护；这里明确保留作品参考关系，不把它描述为无关的原创算法。

当前交付用于本地视觉验证。将此映射用于生产或对外再分发之前，需要确认作者允许的使用范围；不把“网页可见”或“可导出”视为授权。背景的编排、生命周期、控制、深浅主题与页面设计由本项目实现。blackhole-dark.webp、blackhole-light.webp 是本地着色器在固定时刻生成的降级静帧，沿用同一参考说明。

这是艺术化的二维流场与光环表现，不是真实广义相对论模拟。
