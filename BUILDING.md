# PicLocate 桌面应用打包

从项目根目录执行。使用独立的虚拟环境，避免把日常工作环境里的大型依赖和本机目录信息打包进去。[PyInstaller](https://pyinstaller.org/en/stable/) 需要在目标系统上运行，macOS 和 Windows 分别构建。

## macOS

需要 Python 3.10+、Xcode 命令行工具（含 Swift 编译器）、系统 Perl、`sips`、`iconutil`、`rsync`、`plutil`、`codesign` 和 `hdiutil`。下载 [ExifTool Perl 发行包](https://exiftool.org/)，将解压后的目录路径作为脚本参数。示例中的版本号可替换。

```bash
python3 -m venv .venv
source .venv/bin/activate
python -m pip install '.[build]'
scripts/build_macos.sh vendor/Image-ExifTool-13.55
```

输出文件为 `dist/PicLocate-macOS-<架构>.dmg`，架构取决于构建用的 Python。磁盘映像内的 `PicLocate.app` 使用应用标识符 `org.piclocate.desktop`。脚本用 `xcrun swiftc` 编译 Cocoa 和 WebKit 窗口，从 `geolocate/web/piclocate.svg` 生成应用图标，并内置网页资源及 Leaflet。ExifTool 目录只复制 `exiftool`、`lib/` 和 `README`。应用使用系统 WebKit 和 `/usr/bin/perl`，无需单独安装浏览器或 Python。

构建前可将 `PICLOCATE_RUNTIME_NOTICES` 设为本次 Python 环境附带的动态库许可声明汇总文件路径。脚本会将它复制到 `PicLocate.app/Contents/Resources/notices/Runtime.txt`。

脚本校验应用签名，在精简的 PATH 下禁用外部时区库并执行 `--check`，然后生成并校验磁盘映像。启动检查会在隐藏窗口加载本地界面，验证插画、地图控件、Python 通信、时区数据和 ExifTool，无需联网。

此脚本生成本地测试版，使用临时签名，未做 Developer ID 签名或 [Apple 公证](https://developer.apple.com/documentation/security/notarizing-macos-software-before-distribution)。对外分发前请单独完成签名、公证和干净系统安装测试。

## Windows

使用 Windows 64 位 Python 3.10+、PowerShell 和 Microsoft Edge WebView2 运行时。下载并解压 [ExifTool Windows 版](https://exiftool.org/)，目录中应包含 `exiftool(-k).exe` 或 `exiftool.exe` 和同级 `exiftool_files`。

```powershell
py -3 -m venv .venv
.\.venv\Scripts\Activate.ps1
python -m pip install '.[build]'
.\scripts\build_windows.ps1 -ExifToolDir 'C:\tools\exiftool'
```

输出为 `dist\PicLocate.exe`，应用图标来自 `assets\piclocate.ico`。脚本只重命名暂存的 ExifTool 副本，并在构建后执行 `--check`。Windows 启动检查只验证资源、时区、ExifTool 和 pywebview 导入，仍需在目标系统打开应用检查 WebView2 交互。单文件应用启动时会解包到临时目录。当前脚本不含代码签名步骤。

## 发布前检查

- 从应用菜单或齿轮打开设置。修改坐标格式并重启，检查选择是否保留。确认「关于」里的项目页能在系统浏览器打开。
- 在目标系统上使用合成照片和 GPX、CSV 轨迹，验证离线分析、图钉校准、恢复自动、坐标写入和备份恢复。用横、竖两张含内嵌 JPEG 的 RAW 测试方向、快速切换、放大与写入后预览。联网后切换到街道地图，核对署名和断网时的提示。
- 仅导入照片，验证查看原有定位、取消清除和单张清除。分别测试开启与关闭备份，核对图像数据摘要、同批其他照片及原有备份。清除后执行「写入全部」应跳过该照片。
- 审核 `git status --short -uall` 和 `git diff --cached --name-only`，确认没有真实照片、轨迹、备份、身份信息或本机路径。构建目录、第三方工具和个人素材默认在 Git 忽略范围内。
- 将 [GPLv3 许可证](LICENSE) 与发布版本的完整对应源码、构建脚本一起提供。在 DMG 和 EXE 下载位置附上同一版本的源码链接，避免只指向持续变化的默认分支。
- 核对实际打包的 Python、ExifTool（含 GeoNames 地名数据）、Leaflet、时区数据及 Windows 的 pywebview 等依赖及其第三方声明。保留 `geolocate/web/leaflet/LICENSE`，并在街道地图中显示 OpenStreetMap 署名。
