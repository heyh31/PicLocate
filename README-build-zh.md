# PicLocate

简体中文 | [English](README-build.md) · [项目首页](README.md)

[PicLocate](https://github.com/heyh31/PicLocate) 是一款桌面照片定位工具。它根据照片的拍摄时间，在 GPX 或 CSV 足迹中估算拍摄位置。你可以先检查匹配结果，在地图上微调，再把 GPS 信息写入照片。

**查看和分析不会修改文件。** 确认写入或清除定位会更新原路径上的照片，默认保留首次修改前的备份。macOS 和 Windows 版可以离线查看轨迹、校准坐标和修改定位。切换到「街道地图」后才会联网加载 OpenStreetMap。

## 使用

1. 选择照片和带时间的 GPX 或 CSV 轨迹，可以混选多个文件。侧栏的文件夹按钮会读取该层所有 GPX 和 CSV 文件。macOS 也支持把照片和轨迹一起拖进窗口。
2. 设置相机时区。若相机慢了 30 秒，在「时钟校正」里填 `30`，快了 30 秒则填 `-30`。
3. 点击「分析匹配」，或按 ⌘ Enter（Windows 用 Ctrl Enter）。点击照片行或用上下方向键切换照片，在地图旁对照画面、拍摄时间和坐标。即使没有匹配坐标，仍可查看照片。
4. 在「离线轨迹」上查看定位，或切换到「街道地图」核对地标。拖动图钉或点按地图可校准位置，用「恢复自动」撤销该照片的手动调整。
5. 勾选照片，点击「写入选中」，核对文件名、坐标及备份选项后确认。「写入全部」会处理所有可写的匹配结果，包括当前筛选隐藏的照片。两种操作都会跳过未匹配、本轮已写入或已清除定位的照片。

更换文件、修改匹配规则或重新分析会清除旧结果和手动调整。若文件在分析后被修改或替换，请重新分析。

## 桌面设置

点击右上角的齿轮打开设置。在 Mac 上也可以选择「PicLocate → 设置…」或按 `⌘,`，Windows 上可按 `Ctrl+,`。「使用说明」介绍匹配、预览和修改定位的步骤。「关于」显示版本号和 [GitHub 项目页](https://github.com/heyh31/PicLocate)。

| 通用设置 | 初始值 | 作用 |
| --- | --- | --- |
| 语言 | 简体中文 | 选择 English 立即切换界面，无需重启或重新分析 |
| 默认底图 | 离线轨迹 | 选「街道地图」后，有定位的照片会自动加载当前区域的 OpenStreetMap 底图。地图上的切换按钮只影响本轮查看 |
| 坐标格式 | 十进制度 | 可切换为度分秒，仅改变显示方式，保留已有校准和写入精度 |
| 首次修改前备份原图 | 开启 | 决定写入或清除时是否默认勾选备份，每次确认前都能单独调整 |

设置自动保存至 macOS 的 `~/Library/Application Support/PicLocate/preferences.json` 或 Windows 的 `%LOCALAPPDATA%\PicLocate\preferences.json`。文件仅包含以上设置，不记录照片、坐标或轨迹路径。

## 清除单张照片的定位

1. 选择照片，点击「查看定位」。无需导入轨迹。已有匹配结果时也可以直接点选照片行。
2. 查看当前预览，点击右上角的「清除定位…」。即使勾选了多张，也只会处理当前预览的照片。
3. 核对文件名、位置与备份选项，再点击「确认清除」。清除成功后，该照片会退出本轮待写入列表。重新分析后可以再次匹配。

Linux 版请使用「清除单张照片位置…」选择一个文件，并在确认框核对路径。

清除范围包括 EXIF GPS，以及内嵌 XMP、IPTC、QuickTime 中常见的坐标、拍摄地点和地名标签。操作无法恢复之前被覆盖的 GPS 值。描述、关键词、厂商私有字段、外部 XMP 文件、其他副本和备份仍可能包含位置信息。分享前请检查要发送的文件。

## CSV 足迹

CSV 足迹使用 UTF-8 编码、逗号分隔，列顺序不限，表头不区分大小写。下表列出参与匹配的字段。其他列会忽略。

| 字段 | 说明 |
| --- | --- |
| `timestamp` | 必填。Unix 时间戳，支持秒、小数秒或毫秒。直接换算为 UTC，不应用相机时区 |
| `longitude`、`latitude` | 必填。十进制度的经度、纬度，按原值使用 |
| `altitude` | 可选。海拔（米）。空白或无效值按未知处理 |
| `deleted` | 可选。非零表示已删除，跳过该点 |

每个 CSV 作为一条独立轨迹，按时间排序。不会跨文件插值。若同一段足迹同时导出了 GPX 和 CSV，选择一份即可。

## 照片与 RAW 预览

macOS 和 Windows 版可以点击照片或按空格打开大图。左右方向键切换照片，点按画面放大细节，放大后拖动画面可查看边缘，再点一次恢复。按 Esc 或空格关闭大图。

普通照片由系统图像组件解码。对于 DNG、CR2、CR3、NEF、ARW、RAF、RW2 等 RAW 文件，PicLocate 优先使用相机内嵌的预览图，并按 EXIF 方向显示。macOS 还会尝试用系统支持的 RAW 解码器补充预览。Windows 版依赖文件内可读取的 JPEG。画面清晰度与相机设置及系统格式支持有关，无法预览时仍可继续检查轨迹和匹配结果。

预览仅在本机按需生成，最多缓存最近六张小图。地图旁的小图长边上限为 1120 像素，大图为 3000 像素。不会在照片目录里生成预览文件。

## 安装和运行

使用打包版时，macOS 打开 DMG 后将 PicLocate 拖到「应用程序」，Windows 运行 `PicLocate.exe`。打包版包含 Python、ExifTool 和时区数据。macOS 使用系统 WebKit 和 `/usr/bin/perl`，Windows 需要 Microsoft Edge WebView2 运行时。构建方法和测试版限制见 [打包说明](BUILDING.md)。

从源码运行需要 **Python 3.10+、[ExifTool](https://exiftool.org/)** 和时区数据。无需 Conda。

| 平台 | 准备环境 |
| --- | --- |
| macOS | 建议使用 macOS 12.3 或更新版本。安装 Xcode 命令行工具（`xcode-select --install`），可用 `brew install exiftool` 安装 ExifTool |
| Windows | 安装 WebView2 运行时。解压 ExifTool，将 `exiftool(-k).exe` 改名为 `exiftool.exe`，保留同级 `exiftool_files`，将所在目录加入 PATH |
| Debian / Ubuntu | 使用 Tk 界面。运行 `sudo apt install python3-venv python3-tk libimage-exiftool-perl tzdata` |

在项目根目录执行以下命令。Windows 可把 `python3` 换为 `py`，激活命令换为 `.\.venv\Scripts\Activate.ps1`。

```bash
python3 -m venv .venv
source .venv/bin/activate
python -m pip install .
python -m geolocate --check
python -m geolocate
```

环境已经就绪时也可以直接运行 `python app.py`。安装后可用 `piclocate` 启动。Windows 安装时会自动带上 `tzdata` 和 `pywebview`。macOS 从源码首次启动时会编译 Swift 窗口并缓存到 `~/Library/Caches/org.piclocate.desktop/`，DMG 已包含编译好的窗口组件。

- 在 Linux 上找不到 Tk 时，用 `python -m tkinter` 检查当前解释器。
- ExifTool 不在 PATH 时，将环境变量 `LOCATE_EXIFTOOL` 指向可执行文件。源码版也兼容本地 `vendor/Image-ExifTool-*/exiftool` 和 Windows 下的 `vendor/**/exiftool*.exe`。源码仓库不附带这些文件。

## 坐标怎么计算

- 依次尝试 EXIF 的 `DateTimeOriginal`、`CreateDate`、`ModifyDate`。照片自带 UTC 偏移时优先采用，否则按相机时区解释，默认 `Asia/Shanghai`。校正钟差后统一换算到 UTC。夏令时切换导致本地时间重复或不存在且没有明确偏移时，跳过该照片。
- 读取 GPX 的 `trkpt`。缺时区按 UTC 处理，缺时间或坐标无效的点会跳过。不同文件、不同轨迹段分别匹配。
- 时间吻合时直接使用轨迹点。否则在同段内按时间线性插值，默认最大间隔 **10 分钟**。多段重叠时优先采用间隔最短的点对。跨越 ±180° 经线时沿短方向计算。海拔只有一端可用时沿用该端。
- 无法插值时再找最近点，默认容差 **2 分钟**，设为 `0` 可关闭最近点回退。超出容差则不写入。

例如相邻点在 10:00 和 10:02，照片校正后为 10:01，估算位置就是两点的中点。可信度反映时间间隔，无法保证实际路线和直线一致。

## 备份与恢复

写入和清除都在照片所在目录的临时副本上进行。写入时会更新经纬度、海拔、UTC 日期时间和 WGS-84 坐标系。没有海拔数据时会清除旧 GPS 海拔。程序会回读坐标或检查目标位置标签是否已移除，核对文件类型、可用的尺寸、方向和拍摄时间，并比较 ExifTool 支持的图像数据摘要。校验不通过时保留原图。通过后，程序按选项备份，检查原文件有无变动，再用临时副本原子替换原路径。批量操作逐张执行。

**不保留备份会失去回退到本次修改前版本的保障。** macOS 和 Windows 的确认框沿用「通用」中的备份设置，在确认框内更改只影响当前操作。Linux 使用窗口内的备份选项。关闭备份后，如果当前格式或 ExifTool 无法提供图像数据的 SHA-256 摘要，程序会停止替换。图像数据摘要只覆盖 ExifTool 识别的图像内容，无法保证所有附属数据完整，也无法消除磁盘故障等风险。

- 勾选备份时，若目录中没有 `photo.jpg.locate-backup`，程序会在修改 `photo.jpg` 前创建它。后续操作不会覆盖或删除已有备份。请留出工作副本和备份需要的磁盘空间。硬链接到原文件的其他路径会保留原内容。
- 恢复时先退出 PicLocate，将当前图片移到别处，再复制备份并去掉副本文件名末尾的 `.locate-backup`。
- 格式支持取决于 ExifTool。使用新相机的 RAW 或特殊格式时，建议先在副本上验证。

## 地图与隐私

macOS 和 Windows 窗口内置 [Leaflet](geolocate/web/leaflet/LICENSE) 和本地界面资源。默认在经纬网格上绘制照片时间前后各 15 分钟的轨迹。地图操作只更新预览，写入仍需确认。

「街道地图」按当前视野请求 [OpenStreetMap](https://www.openstreetmap.org/copyright) 瓦片。安装包不含离线街道数据，也不会批量预取瓦片。联网期间，地图服务可看到访问 IP 和浏览区域，切换照片也可能请求新区域。照片、EXIF 和轨迹文件均在本机处理。详见[瓦片使用政策](https://operations.osmfoundation.org/policies/tiles/)。

Linux 版沿用 Tk 界面。选择「地图校准（联网）」会在浏览器中打开本机临时页面，从 unpkg.com 加载 Leaflet 并请求 OpenStreetMap 瓦片。点击「应用到 PicLocate」返回坐标。完全离线使用时请跳过此步骤。

## 许可证

PicLocate 采用 [GNU 通用公共许可证第 3 版（GPLv3）](LICENSE)。发布 DMG 或 EXE 时，请在下载页同时提供该版本完整的对应源码和构建脚本。

第三方组件保留各自的许可。内置地图使用 [Leaflet（BSD 2-Clause）](geolocate/web/leaflet/LICENSE)。打包版随附的 [ExifTool](https://exiftool.org/) 由 Phil Harvey 开发，其地名数据库使用经整理的 [GeoNames 数据](https://www.geonames.org/export/)。

## 开发

```bash
python -m pip install -e .
python -m unittest discover -s tests -v
LOCATE_RUN_GUI_TESTS=1 python -m unittest discover -s tests -v
```

测试使用临时生成的数据。没有 ExifTool 时跳过真实读写测试。`LOCATE_RUN_GUI_TESTS=1` 用于 Tk 窗口测试。在 macOS 上，`python -m geolocate --check` 会在隐藏窗口里加载页面，并检查地图控件与 Python 后端通信。

| 模块 | 职责 |
| --- | --- |
| `geolocate/tracks.py`、`gpx.py`、`matching.py` | 流式读取 CSV 和 GPX、按段索引、时间匹配 |
| `geolocate/exif.py`、`preview.py` | ExifTool 调用、元数据解析、内嵌 JPEG 提取和安全写入 |
| `geolocate/models.py`、`workflow.py` | 数据模型、批量分析与写入 |
| `geolocate/desktop.py`、`preferences.py`、`web/` | 桌面会话、设置、文件列表、内嵌地图和校准 |
| `geolocate/macos.py`、`native/Locate.swift` | macOS 窗口、拖放、文件选择和 WebKit 通信 |
| `geolocate/webview_host.py` | Windows 窗口与 WebView2 通信 |
| `geolocate/ui/`、`map_editor.py`、`map.html` | Linux 的 Tk 界面和浏览器地图会话 |

在脚本中也可以只做预览，无需打开桌面窗口。`load_track_files(paths)` 支持混合读取 GPX 和 CSV，原有 `load_gpx_files(paths)` 接口仍可使用。

```python
from geolocate import ExifTool, MatchSettings, analyze_files

rows, index = analyze_files(
    ["photo.jpg"], ["track.csv"], MatchSettings(timezone_name="Asia/Shanghai"), ExifTool()
)
for row in rows:
    print(row.metadata.path.name, row.status)
    if row.match:
        print(row.match.latitude, row.match.longitude)
```
