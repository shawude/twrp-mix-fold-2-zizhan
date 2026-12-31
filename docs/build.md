# 构建与验证

## 1. 生成中间镜像

仓库所有者可在 GitHub Actions 中手动运行 `Build TWRP for zizhan`。流程使用标准 Ubuntu 24.04 托管运行器，仅请求仓库内容读取权限。输入 `revision` 推荐填写设备树提交的完整哈希。使用 main 时，流程会在上游同步结束后再检出当时的 main。

| 输入 | 固定版本 |
| --- | --- |
| TWRP 清单 twrp-14.1 | `cb31ddec08f495d3f70631b22140642d0045ba0d` |
| TeamWin Recovery android-14.1 | `426b747737e7ce9e9e17da5b4d2ba883f296aec7` |
| 本地使用的厂包 | `zizhan-ota_full-OS2.0.10.0.VLRCNXM-user-15.0-88cb201465.zip` |

构建流程记录实际同步的清单和设备树提交。请保留 `host-logs` 和 `zizhan-build-input`，核对源码与构建日志。后者只用于离线组装。构建不需要连接设备。

## 2. 准备原厂输入

在 Linux 上安装 Python 3.9 或更高版本、Python 的 lz4 包、lz4 命令行、OpenSSL、dump.erofs 1.9、GNU readelf 以及来自 AOSP 的 avbtool。将 [小米官方 OTA](https://cdnorg.d.miui.com/OS2.0.10.0.VLRCNXM/zizhan-ota_full-OS2.0.10.0.VLRCNXM-user-15.0-88cb201465.zip) 保存在仓库以外。以下命令从仓库根目录执行，路径按本机情况替换。

~~~bash
python3 -m unittest discover -s tests -v
python3 scripts/prepare.py /path/to/official.zip --out /path/to/work
~~~

脚本校验固定的证书指纹、payload 元数据签名及实际读取的 OTA 操作。它完整重建 recovery 和 vendor_dlkm，只重建 vendor 与 system 的必要区段，最后核对 [输入摘要](../scripts/inputs.json)。它不能证明整份 OTA ZIP 的其他内容完好。

脚本会准备 21 项输入，包括原厂 Recovery、3 个触摸模块、4 个触摸资源文件和 13 个硬件相关共享库。14.1 只取其中的启动控制库，其余部分供独立的本地移植路线使用。已有同名文件内容冲突时操作终止。

## 3. 离线组装

仅使用自己审核过的构建产物。以下命令需要本地独立的 4096 位 RSA 测试签名私钥。将其放在仓库外，不要放入构建日志或 Actions。输出目录必须是新路径。

~~~bash
python3 scripts/assemble.py /path/to/ci/recovery.img \
  --work /path/to/work --key /private/recovery.pem --out /path/to/final
cd /path/to/final
avbtool verify_image --image recovery.img --key avb.pub.pem
sha256sum recovery.img
~~~

组装时校验内核为空、头部版本、原厂摘要、驱动清单和固件搜索路径，从原厂恢复充电配置、DSP 支持和 OTA 证书。最终镜像移除普通 ADB 调试守护程序。签名后重新展开，逐项对比文件内容和权限。独立测试签名不能获得小米官方信任。

## 4. 检查依赖

回到仓库根目录运行以下命令。静态检查不运行待测程序。

~~~bash
python3 scripts/check_linker.py --static-only /path/to/final/recovery.img
~~~

查看缺失服务、强导入和辅助库警告。需要完整服务集时使用 `--strict-aux` 并额外核对列出的缺失服务。QEMU 路径只支持工具中固定摘要的 Android 12L 链接器。14.1 镜像请保持静态检查。通过后仍需逐项完成[实机验证](testing.md)。
