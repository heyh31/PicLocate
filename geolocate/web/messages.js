"use strict";

// Translate the backend's display text only. The app still uses the original
// method and confidence values to decide which actions are available.
const backendEnglish = {
  "精确": "Exact",
  "插值": "Interpolated",
  "最近点": "Nearest",
  "手动": "Manual",
  "高": "High",
  "中": "Medium",
  "低": "Low",
  "手动修正": "Manually adjusted",
  "照片时间与轨迹点完全一致": "The capture time matches a track point exactly.",
  "已在地图中手动调整最终写入位置": "The location was adjusted on the map.",
  "未匹配": "Unmatched",
  "未匹配：附近没有满足阈值的轨迹点": "No track points meet the time limits.",
  "没有可用的拍摄时间": "No capture time available.",
  "处于时区切换时段，请确认拍摄时的 UTC 偏移": "The clocks changed around this time. Check the UTC offset when the photo was taken.",
  "校正后的拍摄时间超出范围": "The corrected capture time is out of range.",
  "查看照片定位": "View photo location",
  "已清除定位，重新分析后可再次匹配。": "Location removed. Analyze again to match this photo.",

  // Selection and preview
  "请通过文件选择器选择文件。": "Use the file picker to select files.",
  "请先选择照片。": "Select photos first.",
  "请先选择至少一张图片和一个 GPX 或 CSV 轨迹文件。": "Select at least one photo and one GPX or CSV track file.",
  "没有找到支持的照片。": "No supported photos found.",
  "没有找到 GPX 或 CSV 轨迹文件。": "No GPX or CSV track files found.",
  "所选文件夹中没有 GPX 或 CSV 轨迹文件。": "This folder contains no GPX or CSV track files.",
  "不支持的文件类型。": "Unsupported file type.",
  "请选择支持的文件格式。": "Select a supported file format.",
  "暂时无法选择文件。": "File selection is temporarily unavailable.",
  "所选图片无效，请重新选择。": "Invalid photo selection. Select a photo again.",
  "图片选择已改变，请重新分析。": "The photo selection changed. Analyze again.",
  "图片不存在或无法读取": "The photo is missing or unreadable.",
  "无法访问原图，请重新选择。": "Cannot access the original photo. Select it again.",
  "无法读取原图。": "Cannot read the original photo.",
  "原图已变更，请重新分析。": "The original photo changed. Analyze again.",
  "预览尺寸无效。": "Invalid preview size.",
  "无法预览此照片，请重新分析。": "Cannot preview this photo. Analyze again.",
  "无法生成此照片的预览。": "Cannot create a preview of this photo.",
  "无法为这张照片生成预览。": "Cannot create a preview of this photo.",
  "无法读取照片的内嵌预览。": "Cannot read the embedded preview.",
  "照片中没有可用的 JPEG 预览。": "This photo has no usable JPEG preview.",

  // Time, tracks and matching
  "请填写相机时区。": "Enter the camera time zone.",
  "时间校正和匹配阈值必须是有限数值。": "Enter finite numbers for the clock correction and matching limits.",
  "最大插值间隔必须大于 0，最近点容差不能小于 0。": "The maximum interpolation gap must be positive. Nearest point tolerance cannot be negative.",
  "GPX 时间缺少时分秒": "The GPX timestamp is missing the time of day.",
  "所选 GPX 中没有包含有效时间和坐标的轨迹点。": "No GPX track points have both a valid time and valid coordinates.",
  "所选文件中没有有效轨迹点，请检查时间、经纬度和删除标记。": "No valid track points found. Check timestamps, coordinates and deletion flags.",
  "无法为零个轨迹点建立索引。": "There are no track points to index.",
  "轨迹预览时间范围必须是非负有限值。": "The track preview time range must be finite and nonnegative.",
  "每段的预览点数必须大于零。": "Each segment must have at least one preview point.",
  "匹配时间必须包含时区。": "The time used for matching must include a time zone.",
  "轨迹点时间必须包含时区。": "Track point times must include a time zone.",
  "GPS 时间需要包含时区。": "GPS time must include a time zone.",
  "海拔必须是有限数值。": "Altitude must be a finite number.",
  "纬度必须在 ±90° 以内，经度必须在 ±180° 以内。": "Latitude must be within ±90° and longitude within ±180°.",
  "请指定有效的经纬度。": "Enter a valid latitude and longitude.",
  "分析结果已失效，请重新分析。": "These results are out of date. Analyze again.",
  "所选图片未匹配到坐标。": "No matching location found for this photo.",
  "这张图片目前没有可校准的坐标。": "This photo has no coordinates to adjust.",

  // Changes and verification
  "请先选择有效的匹配结果。": "Select a valid match first.",
  "请先选择要写入的图片。": "Select the photos to update first.",
  "图片已写入，请重新分析后再修改。": "This photo has been updated. Analyze again before making further changes.",
  "同一张图片不能重复写入。": "The same photo cannot be updated twice.",
  "备份选项无效。": "Invalid backup option.",
  "照片中没有可清除的定位信息。": "This photo has no location data to remove.",
  "无法核对照片版本，请重新读取。": "Cannot verify the photo version. Reload the photo.",
  "无法回读照片进行校验，原图未替换。": "Cannot read the photo back for verification. The original is unchanged.",
  "无法校验照片，原图未替换。": "Cannot verify the photo. The original is unchanged.",
  "图像数据或拍摄信息校验未通过，原图未替换。": "Image data or capture metadata failed verification. The original is unchanged.",
  "无法校验此格式的图像数据。请启用备份后重试。": "Cannot verify image data in this format. Enable backups and try again.",
  "没有检测到可清除的定位信息，原图未替换。": "No location data found to remove. The original is unchanged.",
  "定位信息未能完全清除，原图未替换。": "Some location data could not be removed. The original is unchanged.",
  "写入后 GPS 校验未通过，原图未替换。": "GPS verification failed after writing. The original is unchanged.",

  // Native hosts, settings and ExifTool
  "设置内容无效。": "Invalid settings.",
  "找不到本机设置目录。": "Cannot find the local settings folder.",
  "无法保存设置，请检查目录权限和可用空间。": "Cannot save settings. Check folder permissions and free disk space.",
  "读取设置不需要参数。": "Reading settings takes no arguments.",
  "仅允许内置页面访问本机文件。": "Only the built-in page can access local files.",
  "无效的页面请求。": "Invalid page request.",
  "无法编码请求。": "Cannot encode the request.",
  "无法读取处理结果。": "Cannot read the result.",
  "请求格式不正确。": "Invalid request format.",
  "请求参数无效，请检查时间和坐标。": "Invalid request. Check times and coordinates.",
  "未知的操作。": "Unknown action.",
  "未知操作。": "Unknown action.",
  "正在处理，请稍候。": "Processing. Please wait.",
  "无法完成操作，请检查文件和设置。": "The operation failed. Check the files and settings.",
  "文件操作失败，请检查所选文件和读写权限。": "Check the selected files and their read and write permissions.",
  "操作失败，请检查文件和读写权限。": "The operation failed. Check the files and their read and write permissions.",
  "请先安装 Microsoft Edge WebView2 运行时，再打开 PicLocate。": "Install the Microsoft Edge WebView2 Runtime before opening PicLocate.",
  "找到项目内 ExifTool，但系统没有 Perl 解释器。": "The bundled ExifTool requires Perl. Install Perl to continue.",
  "没有找到 ExifTool。请安装 ExifTool，或设置 LOCATE_EXIFTOOL。": "ExifTool not found. Install ExifTool or set LOCATE_EXIFTOOL.",
  "ExifTool 无法启动。": "Cannot start ExifTool.",
  "ExifTool 未能读取所选图片。": "ExifTool could not read the selected photos.",
  "ExifTool 返回的元数据格式错误。": "ExifTool returned invalid metadata.",
  "ExifTool 返回的元数据缺少文件名。": "ExifTool returned metadata without a filename.",
};

// DesktopSession._diagnostic may remove everything after a title to hide a
// local path. When details are present, keep filenames and system errors intact.
const backendTitles = {
  "无法识别时间格式": "Unrecognized timestamp",
  "无效的 EXIF 时区偏移": "Invalid EXIF time zone offset",
  "原图已变更，请重新分析": "The original photo changed. Analyze again",
  "备份路径不可用，请检查": "Check the backup path",
  "LOCATE_EXIFTOOL 指定的文件不存在": "The file specified by LOCATE_EXIFTOOL does not exist",
  "ExifTool 执行失败": "ExifTool failed",
  "ExifTool 返回了无效 JSON": "ExifTool returned invalid JSON",
  "ExifTool 未能更新": "ExifTool could not update the photo",
  "图片不存在": "Photo not found",
  "图片不可写": "Cannot write to the photo",
  "GPX 文件不存在": "GPX file not found",
  "无法读取 GPX 文件": "Cannot read the GPX file",
  "GPX XML 无法解析": "Cannot parse the GPX XML",
};

const backendTemplates = [
  [/^使用距离照片时间最近的轨迹点，相差 (\d+(?:\.\d+)?) 秒$/, "The nearest track point is $1 s from the capture time."],
  [/^在相邻轨迹点之间按时间插值；轨迹点间隔 (\d+(?:\.\d+)?) 秒$/, "Interpolated by time between track points $1 s apart."],
  [/^找不到相机时区 (.+)，请检查时区名称和系统时区数据。$/s, "Unknown camera time zone $1. Check its name and the system time zone data."],
  [/^CSV 文件 (.+) 中有重复的 (timestamp|longitude|latitude|altitude|deleted) 列。$/s, "The CSV file “$1” has duplicate $2 columns."],
  [/^CSV 文件 (.+) 需要 timestamp、longitude、latitude 三列。$/s, "The CSV file “$1” needs timestamp, longitude and latitude columns."],
  [/^无法读取 (.+)，请将 CSV 另存为 UTF-8 编码。$/s, "Cannot read “$1”. Save the CSV file as UTF-8."],
  [/^CSV 文件 (.+) 格式错误，请检查分隔符和引号。$/s, "Invalid CSV format in “$1”. Check the delimiters and quotation marks."],
  [/^无法读取 CSV 文件 (.+)，请检查路径及权限。$/s, "Cannot read the CSV file “$1”. Check its path and permissions."],
  [/^不支持的轨迹文件 (.+)，请选择 GPX 或 CSV。$/s, "Unsupported track file “$1”. Select a GPX or CSV file."],
  [/^无法完整复制图片 (.+)$/s, "Cannot make a complete copy of $1"],
  [/^无法保存图片 (.+)$/s, "Cannot save $1"],
  [/^无法启动 PicLocate 窗口（(\d+)）。$/, "Cannot open the PicLocate window (code $1)."],
];

function localizeMessage(text) {
  if (!text || typeof text !== "string" || document.documentElement.lang !== "en") return text;
  const exact = backendEnglish[text];
  if (typeof exact === "string") return exact;

  const match = /^(精确|插值|最近点) \/ 可信度(高|中|低)$/.exec(text);
  if (match) return backendEnglish[match[1]] + " · " + backendEnglish[match[2]] + " confidence";

  const separator = text.indexOf("：");
  const title = backendTitles[separator < 0 ? text : text.slice(0, separator)];
  if (typeof title === "string") return title + (separator < 0 ? "." : " — " + text.slice(separator + 1));

  for (const [pattern, replacement] of backendTemplates) {
    if (pattern.test(text)) return text.replace(pattern, replacement);
  }
  return text;
}
