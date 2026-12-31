# TWRP 外屏适配 · 小米 MIX Fold 2

面向内屏无法使用的 MIX Fold 2（22061218C，代号 `zizhan`）。目标固件为国行 HyperOS `OS2.0.10.0.VLRCNXM`，Android 15。Recovery 源码来自 TeamWin 的 Android 14.1 分支。

**当前为非官方实验项目，未经真机验证。Actions 产物缺少本机组装步骤，请勿直接刷入。** 仓库只发布适配源码、检查脚本和文档。镜像、原厂二进制、备份及签名密钥均不入库。

## 外屏行为

| 项目 | 实现 |
| --- | --- |
| 显示 | 仅选择已连接的 DSI-2 外屏和 1080×2520 模式。优先 59–61 Hz，缺少该刷新率时选择外屏首选模式 |
| 内屏保护 | 没有匹配的外屏就终止图形初始化，避免自动切回内屏或默认帧缓冲 |
| 触摸 | 识别 fts-sec，过滤 fts-pri 和其他多点触摸屏，保留实体按键 |
| 背光 | 固定 panel1-backlight 路径，启动亮度值 200，关闭触控振动 |
| 分区 | 独立 A/B Recovery，Android v4 镜像头，100 MiB，无内核。依赖相同版本 boot 和 vendor_boot |
| 安装 | 14.1 源码补丁要求校验 ZIP 签名。组装时保留小米原厂 OTA 证书，失败后不自动重刷 Recovery |

## 导航

- [构建与验证](docs/build.md) 说明固定源码、准备厂包、离线组装及检查方法。
- [实机验证清单](docs/testing.md) 区分电脑检查和手机端验证，说明首次测试边界。
- [设备树](device/xiaomi/zizhan) 包含机型参数、挂载表和驱动加载顺序。
- [TeamWin 补丁](patches) 与 [构建流程](.github/workflows/build.yml) 可独立审阅。

## 来源

[TeamWin Recovery](https://github.com/TeamWin/android_bootable_recovery/tree/426b747737e7ce9e9e17da5b4d2ba883f296aec7) · [最小源码清单](https://github.com/minimal-manifest-twrp/platform_manifest_twrp_aosp/tree/cb31ddec08f495d3f70631b22140642d0045ba0d) · [HyperOS 版本索引](https://xmfirmwareupdater.com/hyperos/zizhan/stable/OS2.0.10.0.VLRCNXM/)

本项目与 TeamWin、小米没有官方隶属关系。上游代码及其补丁遵从各文件原有许可。另行制作的 TWRP 3.7.1_12-0 本地用户空间移植版和这里的 14.1 构建产物属于两条不同的构建路线。
