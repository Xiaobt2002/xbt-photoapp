#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
XBT PhotoApp — 轻量级科研图片编辑工具
功能：图像编辑、透视变形、裁剪、调色、缩放等
"""

import os
import sys
import tkinter as tk
from tkinter import filedialog, ttk, messagebox, simpledialog
from PIL import Image, ImageTk, ImageEnhance, ImageFilter, ImageOps
import numpy as np

# ─── 应用常量 ────────────────────────────────────────────
APP_NAME = "XBT PhotoApp"
APP_VERSION = "1.0"
THUMBNAIL_SIZE = (240, 180)  # 缩略图尺寸
DEFAULT_WIDTH = 1100
DEFAULT_HEIGHT = 700
CORNER_SIZE = 12  # 透视角点控制柄大小


# ─── 主应用类 ─────────────────────────────────────────────
class PhotoEditorApp:
    def __init__(self, root):
        self.root = root
        self.root.title(f"{APP_NAME} v{APP_VERSION}")
        self.root.geometry(f"{DEFAULT_WIDTH}x{DEFAULT_HEIGHT}")
        self.root.minsize(800, 500)

        # 状态变量
        self.image_path = None
        self.original_image = None   # 原始 PIL Image
        self.display_image = None    # 当前显示的 PIL Image
        self.tk_image = None         # Tkinter PhotoImage
        self.history = []            # 撤销历史 [(image, action_name)]
        self.max_history = 30

        # 透视模式
        self.perspective_mode = False
        self.persp_corners = [(0,0),(0,0),(0,0),(0,0)]  # src corners
        self.persp_handles = []       # canvas oval IDs
        self.persp_drag_idx = -1      # 正在拖动的角点索引
        self.persp_lines = []         # 边框线条
        self.persp_source_corners = None

        # 缩放
        self.zoom_level = 1.0
        self.pan_offset = [0, 0]
        self.pan_start = None

        # 构建界面
        self._build_ui()
        self._bind_shortcuts()

    # ── UI 构建 ──────────────────────────────────────────

    def _build_ui(self):
        # 顶部菜单
        menubar = tk.Menu(self.root)
        self.root.config(menu=menubar)

        file_menu = tk.Menu(menubar, tearoff=0)
        file_menu.add_command(label="打开图片...", command=self.open_image, accelerator="Ctrl+O")
        file_menu.add_command(label="保存", command=self.save_image, accelerator="Ctrl+S")
        file_menu.add_command(label="另存为...", command=self.save_as, accelerator="Ctrl+Shift+S")
        file_menu.add_separator()
        file_menu.add_command(label="退出", command=self.root.quit, accelerator="Ctrl+Q")
        menubar.add_cascade(label="文件", menu=file_menu)

        edit_menu = tk.Menu(menubar, tearoff=0)
        edit_menu.add_command(label="撤销", command=self.undo, accelerator="Ctrl+Z")
        edit_menu.add_separator()
        edit_menu.add_command(label="裁剪", command=self._start_crop, accelerator="Ctrl+R")
        edit_menu.add_command(label="调整大小...", command=self._resize_dialog, accelerator="Ctrl+T")
        edit_menu.add_command(label="透视变形", command=self.toggle_perspective, accelerator="Ctrl+P")
        menubar.add_cascade(label="编辑", menu=edit_menu)

        adjust_menu = tk.Menu(menubar, tearoff=0)
        adjust_menu.add_command(label="亮度/对比度...", command=lambda: self._adjust_dialog("brightness"))
        adjust_menu.add_command(label="饱和度...", command=lambda: self._adjust_dialog("saturation"))
        adjust_menu.add_command(label="锐度...", command=lambda: self._adjust_dialog("sharpness"))
        adjust_menu.add_command(label="旋转 90° 顺时针", command=lambda: self._rotate(90))
        adjust_menu.add_command(label="旋转 90° 逆时针", command=lambda: self._rotate(-90))
        adjust_menu.add_command(label="水平翻转", command=lambda: self._flip("h"))
        adjust_menu.add_command(label="垂直翻转", command=lambda: self._flip("v"))
        menubar.add_cascade(label="调整", menu=adjust_menu)

        help_menu = tk.Menu(menubar, tearoff=0)
        help_menu.add_command(label="关于", command=self._show_about)
        menubar.add_cascade(label="帮助", menu=help_menu)

        # 主区域：左侧缩略图 + 右侧画布
        main = ttk.Frame(self.root)
        main.pack(fill=tk.BOTH, expand=True)

        # 左侧面板
        left_panel = ttk.Frame(main, width=220)
        left_panel.pack(side=tk.LEFT, fill=tk.Y, padx=(5,0), pady=5)
        left_panel.pack_propagate(False)

        # 缩略图标签
        ttk.Label(left_panel, text="缩略图", font=("", 10, "bold")).pack(pady=(5,2))

        self.thumb_label = ttk.Label(left_panel, relief=tk.SUNKEN, anchor=tk.CENTER)
        self.thumb_label.pack(pady=5)

        # 信息面板
        info_frame = ttk.LabelFrame(left_panel, text="图片信息", padding=5)
        info_frame.pack(fill=tk.X, padx=5, pady=5)
        self.info_var = tk.StringVar(value="无图片")
        ttk.Label(info_frame, textvariable=self.info_var, justify=tk.LEFT,
                  wraplength=190).pack(anchor=tk.W)

        # 功能按钮
        btn_frame = ttk.LabelFrame(left_panel, text="快捷操作", padding=5)
        btn_frame.pack(fill=tk.X, padx=5, pady=5)

        btn_cfg = [
            ("打开图片", self.open_image),
            ("裁剪", self._start_crop),
            ("调整大小", self._resize_dialog),
            ("透视变形", self.toggle_perspective),
            ("亮度/对比度", lambda: self._adjust_dialog("brightness")),
            ("饱和度", lambda: self._adjust_dialog("saturation")),
            ("锐度", lambda: self._adjust_dialog("sharpness")),
            ("撤销 Ctrl+Z", self.undo),
        ]
        for text, cmd in btn_cfg:
            ttk.Button(btn_frame, text=text, command=cmd).pack(
                fill=tk.X, pady=1)

        # 状态栏
        self.status = tk.StringVar(value="就绪 — 按 Ctrl+O 打开图片")
        status_bar = ttk.Label(self.root, textvariable=self.status,
                                relief=tk.SUNKEN, anchor=tk.W)
        status_bar.pack(side=tk.BOTTOM, fill=tk.X)

        # 右侧画布区域
        canvas_frame = ttk.Frame(main)
        canvas_frame.pack(side=tk.LEFT, fill=tk.BOTH, expand=True, padx=5, pady=5)

        # 滚动画布
        self.canvas = tk.Canvas(canvas_frame, bg="#E0E0E0",
                                 highlightthickness=0, cursor="crosshair")
        self.canvas.pack(fill=tk.BOTH, expand=True)

        # 缩放滑条
        zoom_frame = ttk.Frame(canvas_frame)
        zoom_frame.pack(side=tk.BOTTOM, fill=tk.X, pady=2)
        ttk.Label(zoom_frame, text="缩放:").pack(side=tk.LEFT, padx=(5,0))
        self.zoom_bar = ttk.Scale(zoom_frame, from_=0.1, to=4.0, value=1.0,
                                   orient=tk.HORIZONTAL,
                                   command=self._on_zoom_slider)
        self.zoom_bar.pack(side=tk.LEFT, fill=tk.X, expand=True, padx=5)
        self.zoom_label = ttk.Label(zoom_frame, text="100%", width=6)
        self.zoom_label.pack(side=tk.LEFT, padx=(0,5))

        # 画布事件绑定
        self.canvas.bind("<Configure>", self._on_canvas_resize)
        self.canvas.bind("<ButtonPress-1>", self._on_mouse_down)
        self.canvas.bind("<B1-Motion>", self._on_mouse_drag)
        self.canvas.bind("<ButtonRelease-1>", self._on_mouse_up)
        self.canvas.bind("<MouseWheel>", self._on_mouse_wheel)

    # ── 快捷键 ──────────────────────────────────────────

    def _bind_shortcuts(self):
        self.root.bind("<Control-o>", lambda e: self.open_image())
        self.root.bind("<Control-s>", lambda e: self.save_image())
        self.root.bind("<Control-Shift-S>", lambda e: self.save_as())
        self.root.bind("<Control-z>", lambda e: self.undo())
        self.root.bind("<Control-p>", lambda e: self.toggle_perspective())
        self.root.bind("<Control-r>", lambda e: self._start_crop())
        self.root.bind("<Control-t>", lambda e: self._resize_dialog())
        self.root.bind("<Control-q>", lambda e: self.root.quit())

    # ── 文件操作 ────────────────────────────────────────

    def open_image(self, path=None):
        if not path:
            path = filedialog.askopenfilename(
                title="打开图片",
                filetypes=[("图片文件", "*.jpg *.jpeg *.png *.bmp *.tiff *.tif *.webp"),
                           ("所有文件", "*.*")])
        if not path:
            return

        try:
            self.image_path = path
            self.original_image = Image.open(path).convert("RGB")
            self._reset_display()
            self._update_info()
            self.status.set(f"已打开: {os.path.basename(path)}")
            self.history.clear()
            self.root.title(f"{APP_NAME} - {os.path.basename(path)}")
        except Exception as e:
            messagebox.showerror("打开失败", f"无法打开图片:\n{e}")

    def save_image(self):
        if self.original_image is None:
            return
        if self.image_path:
            try:
                self.original_image.save(self.image_path)
                self.status.set("已保存")
            except Exception as e:
                messagebox.showerror("保存失败", str(e))
        else:
            self.save_as()

    def save_as(self):
        if self.original_image is None:
            return
        path = filedialog.asksaveasfilename(
            title="另存为",
            defaultextension=".png",
            filetypes=[("PNG", "*.png"), ("JPEG", "*.jpg"),
                       ("BMP", "*.bmp"), ("TIFF", "*.tiff *.tif"),
                       ("所有文件", "*.*")])
        if path:
            try:
                self.original_image.save(path)
                self.image_path = path
                self.status.set(f"已保存: {os.path.basename(path)}")
                self.root.title(f"{APP_NAME} - {os.path.basename(path)}")
            except Exception as e:
                messagebox.showerror("保存失败", str(e))

    # ── 编辑操作 ────────────────────────────────────────

    def _push_history(self, action="编辑"):
        """保存当前状态到撤销栈"""
        if self.original_image:
            self.history.append((self.original_image.copy(), action))
            if len(self.history) > self.max_history:
                self.history.pop(0)

    def undo(self):
        if not self.history:
            messagebox.showinfo("撤销", "没有可撤销的操作")
            return
        img, action = self.history.pop()
        self.original_image = img
        self._reset_display()
        self._update_info()
        self.status.set(f"已撤销: {action}")

    # ── 裁剪 ──────────────────────────────────────────

    def _start_crop(self):
        if self.original_image is None:
            return
        CropDialog(self.root, self.original_image, self._apply_crop)

    def _apply_crop(self, box):
        if self.original_image is None:
            return
        self._push_history("裁剪")
        self.original_image = self.original_image.crop(box)
        self._reset_display()
        self._update_info()
        self.status.set("裁剪完成")

    # ── 调整大小 ──────────────────────────────────────

    def _resize_dialog(self):
        if self.original_image is None:
            return
        w, h = self.original_image.size
        ResizeDialog(self.root, w, h, self._apply_resize)

    def _apply_resize(self, new_w, new_h):
        self._push_history("调整大小")
        self.original_image = self.original_image.resize(
            (new_w, new_h), Image.Resampling.LANCZOS)
        self._reset_display()
        self._update_info()
        self.status.set(f"已调整为 {new_w}x{new_h}")

    # ── 调整亮度/对比度/饱和度/锐度 ───────────────────

    def _adjust_dialog(self, mode):
        if self.original_image is None:
            return
        AdjustDialog(self.root, mode, self.original_image, self._apply_adjust)

    def _apply_adjust(self, mode, value):
        self._push_history(f"{mode}调整")
        if mode == "brightness":
            enhancer = ImageEnhance.Brightness(self.original_image)
        elif mode == "contrast":
            enhancer = ImageEnhance.Contrast(self.original_image)
        elif mode == "saturation":
            enhancer = ImageEnhance.Color(self.original_image)
        elif mode == "sharpness":
            enhancer = ImageEnhance.Sharpness(self.original_image)
        else:
            return
        self.original_image = enhancer.enhance(value)
        self._reset_display()
        self.status.set(f"已调整{mode}: {value:.1f}x")

    # ── 旋转 / 翻转 ──────────────────────────────────

    def _rotate(self, angle):
        if self.original_image is None:
            return
        self._push_history(f"旋转{angle}°")
        self.original_image = self.original_image.rotate(
            -angle, expand=True, resample=Image.Resampling.BICUBIC)
        self._reset_display()
        self._update_info()
        self.status.set(f"已旋转 {angle}°")

    def _flip(self, direction):
        if self.original_image is None:
            return
        self._push_history("翻转")
        if direction == "h":
            self.original_image = ImageOps.mirror(self.original_image)
            self.status.set("已水平翻转")
        else:
            self.original_image = ImageOps.flip(self.original_image)
            self.status.set("已垂直翻转")
        self._reset_display()

    # ── 透视变形 ──────────────────────────────────────

    def toggle_perspective(self):
        if self.original_image is None:
            return
        if self.perspective_mode:
            # 退出透视模式 → 应用变换
            self._exit_perspective_mode(apply=True)
        else:
            # 进入透视模式
            self._enter_perspective_mode()

    def _enter_perspective_mode(self):
        self.perspective_mode = True
        w, h = self.original_image.size
        margin = min(w, h) * 0.05
        # 初始四个角点
        self.persp_corners = [
            [margin, margin],           # 左上
            [w - margin, margin],      # 右上
            [w - margin, h - margin], # 右下
            [margin, h - margin],     # 左下
        ]
        self.persp_source_corners = [(0,0), (w,0), (w,h), (0,h)]
        self._draw_perspective_handles()
        self.status.set("透视模式: 拖动四个角点来调整透视 → 按 Ctrl+P 应用")
        self.canvas.config(cursor="fleur")
        self.pan_start = None

    def _exit_perspective_mode(self, apply=True):
        if not self.perspective_mode:
            return
        self.perspective_mode = False
        self._clear_perspective_handles()
        self.canvas.config(cursor="crosshair")

        if apply and self.original_image:
            self._apply_perspective_transform()

    def _apply_perspective_transform(self):
        if self.original_image is None:
            return

        self._push_history("透视变形")

        # 从 canvas 坐标还原到图片坐标
        w_orig, h_orig = self.original_image.size
        z = self.zoom_level
        ox, oy = self.pan_offset

        src_corners = []
        for px, py in self.persp_corners:
            ix = (px - ox) / z
            iy = (py - oy) / z
            src_corners.append((ix, iy))

        dst_corners = self.persp_source_corners

        # 用 PIL 的 PERSPECTIVE 变换
        coeffs = self._find_coeffs(dst_corners, src_corners)
        if coeffs is None:
            messagebox.showerror("透视错误", "无法计算透视变换矩阵")
            return

        try:
            self.original_image = self.original_image.transform(
                (w_orig, h_orig),
                Image.Transform.PERSPECTIVE,
                coeffs,
                Image.Resampling.BICUBIC,
                fillcolor=(255, 255, 255))
            self._reset_display()
            self._update_info()
            self.status.set("透视变形已应用")
        except Exception as e:
            messagebox.showerror("透视失败", str(e))

    def _draw_perspective_handles(self):
        self._clear_perspective_handles()
        z = self.zoom_level
        ox, oy = self.pan_offset
        color = "#FF4444"

        # 绘制边框
        pts = []
        for px, py in self.persp_corners:
            pts.extend([px + ox, py + oy])  # 已经是 canvas 坐标
        if len(pts) == 8:
            pts_flat = pts.copy()
            pts_flat.extend(pts[:2])  # 闭合
            self.persp_lines.append(
                self.canvas.create_line(*pts_flat, fill=color, width=2, dash=(8,4)))

        # 绘制角点控制柄
        for i, (px, py) in enumerate(self.persp_corners):
            r = CORNER_SIZE // 2
            handle = self.canvas.create_oval(
                px - r, py - r, px + r, py + r,
                fill=color, outline="white", width=2,
                tags=(f"persp_{i}",))
            self.persp_handles.append(handle)

    def _clear_perspective_handles(self):
        for h in self.persp_handles:
            self.canvas.delete(h)
        for l in self.persp_lines:
            self.canvas.delete(l)
        self.persp_handles.clear()
        self.persp_lines.clear()

    @staticmethod
    def _find_coeffs(pa, pb):
        """计算透视变换的 8 个系数"""
        matrix = []
        for p1, p2 in zip(pa, pb):
            matrix.append([p1[0], p1[1], 1, 0, 0, 0,
                           -p2[0]*p1[0], -p2[0]*p1[1]])
            matrix.append([0, 0, 0, p1[0], p1[1], 1,
                           -p2[1]*p1[0], -p2[1]*p1[1]])
        A = np.array(matrix, dtype=float)
        B = np.array([p[0] for p in pb] + [p[1] for p in pb], dtype=float)
        try:
            res = np.linalg.solve(A, B)
        except np.linalg.LinAlgError:
            return None
        return res.tolist()

    # ── 鼠标事件 ──────────────────────────────────────

    def _on_mouse_down(self, event):
        if self.perspective_mode and self.persp_corners:
            # 检查是否点中角点
            for i, (px, py) in enumerate(self.persp_corners):
                if abs(event.x - px) < CORNER_SIZE and abs(event.y - py) < CORNER_SIZE:
                    self.persp_drag_idx = i
                    return
            self.persp_drag_idx = -1
            # 非角点 → 可能开始平移
            self.pan_start = (event.x, event.y)
        else:
            self.pan_start = (event.x, event.y)

    def _on_mouse_drag(self, event):
        if self.perspective_mode and self.persp_drag_idx >= 0:
            # 拖动角点
            self.persp_corners[self.persp_drag_idx] = [event.x, event.y]
            self._draw_perspective_handles()
            self.status.set(f"透视模式: 角点{self.persp_drag_idx+1} → ({event.x},{event.y}) | 按 Ctrl+P 应用")
        elif self.pan_start and self.perspective_mode:
            # 平移
            dx = event.x - self.pan_start[0]
            dy = event.y - self.pan_start[1]
            self.pan_offset[0] += dx
            self.pan_offset[1] += dy
            self.pan_start = (event.x, event.y)
            self._redraw_canvas()
        elif self.pan_start and self.original_image:
            # 普通平移
            dx = event.x - self.pan_start[0]
            dy = event.y - self.pan_start[1]
            self.pan_offset[0] += dx
            self.pan_offset[1] += dy
            self.pan_start = (event.x, event.y)
            self._redraw_canvas()

    def _on_mouse_up(self, event):
        self.persp_drag_idx = -1
        self.pan_start = None

    def _on_mouse_wheel(self, event):
        # 滚轮缩放
        factor = 1.1 if event.delta > 0 else 0.9
        self.zoom_level = max(0.1, min(4.0, self.zoom_level * factor))
        self.zoom_bar.set(self.zoom_level)
        self.zoom_label.config(text=f"{int(self.zoom_level*100)}%")
        self._redraw_canvas()

    def _on_zoom_slider(self, val):
        self.zoom_level = float(val)
        self.zoom_label.config(text=f"{int(self.zoom_level*100)}%")
        self._redraw_canvas()

    def _on_canvas_resize(self, event):
        self._redraw_canvas()

    # ── 画布渲染 ────────────────────────────────────────

    def _reset_display(self):
        """重置缩放和平移到初始状态"""
        self.zoom_level = 1.0
        self.pan_offset = [0, 0]
        self.zoom_bar.set(1.0)
        self.zoom_label.config(text="100%")
        self._update_display()
        self._update_thumb()

    def _redraw_canvas(self):
        """重新渲染画布"""
        if self.perspective_mode:
            self._update_display()
            self._draw_perspective_handles()
        else:
            self._update_display()

    def _update_display(self):
        """更新画布显示"""
        self.canvas.delete("all")
        self.persp_handles.clear()
        self.persp_lines.clear()

        if self.original_image is None:
            return

        w_c, h_c = self.canvas.winfo_width(), self.canvas.winfo_height()
        if w_c <= 1 or h_c <= 1:
            return

        z = self.zoom_level
        ox, oy = self.pan_offset
        w_i, h_i = self.original_image.size

        # 缩放后的尺寸
        w_disp = int(w_i * z)
        h_disp = int(h_i * z)

        if w_disp > 4000 or h_disp > 4000:
            z_reduced = min(4000/w_i, 4000/h_i)
            self.zoom_level = z_reduced
            self.zoom_bar.set(z_reduced)
            self.zoom_label.config(text=f"{int(z_reduced*100)}%")
            w_disp = int(w_i * z_reduced)
            h_disp = int(h_i * z_reduced)
            z = z_reduced

        # 重采样
        if w_disp < w_i * 0.5:
            img_resized = self.original_image.resize((w_disp, h_disp), Image.Resampling.NEAREST)
        else:
            img_resized = self.original_image.resize((w_disp, h_disp), Image.Resampling.LANCZOS)

        self.tk_image = ImageTk.PhotoImage(img_resized)
        self.canvas.create_image(ox, oy, anchor=tk.NW,
                                  image=self.tk_image, tags=("main_img",))

        if self.perspective_mode and self.persp_corners:
            self._draw_perspective_handles()

    def _update_thumb(self):
        """更新左侧缩略图"""
        if self.original_image is None:
            self.thumb_label.config(image="", text="无图片")
            return
        thumb = self.original_image.copy()
        thumb.thumbnail(THUMBNAIL_SIZE, Image.Resampling.LANCZOS)
        self._thumb_tk = ImageTk.PhotoImage(thumb)
        self.thumb_label.config(image=self._thumb_tk, text="")

    def _update_info(self):
        if self.original_image is None:
            self.info_var.set("无图片")
            return
        w, h = self.original_image.size
        size_kb = 0
        if self.image_path and os.path.exists(self.image_path):
            size_kb = os.path.getsize(self.image_path) / 1024
        self.info_var.set(
            f"尺寸: {w} x {h} 像素\n"
            f"比例: {w/h:.2f}\n"
            f"文件: {os.path.basename(self.image_path or '未保存')}\n"
            f"大小: {size_kb:.1f} KB"
        )

    # ── 调整亮度/对比度/饱和度弹窗 ───────────────────

    def _adjust_dialog_v2(self, mode):
        """直接在侧边栏展示滑块"""
        pass  # 使用弹窗

    def _show_about(self):
        messagebox.showinfo(
            "关于", f"{APP_NAME} v{APP_VERSION}\n\n"
            "轻量级科研图片编辑工具\n"
            "支持透视变形、裁剪、调色、缩放等\n\n"
            "使用 Python + Pillow + Tkinter 构建")


# ─── 裁剪对话框 ───────────────────────────────────────────
class CropDialog(tk.Toplevel):
    def __init__(self, parent, image, callback):
        super().__init__(parent)
        self.title("裁剪 — 拖动鼠标框选区域")
        self.image = image
        self.callback = callback
        self.rect = None
        self.start_x = self.start_y = 0

        # 缩放以适配屏幕
        sw = self.winfo_screenwidth() * 0.7
        sh = self.winfo_screenheight() * 0.7
        w, h = image.size
        ratio = min(sw/w, sh/h, 1.0)
        display_w = int(w * ratio)
        display_h = int(h * ratio)
        self.ratio = ratio

        # 画布
        self.canvas = tk.Canvas(self, width=display_w, height=display_h,
                                 bg="#333", cursor="crosshair")
        self.canvas.pack()
        self.tk_img = ImageTk.PhotoImage(
            image.resize((display_w, display_h), Image.Resampling.LANCZOS))
        self.canvas.create_image(0, 0, anchor=tk.NW, image=self.tk_img)

        self.canvas.bind("<ButtonPress-1>", self._on_press)
        self.canvas.bind("<B1-Motion>", self._on_drag)
        self.canvas.bind("<ButtonRelease-1>", self._on_release)

        btn_frame = ttk.Frame(self)
        btn_frame.pack(pady=5)
        ttk.Button(btn_frame, text="确认裁剪", command=self._apply).pack(
            side=tk.LEFT, padx=5)
        ttk.Button(btn_frame, text="取消", command=self.destroy).pack(
            side=tk.LEFT, padx=5)

        self.grab_set()
        self.transient(parent)
        self.wait_window()

    def _on_press(self, event):
        self.start_x, self.start_y = event.x, event.y
        if self.rect:
            self.canvas.delete(self.rect)

    def _on_drag(self, event):
        if self.rect:
            self.canvas.delete(self.rect)
        self.rect = self.canvas.create_rectangle(
            self.start_x, self.start_y, event.x, event.y,
            outline="#00FF00", width=2, dash=(4,2))

    def _on_release(self, event):
        pass

    def _apply(self):
        if self.rect is None:
            messagebox.showinfo("提示", "请先拖动鼠标框选区域")
            return
        coords = self.canvas.coords(self.rect)
        if len(coords) < 4:
            return
        x1, y1, x2, y2 = coords
        # 标准化
        x1, x2 = min(x1, x2), max(x1, x2)
        y1, y2 = min(y1, y2), max(y1, y2)
        # 还原到原始图片坐标
        r = self.ratio
        box = (int(x1/r), int(y1/r), int(x2/r), int(y2/r))
        box = (max(0, box[0]), max(0, box[1]),
               min(self.image.size[0], box[2]),
               min(self.image.size[1], box[3]))
        if box[2] - box[0] < 10 or box[3] - box[1] < 10:
            messagebox.showinfo("提示", "选择区域太小")
            return
        self.destroy()
        self.callback(box)


# ─── 调整大小对话框 ───────────────────────────────────────
class ResizeDialog(tk.Toplevel):
    def __init__(self, parent, w, h, callback):
        super().__init__(parent)
        self.title("调整图片大小")
        self.callback = callback
        self.orig_w, self.orig_h = w, h
        self.lock_ratio = tk.BooleanVar(value=True)

        frame = ttk.Frame(self, padding=15)
        frame.pack()

        ttk.Label(frame, text=f"原始尺寸: {w} x {h}").grid(
            row=0, column=0, columnspan=3, pady=(0,10))

        ttk.Label(frame, text="宽度:").grid(row=1, column=0, sticky=tk.E, padx=5)
        self.w_entry = tk.StringVar(value=str(w))
        w_spin = ttk.Spinbox(frame, from_=1, to=99999, textvariable=self.w_entry, width=8)
        w_spin.grid(row=1, column=1, padx=5)

        ttk.Label(frame, text="高度:").grid(row=2, column=0, sticky=tk.E, padx=5)
        self.h_entry = tk.StringVar(value=str(h))
        h_spin = ttk.Spinbox(frame, from_=1, to=99999, textvariable=self.h_entry, width=8)
        h_spin.grid(row=2, column=1, padx=5)

        ttk.Checkbutton(frame, text="保持比例", variable=self.lock_ratio).grid(
            row=1, column=2, rowspan=2, padx=10)

        # 比例变化联动
        self.w_entry.trace('w', lambda *a: self._on_w_change())
        self.h_entry.trace('w', lambda *a: self._on_h_change())
        self._last_w, self._last_h = w, h

        # 预设尺寸
        presets_frame = ttk.LabelFrame(frame, text="预设", padding=5)
        presets_frame.grid(row=3, column=0, columnspan=3, pady=10, sticky=tk.EW)
        presets = [("50%", 0.5), ("75%", 0.75), ("150%", 1.5), ("200%", 2.0)]
        for i, (label, factor) in enumerate(presets):
            ttk.Button(presets_frame, text=label,
                       command=lambda f=factor: self._preset(f)).grid(
                row=0, column=i, padx=2)

        btn_frame = ttk.Frame(frame)
        btn_frame.grid(row=4, column=0, columnspan=3, pady=(5,0))
        ttk.Button(btn_frame, text="确定", command=self._apply).pack(
            side=tk.LEFT, padx=5)
        ttk.Button(btn_frame, text="取消", command=self.destroy).pack(
            side=tk.LEFT, padx=5)

        self.grab_set()
        self.transient(parent)
        self.wait_window()

    def _preset(self, factor):
        self.w_entry.set(str(int(self.orig_w * factor)))
        self.h_entry.set(str(int(self.orig_h * factor)))
        self._last_w = int(self.orig_w * factor)
        self._last_h = int(self.orig_h * factor)

    def _on_w_change(self):
        if not self.lock_ratio.get():
            return
        try:
            new_w = int(self.w_entry.get())
            self._last_w = new_w
            new_h = int(self._last_w / self.orig_w * self.orig_h)
            self.h_entry.set(str(new_h))
            self._last_h = new_h
        except (ValueError, ZeroDivisionError):
            pass

    def _on_h_change(self):
        if not self.lock_ratio.get():
            return
        try:
            new_h = int(self.h_entry.get())
            self._last_h = new_h
            new_w = int(self._last_h / self.orig_h * self.orig_w)
            self.w_entry.set(str(new_w))
            self._last_w = new_w
        except (ValueError, ZeroDivisionError):
            pass

    def _apply(self):
        try:
            nw, nh = int(self.w_entry.get()), int(self.h_entry.get())
            if nw < 1 or nh < 1:
                raise ValueError
            self.destroy()
            self.callback(nw, nh)
        except ValueError:
            messagebox.showerror("错误", "请输入有效的整数尺寸")


# ─── 调节对话框 ───────────────────────────────────────────
class AdjustDialog(tk.Toplevel):
    def __init__(self, parent, mode, image, callback):
        super().__init__(parent)
        modes = {
            "brightness": "亮度",
            "contrast": "对比度",
            "saturation": "饱和度",
            "sharpness": "锐度",
        }
        self.mode = mode
        self.title(f"调整{modes.get(mode, mode)}")
        self.image = image
        self.callback = callback

        frame = ttk.Frame(self, padding=15)
        frame.pack()

        # 预览
        preview = image.copy()
        preview.thumbnail((400, 300), Image.Resampling.LANCZOS)
        self.tk_preview = ImageTk.PhotoImage(preview)
        self.preview_label = ttk.Label(frame, image=self.tk_preview)
        self.preview_label.pack(pady=(0,10))

        # 滑块
        slider_frame = ttk.Frame(frame)
        slider_frame.pack(fill=tk.X)
        ttk.Label(slider_frame, text="0.1x").pack(side=tk.LEFT)
        self.slider = ttk.Scale(slider_frame, from_=0.1, to=3.0, value=1.0,
                                 orient=tk.HORIZONTAL, command=self._on_slide)
        self.slider.pack(side=tk.LEFT, fill=tk.X, expand=True, padx=5)
        self.val_label = ttk.Label(slider_frame, text="1.0x", width=6)
        self.val_label.pack(side=tk.LEFT)

        # 按钮
        btn_frame = ttk.Frame(frame)
        btn_frame.pack(pady=(10,0))
        ttk.Button(btn_frame, text="确定", command=self._apply).pack(
            side=tk.LEFT, padx=5)
        ttk.Button(btn_frame, text="取消", command=self.destroy).pack(
            side=tk.LEFT, padx=5)

        self.grab_set()
        self.transient(parent)
        self.wait_window()

    def _on_slide(self, val):
        v = float(val)
        self.val_label.config(text=f"{v:.1f}x")
        # 实时预览
        preview = self.image.copy()
        preview.thumbnail((400, 300), Image.Resampling.LANCZOS)
        if self.mode == "brightness":
            preview = ImageEnhance.Brightness(preview).enhance(v)
        elif self.mode == "contrast":
            preview = ImageEnhance.Contrast(preview).enhance(v)
        elif self.mode == "saturation":
            preview = ImageEnhance.Color(preview).enhance(v)
        elif self.mode == "sharpness":
            preview = ImageEnhance.Sharpness(preview).enhance(v)
        self.tk_preview = ImageTk.PhotoImage(preview)
        self.preview_label.config(image=self.tk_preview)

    def _apply(self):
        v = float(self.slider.get())
        self.destroy()
        self.callback(self.mode, v)


# ─── 启动 ───────────────────────────────────────────────
def main():
    root = tk.Tk()
    app = PhotoEditorApp(root)
    root.mainloop()


if __name__ == "__main__":
    main()
