# ⚡ Performance Center

一个轻量的 Windows 性能监控 + 电源模式切换面板。深色霓虹界面，实时显示 CPU 封装温度、每核温度、频率与功耗，并支持四种电源模式一键切换。

<p align="center">
  <img src="assets/screenshot.png" width="440" alt="Performance Center 界面截图">
</p>

<p align="center">
  <i>深色界面 · 渐变温度环 · 四核独立监控 · 一键切换电源模式</i>
</p>

> 为 ThinkPad X13 Gen 1（i5-10210U）开发，理论上兼容所有 Windows 10/11 机器。

---

## ✨ 特性

| 功能 | 说明 |
|---|---|
| **渐变温度环** | 封装温度以 72 段圆弧展示，颜色随温度从青 → 绿 → 黄 → 橙 → 红渐变 |
| **每核温度** | 4 个核心独立显示当前温度与负载，横向条随温度变色 |
| **实时指标** | CPU 频率、封装功耗、历史峰值 |
| **电源模式切换** | 性能 / 平衡 / 清凉 / 省电，一键调用 `powercfg` 切换电源方案与最大处理器状态 |
| **平滑动画** | 数值指数插值，60 ms 一帧，避免跳变 |
| **零第三方依赖** | 纯 Python 标准库 + tkinter，exe 仅 ~9 MB |

<p align="center">
  <img src="assets/detail.png" width="440" alt="温度环与四核监控特写">
</p>

<p align="center">
  <i>温度环按 TjMax 比例着色；四核各自显示当前温度与负载</i>
</p>

---

## 📋 环境要求

- **Windows 10 / 11**
- **Python 3.10+**（仅用标准库，无需 pip install）
- **[Core Temp](https://www.alcpu.com/CoreTemp/)**：作为传感器数据源，**必须以管理员身份运行**
- **管理员权限**：切换电源模式需要（exe 启动时会请求 UAC）

---

## 🚀 快速开始

### 方式一：直接用 exe

```text
双击 PerformanceCenter.exe → 允许 UAC → 完成
```

> exe 需自行构建（见下），或从 Release 下载。

### 方式二：用 Python 运行

```powershell
# 1. 先启动 Core Temp（右键 → 以管理员身份运行）
# 2. 再启动本程序
python performance_center.py
```

程序会自动找到 Core Temp 窗口并读取其传感器面板的数据。

---

## 🛠 构建 exe

需要先安装 PyInstaller：

```powershell
pip install pyinstaller
```

然后双击 **`build.bat`**，或手动执行：

```powershell
pyinstaller --noconfirm --onefile --windowed --uac-admin ^
  --icon assets\icon.ico ^
  --name "PerformanceCenter" performance_center.py
```

产物在 `dist\PerformanceCenter.exe`。

| 参数 | 作用 |
|---|---|
| `--onefile` | 打包成单个 exe |
| `--windowed` | 不显示控制台窗口 |
| `--uac-admin` | 内置 UAC 清单，启动时请求管理员权限 |

---

## ⚙️ 工作原理

### 1. 读取温度：枚举 Core Temp 的窗口控件

Core Temp 把每个传感器渲染成标准 Win32 静态文本控件。本项目通过 `EnumWindows` + `EnumChildWindows` + `GetWindowTextW` 读取这些文本，再用正则解析出数值：

```python
# 伪代码
for text in child_texts(core_temp_hwnd):
    if text == "主频:":      freq  = next_text
    if text == "功率:":      power = parse(next_text)
    if text.startswith("核心 #0:"):
        cur, lo, hi, avg, load = next_5_texts
```

**优点**：零依赖、无需驱动。
**缺点**：Core Temp 修改界面布局就会失效（见「已知限制」）。

### 2. 切换电源模式：调用 powercfg

```powershell
powercfg /setactive SCHEME_MIN                                                  # 切电源方案
powercfg /setacvalueindex SCHEME_CURRENT SUB_PROCESSOR PROCTHROTTLEMAX 99        # 限制最大处理器状态
powercfg /setactive SCHEME_CURRENT                                               # 生效
```

四种模式：

| 模式 | 电源方案 | 最大处理器状态 | 效果 |
|---|---|---|---|
| 性能 | 高性能 | 100% | 满血睿频 |
| 平衡 | 平衡 | 100% | 系统默认策略 |
| 清凉 | 平衡 | **99%** | 关闭睿频，温度通常降 10~20°C |
| 省电 | 节能 | 80% | 大幅限制功耗 |

---

## ⚠️ 已知限制

1. **强依赖 Core Temp 的界面文本**
   Core Temp 若更改 UI 布局或语言，解析会失效。更稳健的做法是读取 LibreHardwareMonitor 的共享内存或直接访问 MSR（需要驱动）。
2. **Core Temp 的 CPU 代号可能有误**
   实测 Core Temp 1.21 会把 10 代 Comet Lake-U（如 i5-10210U）标为 "Whiskey Lake-U"，本项目已按型号做纠正。
3. **温度精度受限于 Core Temp 的刷新间隔**（默认 1 秒）
4. **仅测试了 Intel 平台**，AMD 的 Core Temp 输出格式未验证

---

## 📁 项目结构

```
PerformanceCenter/
├── performance_center.py   # 主程序（约 600 行）
├── build.bat               # 一键打包脚本
├── assets/
│   ├── icon.ico            # 红底白 P 图标（7 种尺寸）
│   └── screenshot.png      # 界面截图
├── .gitignore
├── LICENSE                 # MIT
└── README.md
```

---

## 🤝 贡献

欢迎提 Issue / PR，尤其是：

- 适配 AMD 平台
- 替换数据源为 LibreHardwareMonitor / OpenHardwareMonitor 共享内存
- 增加托盘图标、开机自启、历史曲线

---

## 📄 License

[MIT](LICENSE)
