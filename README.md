# XBT PhotoApp

> 轻量级科研图片编辑工具 — 支持透视变形、裁剪、调色、缩放

A lightweight image editor designed for daily scientific research use, with perspective transform (warp), crop, color adjustment, and resize capabilities.

---

## ✨ 功能 Features

| 功能 | 快捷键 | 说明 |
|------|--------|------|
| 打开图片 | `Ctrl+O` | 支持 JPG / PNG / BMP / TIFF / WEBP |
| 保存 | `Ctrl+S` | 覆盖原文件 |
| 另存为 | `Ctrl+Shift+S` | 导出为其他格式 |
| 裁剪 | `Ctrl+R` | 鼠标框选区域裁剪 |
| 调整大小 | `Ctrl+T` | 支持锁定宽高比 |
| 亮度/对比度 | — | 实时预览滑块 |
| 饱和度 | — | 实时预览滑块 |
| 锐度（锐化） | — | 实时预览滑块 |
| 旋转 90° | — | 顺时针 / 逆时针 |
| 翻转 | — | 水平 / 垂直镜像 |
| **透视变形** | **`Ctrl+P`** | 🔑 四角拖拽，矫正透视畸变 |
| 撤销 | `Ctrl+Z` | 最多 30 步 |

## 🎬 透视变形演示 Perspective Transform

```
1. 打开图片 → Ctrl+P 进入透视模式
2. 拖动四个红色角点到目标位置
3. 再次按 Ctrl+P → 变换自动应用
```

非常适合矫正拍摄角度不正的文档、白板、实验样品、建筑照片等。

## 🖥️ 界面截图 Screenshot

```
┌──────────────────────────────────────────────┐
│  XBT PhotoApp - example.jpg          [_][□][×] │
├────────┬─────────────────────────────────────┤
│ 文件   │ 编辑  调整  帮助                     │
├────────┼─────────────────────────────────────┤
│        │                                     │
│ 缩略图  │        画布区域                      │
│        │    (支持缩放 + 平移 + 透视拖拽)        │
│        │                                     │
├────────┤                                     │
│ 图片信息 │                                     │
│ 快捷按钮 │                                     │
│        │                                     │
├────────┴─────────────────────────────────────┤
│ 缩放: [═══════╬══] 100%    状态栏              │
└──────────────────────────────────────────────┘
```

## 📦 依赖 Dependencies

- **Python** ≥ 3.8
- **Pillow** — 图片处理
- **NumPy** — 透视变换矩阵计算

```bash
pip install Pillow numpy
```

> Tkinter 通常随 Python 一起安装，无需额外安装。

## 🚀 快速开始 Quick Start

### Windows

直接双击桌面上的 **XBT PhotoApp** 快捷方式，或：

```bash
cd D:\xbt_photoapp
python main.py
```

### macOS / Linux

```bash
pip install Pillow numpy
python main.py
```

## 📂 项目结构

```
xbt_photoapp/
├── main.py          # 主程序
├── run.bat          # Windows 启动脚本
└── README.md        # 本文件
```

## 🛠️ 技术栈 Tech Stack

| 组件 | 用途 |
|------|------|
| `tkinter` | GUI 界面 |
| `Pillow (PIL)` | 图像读取、处理、保存 |
| `NumPy` | 透视变换矩阵求解 (`numpy.linalg.solve`) |
| `Image.Transform.PERSPECTIVE` | PIL 内置透视变换 |

## 📋 快捷键汇总

| 快捷键 | 功能 |
|--------|------|
| `Ctrl+O` | 打开图片 |
| `Ctrl+S` | 保存 |
| `Ctrl+Shift+S` | 另存为 |
| `Ctrl+Z` | 撤销 |
| `Ctrl+P` | 透视变形（切换） |
| `Ctrl+R` | 裁剪 |
| `Ctrl+T` | 调整大小 |
| `Ctrl+Q` | 退出 |
| 滚轮 | 缩放 |
| 拖拽 | 平移 |

## 💡 使用场景

- 🔬 矫正显微镜/实验拍摄的倾斜照片
- 📄 矫正拍摄角度不正的文档/白板
- 🏛️ 矫正建筑照片的透视畸变
- 📊 科研论文配图的快速调整和标注预处理
- ✂️ 日常图片裁剪、调色、缩放

## 📄 License

MIT License — 自由使用、修改、分发。

## 🙏 致谢

Built with Python, Pillow, NumPy, and Tkinter.
