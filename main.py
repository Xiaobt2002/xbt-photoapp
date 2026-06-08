#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
XBT PhotoApp — 轻量级科研图片编辑工具 v2.0
功能：图像编辑、透视矫正、透视变形、裁剪、调色、缩放
"""

import os
import sys
import tkinter as tk
from tkinter import filedialog, ttk, messagebox, simpledialog
from PIL import Image, ImageTk, ImageEnhance, ImageFilter, ImageOps
import numpy as np

# ─── 常量 ──────────────────────────────────────────────
APP_NAME = "XBT PhotoApp"
APP_VERSION = "2.0"
THUMBNAIL_SIZE = (240, 180)
DEFAULT_WIDTH = 1100
DEFAULT_HEIGHT = 700
CORNER_SIZE = 14
HANDLE_COLOR_CORRECT = "#00AAFF"  # 透视矫正 蓝色
HANDLE_COLOR_WARP = "#FF8800"    # 透视变形 橙色
PREVIEW_MAX = 900  # 实时预览最大尺寸（像素）


# ─── 透视引擎 ─────────────────────────────────────────
class PerspectiveEngine:
    """标准透视变换引擎：DLT + SVD 求解单应性矩阵，Lanczos 重采样"""

    @staticmethod
    def solve_homography(src_pts, dst_pts):
        """
        计算 3x3 单应性矩阵 H，使得 dst = H * src（齐次坐标）。
        src_pts, dst_pts: 各 4 个 (x, y) 对。
        返回 8 个 PIL PERSPECTIVE 系数 (a,b,c,d,e,f,g,h)，失败返回 None。
        """
        if len(src_pts) != 4 or len(dst_pts) != 4:
            return None

        # 构建 8x9 方程组：使用 DLT（Direct Linear Transform）
        A = np.zeros((8, 9), dtype=np.float64)
        for i in range(4):
            x, y = src_pts[i]
            u, v = dst_pts[i]
            A[2*i]   = [x, y, 1, 0, 0, 0, -u*x, -u*y, -u]
            A[2*i+1] = [0, 0, 0, x, y, 1, -v*x, -v*y, -v]

        # SVD 分解求最小二乘解（比 solve 更稳定）
        try:
            _, _, Vt = np.linalg.svd(A, full_matrices=True)
            H = Vt[-1].reshape(3, 3)
        except np.linalg.LinAlgError:
            return None

        # 归一化使 H[2,2] ≈ 1
        if abs(H[2, 2]) < 1e-8:
            return None
        H = H / H[2, 2]

        # 转换为 PIL PERSPECTIVE 8 系数格式
        # PIL: src_x = (a*x + b*y + c) / (g*x + h*y + 1)
        #      src_y = (d*x + e*y + f) / (g*x + h*y + 1)
        # H 把 src → dst，即 dst = H @ src
        # PIL 把 output → input，即需要 H 的逆
        try:
            H_inv = np.linalg.inv(H)
        except np.linalg.LinAlgError:
            return None

        h_inv = H_inv.flatten()
        return [h_inv[0], h_inv[1], h_inv[2],
                h_inv[3], h_inv[4], h_inv[5],
                h_inv[6], h_inv[7]]

    @staticmethod
    def warp_image(image, coeffs, out_size, interp=Image.Resampling.BICUBIC):
        """应用 PIL PERSPECTIVE 变换，高质量重采样（仅支持 NEAREST/BILINEAR/BICUBIC）"""
        return image.transform(
            out_size, Image.Transform.PERSPECTIVE, coeffs,
            interp, fillcolor=(255, 255, 255))

    @staticmethod
    def quad_rect_size(pts):
        """根据四边形四边长度估算目标矩形尺寸"""
        def dist(a, b):
            return np.sqrt((a[0]-b[0])**2 + (a[1]-b[1])**2)
        w = int(round((dist(pts[0], pts[1]) + dist(pts[3], pts[2])) / 2))
        h = int(round((dist(pts[0], pts[3]) + dist(pts[1], pts[2])) / 2))
        return max(w, 1), max(h, 1)


# ─── 主应用 ───────────────────────────────────────────
class PhotoEditorApp:
    def __init__(self, root):
        self.root = root
        self.root.title(f"{APP_NAME} v{APP_VERSION}")
        self.root.geometry(f"{DEFAULT_WIDTH}x{DEFAULT_HEIGHT}")
        self.root.minsize(800, 500)

        self.image_path = None
        self.original_image = None
        self.tk_image = None
        self.history = []
        self.max_history = 30

        # 透视编辑统一状态
        self.edit_mode = None       # None | "correct" | "warp"
        self.edit_corners = []      # 4×[x,y]  canvas 坐标
        self.edit_drag_idx = -1
        self.edit_handles = []      # canvas 元素 ID
        self.edit_lines = []
        self._preview_cache = None  # 低分辨率预览缓存 PIL Image
        self._preview_tk = None     # 预览用的 Tk PhotoImage

        # 缩放 / 平移
        self.zoom_level = 1.0
        self.pan_offset = [0, 0]
        self.pan_start = None

        # 画布尺寸缓存
        self._cw = self._ch = 0

        self._build_ui()
        self._bind_shortcuts()

    # ── UI 构建 ──────────────────────────────────────

    def _build_ui(self):
        menubar = tk.Menu(self.root)
        self.root.config(menu=menubar)

        fm = tk.Menu(menubar, tearoff=0)
        fm.add_command(label="打开图片...", command=self.open_image, accelerator="Ctrl+O")
        fm.add_command(label="保存", command=self.save_image, accelerator="Ctrl+S")
        fm.add_command(label="另存为...", command=self.save_as, accelerator="Ctrl+Shift+S")
        fm.add_separator()
        fm.add_command(label="退出", command=self.root.quit, accelerator="Ctrl+Q")
        menubar.add_cascade(label="文件", menu=fm)

        em = tk.Menu(menubar, tearoff=0)
        em.add_command(label="撤销", command=self.undo, accelerator="Ctrl+Z")
        em.add_separator()
        em.add_command(label="矩形裁剪", command=self._start_crop, accelerator="Ctrl+R")
        em.add_command(label="透视矫正", command=self._toggle_edit_mode_correct, accelerator="Ctrl+K")
        em.add_command(label="透视变形", command=self._toggle_edit_mode_warp, accelerator="Ctrl+P")
        em.add_command(label="调整大小...", command=self._resize_dialog, accelerator="Ctrl+T")
        menubar.add_cascade(label="编辑", menu=em)

        am = tk.Menu(menubar, tearoff=0)
        am.add_command(label="亮度/对比度...", command=lambda: self._adjust_dialog("brightness"))
        am.add_command(label="饱和度...", command=lambda: self._adjust_dialog("saturation"))
        am.add_command(label="锐度...", command=lambda: self._adjust_dialog("sharpness"))
        am.add_command(label="旋转 90° CW", command=lambda: self._rotate(90))
        am.add_command(label="旋转 90° CCW", command=lambda: self._rotate(-90))
        am.add_command(label="水平翻转", command=lambda: self._flip("h"))
        am.add_command(label="垂直翻转", command=lambda: self._flip("v"))
        menubar.add_cascade(label="调整", menu=am)

        hm = tk.Menu(menubar, tearoff=0)
        hm.add_command(label="关于", command=self._show_about)
        menubar.add_cascade(label="帮助", menu=hm)

        main = ttk.Frame(self.root)
        main.pack(fill=tk.BOTH, expand=True)

        left = ttk.Frame(main, width=220)
        left.pack(side=tk.LEFT, fill=tk.Y, padx=(5,0), pady=5)
        left.pack_propagate(False)

        ttk.Label(left, text="缩略图", font=("", 10, "bold")).pack(pady=(5,2))
        self.thumb_label = ttk.Label(left, relief=tk.SUNKEN, anchor=tk.CENTER)
        self.thumb_label.pack(pady=5)

        infof = ttk.LabelFrame(left, text="图片信息", padding=5)
        infof.pack(fill=tk.X, padx=5, pady=5)
        self.info_var = tk.StringVar(value="无图片")
        ttk.Label(infof, textvariable=self.info_var, justify=tk.LEFT,
                  wraplength=190).pack(anchor=tk.W)

        bf = ttk.LabelFrame(left, text="快捷操作", padding=5)
        bf.pack(fill=tk.X, padx=5, pady=5)
        for text, cmd in [
            ("打开图片", self.open_image),
            ("矩形裁剪", self._start_crop),
            ("透视矫正 Ctrl+K", self._toggle_edit_mode_correct),
            ("透视变形 Ctrl+P", self._toggle_edit_mode_warp),
            ("调整大小", self._resize_dialog),
            ("亮度/对比度", lambda: self._adjust_dialog("brightness")),
            ("饱和度", lambda: self._adjust_dialog("saturation")),
            ("锐度", lambda: self._adjust_dialog("sharpness")),
            ("撤销 Ctrl+Z", self.undo),
        ]:
            ttk.Button(bf, text=text, command=cmd).pack(fill=tk.X, pady=1)

        self.status = tk.StringVar(value="就绪 — 按 Ctrl+O 打开图片")
        ttk.Label(self.root, textvariable=self.status, relief=tk.SUNKEN, anchor=tk.W
                  ).pack(side=tk.BOTTOM, fill=tk.X)

        cframe = ttk.Frame(main)
        cframe.pack(side=tk.LEFT, fill=tk.BOTH, expand=True, padx=5, pady=5)

        self.canvas = tk.Canvas(cframe, bg="#D0D0D0", highlightthickness=0,
                                 cursor="crosshair")
        self.canvas.pack(fill=tk.BOTH, expand=True)

        zf = ttk.Frame(cframe)
        zf.pack(side=tk.BOTTOM, fill=tk.X, pady=2)
        ttk.Label(zf, text="缩放:").pack(side=tk.LEFT, padx=(5,0))
        self.zoom_bar = ttk.Scale(zf, from_=0.1, to=4.0, value=1.0,
                                   orient=tk.HORIZONTAL, command=self._on_zoom_slider)
        self.zoom_bar.pack(side=tk.LEFT, fill=tk.X, expand=True, padx=5)
        self.zoom_label = ttk.Label(zf, text="100%", width=6)
        self.zoom_label.pack(side=tk.LEFT, padx=(0,5))

        self.canvas.bind("<Configure>", self._on_canvas_resize)
        self.canvas.bind("<ButtonPress-1>", self._on_mouse_down)
        self.canvas.bind("<B1-Motion>", self._on_mouse_drag)
        self.canvas.bind("<ButtonRelease-1>", self._on_mouse_up)
        self.canvas.bind("<MouseWheel>", self._on_mouse_wheel)

    def _bind_shortcuts(self):
        r = self.root
        r.bind("<Control-o>", lambda e: self.open_image())
        r.bind("<Control-s>", lambda e: self.save_image())
        r.bind("<Control-Shift-S>", lambda e: self.save_as())
        r.bind("<Control-z>", lambda e: self.undo())
        r.bind("<Control-k>", lambda e: self._toggle_edit_mode_correct())
        r.bind("<Control-p>", lambda e: self._toggle_edit_mode_warp())
        r.bind("<Control-r>", lambda e: self._start_crop())
        r.bind("<Control-t>", lambda e: self._resize_dialog())
        r.bind("<Control-q>", lambda e: self.root.quit())
        r.bind("<Return>", lambda e: self._commit_edit())
        r.bind("<Escape>", lambda e: self._cancel_edit())

    # ── 文件操作 ──────────────────────────────────────

    def open_image(self, path=None):
        if not path:
            path = filedialog.askopenfilename(
                title="打开图片",
                filetypes=[("图片文件", "*.jpg *.jpeg *.png *.bmp *.tiff *.tif *.webp"),
                           ("所有文件", "*.*")])
        if not path:
            return
        try:
            self._exit_edit_mode()
            self.image_path = path
            self.original_image = Image.open(path).convert("RGB")
            self._build_preview_cache()
            self._reset_display()
            self._update_info()
            self.history.clear()
            self.status.set(f"已打开: {os.path.basename(path)}")
            self.root.title(f"{APP_NAME} - {os.path.basename(path)}")
        except Exception as e:
            messagebox.showerror("打开失败", str(e))

    def save_image(self):
        if self.original_image is None:
            return
        if self.image_path:
            self.original_image.save(self.image_path)
            self.status.set("已保存")
        else:
            self.save_as()

    def save_as(self):
        if self.original_image is None:
            return
        path = filedialog.asksaveasfilename(
            title="另存为", defaultextension=".png",
            filetypes=[("PNG", "*.png"), ("JPEG", "*.jpg"),
                       ("BMP", "*.bmp"), ("TIFF", "*.tiff *.tif"),
                       ("所有文件", "*.*")])
        if path:
            self.original_image.save(path)
            self.image_path = path
            self.status.set(f"已保存: {os.path.basename(path)}")
            self.root.title(f"{APP_NAME} - {os.path.basename(path)}")

    # ── 编辑操作 ──────────────────────────────────────

    def _push_history(self, action="编辑"):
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
        self._build_preview_cache()
        self._reset_display()
        self._update_info()
        self.status.set(f"已撤销: {action}")

    # ── 矩形裁剪 ──────────────────────────────────────

    def _start_crop(self):
        if self.original_image is None:
            return
        CropDialog(self.root, self.original_image, self._apply_crop)

    def _apply_crop(self, box):
        self._push_history("裁剪")
        self.original_image = self.original_image.crop(box)
        self._build_preview_cache()
        self._reset_display()
        self._update_info()
        self.status.set("裁剪完成")

    # ── 调整大小 ──────────────────────────────────────

    def _resize_dialog(self):
        if self.original_image is None:
            return
        w, h = self.original_image.size
        ResizeDialog(self.root, w, h, self._apply_resize)

    def _apply_resize(self, nw, nh):
        self._push_history("调整大小")
        self.original_image = self.original_image.resize(
            (nw, nh), Image.Resampling.LANCZOS)
        self._build_preview_cache()
        self._reset_display()
        self._update_info()
        self.status.set(f"已调整为 {nw}x{nh}")

    # ── 亮度/对比度/饱和度/锐度 ───────────────────────

    def _adjust_dialog(self, mode):
        if self.original_image is None:
            return
        AdjustDialog(self.root, mode, self.original_image, self._apply_adjust)

    def _apply_adjust(self, mode, value):
        self._push_history(f"{mode}调整")
        enh = {"brightness": ImageEnhance.Brightness,
               "contrast": ImageEnhance.Contrast,
               "saturation": ImageEnhance.Color,
               "sharpness": ImageEnhance.Sharpness}[mode]
        self.original_image = enh(self.original_image).enhance(value)
        self._build_preview_cache()
        self._reset_display()
        self.status.set(f"已调整{mode}: {value:.1f}x")

    # ── 旋转 / 翻转 ──────────────────────────────────

    def _rotate(self, angle):
        if self.original_image is None:
            return
        self._push_history(f"旋转{angle}°")
        self.original_image = self.original_image.rotate(
            -angle, expand=True, resample=Image.Resampling.BICUBIC)
        self._build_preview_cache()
        self._reset_display()
        self._update_info()
        self.status.set(f"已旋转 {angle}°")

    def _flip(self, direction):
        if self.original_image is None:
            return
        self._push_history("翻转")
        if direction == "h":
            self.original_image = ImageOps.mirror(self.original_image)
        else:
            self.original_image = ImageOps.flip(self.original_image)
        self._build_preview_cache()
        self._reset_display()
        self.status.set("已翻转")

    # ════════════════════════════════════════════════════
    #  透视编辑 — 统一框架
    # ════════════════════════════════════════════════════

    def _toggle_edit_mode_correct(self):
        """透视矫正模式：标记四边形 → 矫正为矩形"""
        if self.original_image is None:
            return
        if self.edit_mode == "correct":
            self._commit_edit()
        else:
            self._enter_edit_mode("correct")

    def _toggle_edit_mode_warp(self):
        """透视变形模式：拖拽角点 → 自由拉伸"""
        if self.original_image is None:
            return
        if self.edit_mode == "warp":
            self._commit_edit()
        else:
            self._enter_edit_mode("warp")

    def _enter_edit_mode(self, mode):
        self._exit_edit_mode()

        self.edit_mode = mode
        self._ensure_1x_view()
        w, h = self.original_image.size

        if mode == "correct":
            # 矫正模式：角点初始在图片内缩 8% 处
            m = max(w, h) * 0.08
            self._set_edit_corners(
                (m, m), (w-m, m), (w-m, h-m), (m, h-m))
            color = HANDLE_COLOR_CORRECT
            tip = "透视矫正: 拖动蓝色角点框住目标区域 → Enter 确认 | Esc 取消"

        else:  # warp
            # 变形模式：角点初始在图片边缘
            self._set_edit_corners(
                (0, 0), (w-1, 0), (w-1, h-1), (0, h-1))
            color = HANDLE_COLOR_WARP
            tip = "透视变形: 拖动橙色角点自由拉伸 → Enter 确认 | Esc 取消"

        self._edit_color = color
        self._draw_edit_handles()
        self._render_preview()
        self.canvas.config(cursor="fleur")
        self.status.set(tip)

    def _exit_edit_mode(self):
        self.edit_mode = None
        self.edit_corners.clear()
        self.edit_drag_idx = -1
        self._clear_edit_handles()
        self.canvas.config(cursor="crosshair")

    def _commit_edit(self):
        """应用当前透视编辑"""
        if self.edit_mode is None or self.original_image is None:
            return

        z = self.zoom_level
        ox, oy = self.pan_offset
        w, h = self.original_image.size

        # canvas → 图像坐标
        src = [(max(0, min(w-1, (cx-ox)/z)), max(0, min(h-1, (cy-oy)/z)))
               for cx, cy in self.edit_corners]

        if self.edit_mode == "correct":
            self._commit_correct(src)
        else:
            self._commit_warp(src)

    def _commit_correct(self, src_pts):
        """透视矫正：src_pts → 目标矩形"""
        ow, oh = self.original_image.size
        dw, dh = PerspectiveEngine.quad_rect_size(src_pts)
        if dw < 4 or dh < 4:
            messagebox.showerror("错误", "选择的区域太小")
            return

        dst = [(0, 0), (dw-1, 0), (dw-1, dh-1), (0, dh-1)]
        coeffs = PerspectiveEngine.solve_homography(src_pts, dst)
        if coeffs is None:
            messagebox.showerror("错误", "无法计算透视变换矩阵")
            return

        try:
            self._push_history("透视矫正")
            self.original_image = PerspectiveEngine.warp_image(
                self.original_image, coeffs, (dw, dh))
        except Exception as e:
            messagebox.showerror("错误", str(e))
            return

        self._exit_edit_mode()
        self._build_preview_cache()
        self._enter_image_fit()
        self._update_thumb()
        self._update_info()
        self.status.set(f"透视矫正完成 → {dw}x{dh}")

    def _commit_warp(self, dst_pts):
        """透视变形：原图四角 → dst_pts"""
        w, h = self.original_image.size
        src = [(0, 0), (w-1, 0), (w-1, h-1), (0, h-1)]
        coeffs = PerspectiveEngine.solve_homography(dst_pts, src)
        if coeffs is None:
            messagebox.showerror("错误", "无法计算透视变换矩阵")
            return

        try:
            self._push_history("透视变形")
            self.original_image = PerspectiveEngine.warp_image(
                self.original_image, coeffs, (w, h))
        except Exception as e:
            messagebox.showerror("错误", str(e))
            return

        self._exit_edit_mode()
        self._build_preview_cache()
        self._reset_display()
        self._update_thumb()
        self._update_info()
        self.status.set("透视变形已应用")

    def _cancel_edit(self):
        if self.edit_mode is None:
            return
        self._exit_edit_mode()
        self._reset_display()
        self._update_info()
        self.status.set("已取消")

    def _set_edit_corners(self, tl, tr, br, bl):
        """设置四个角点（图像坐标），自动转为 canvas 坐标"""
        z = self.zoom_level
        ox, oy = self.pan_offset
        self.edit_corners = [
            [tl[0]*z + ox, tl[1]*z + oy],
            [tr[0]*z + ox, tr[1]*z + oy],
            [br[0]*z + ox, br[1]*z + oy],
            [bl[0]*z + ox, bl[1]*z + oy],
        ]

    # ── 透视预览与渲染 ──────────────────────────────

    def _build_preview_cache(self):
        """构建低分辨率预览缓存（用于实时透视预览）"""
        if self.original_image is None:
            self._preview_cache = None
            return
        w, h = self.original_image.size
        ratio = PREVIEW_MAX / max(w, h)
        if ratio < 1.0:
            pw, ph = int(w * ratio), int(h * ratio)
            self._preview_cache = self.original_image.resize(
                (pw, ph), Image.Resampling.LANCZOS)
        else:
            self._preview_cache = self.original_image.copy()

    def _render_preview(self):
        """渲染实时透视预览（低分辨率，快速）"""
        if self._preview_cache is None or self.edit_mode is None:
            return

        z = self.zoom_level
        ox, oy = self.pan_offset
        w, h = self.original_image.size
        pw, ph = self._preview_cache.size
        pr = pw / w  # 预览与原图的比例

        # 角点从 canvas → 图像坐标 → 预览坐标
        img_pts = []
        for cx, cy in self.edit_corners:
            ix = max(0, min(w-1, (cx-ox)/z))
            iy = max(0, min(h-1, (cy-oy)/z))
            img_pts.append((ix, iy))

        if self.edit_mode == "correct":
            # 矫正：img_pts → 目标矩形
            dw, dh = PerspectiveEngine.quad_rect_size(img_pts)
            if dw < 2 or dh < 2:
                return
            dst = [(0, 0), (dw-1, 0), (dw-1, dh-1), (0, dh-1)]
            coeffs = PerspectiveEngine.solve_homography(img_pts, dst)
            if coeffs is None:
                return
            # 使用原图 warp（不用缓存）因为输出尺寸可能很大
            # 对预览用全图 warp 到缩放后的尺寸
            try:
                preview_w, preview_h = dw, dh
                if max(preview_w, preview_h) > PREVIEW_MAX:
                    r = PREVIEW_MAX / max(preview_w, preview_h)
                    preview_w, preview_h = int(preview_w*r), int(preview_h*r)
                    # 重算目标四角
                    dst_s = [(0, 0), (preview_w-1, 0), (preview_w-1, preview_h-1), (0, preview_h-1)]
                    # 重新求解（因为 dst 变了，源不变）
                    coeffs = PerspectiveEngine.solve_homography(img_pts, dst_s)
                    if coeffs is None:
                        return
                warped = self.original_image.transform(
                    (preview_w, preview_h), Image.Transform.PERSPECTIVE,
                    coeffs, Image.Resampling.BICUBIC, fillcolor=(255, 255, 255))
            except Exception:
                return
        else:
            # 变形：原图四角 → img_pts
            src = [(0, 0), (w-1, 0), (w-1, h-1), (0, h-1)]
            coeffs = PerspectiveEngine.solve_homography(img_pts, src)
            if coeffs is None:
                return
            # 输出保持原图尺寸
            try:
                warped = PerspectiveEngine.warp_image(
                    self.original_image, coeffs, (w, h))
                # 缩放到画布显示尺寸
                dw_disp = int(w * z)
                dh_disp = int(h * z)
                if dw_disp > 1 and dh_disp > 1:
                    warped = warped.resize((dw_disp, dh_disp), Image.Resampling.LANCZOS)
            except Exception:
                return

        # 若矫正模式输出尺寸过大，也缩放
        if self.edit_mode == "correct":
            z_fit = min(800 / warped.width, 600 / warped.height, 1.5)
            if z_fit < 1.0:
                warped = warped.resize(
                    (int(warped.width*z_fit), int(warped.height*z_fit)),
                    Image.Resampling.LANCZOS)

        self._preview_tk = ImageTk.PhotoImage(warped)
        self.canvas.delete("all")
        self.canvas.create_image(0, 0, anchor=tk.NW, image=self._preview_tk,
                                  tags=("preview",))
        # 在预览上叠加角点手柄
        self._draw_edit_handles_on_preview(warped.width, warped.height)

    def _draw_edit_handles_on_preview(self, pw, ph):
        """在预览画布上绘制角点手柄（覆盖在变换后的图像上）"""
        z = self.zoom_level
        ox, oy = self.pan_offset
        color = self._edit_color

        # 在预览图像上，角点仍在原始 canvas 位置
        self.edit_lines.clear()
        self.edit_handles.clear()

        # 用虚线连接四角
        pts = self.edit_corners + [self.edit_corners[0]]
        flat = []
        for p in pts:
            flat.extend([p[0], p[1]])
        self.edit_lines.append(
            self.canvas.create_line(*flat, fill=color, width=2, dash=(6, 3)))

        # 角点手柄
        for i, (px, py) in enumerate(self.edit_corners):
            r = CORNER_SIZE // 2
            r2 = r + 3
            self.edit_handles.append(self.canvas.create_oval(
                px-r2, py-r2, px+r2, py+r2,
                fill="", outline="white", width=3))
            self.edit_handles.append(self.canvas.create_oval(
                px-r, py-r, px+r, py+r,
                fill=color, outline="#003366" if color==HANDLE_COLOR_CORRECT
                      else "#663300", width=2))

    def _draw_edit_handles(self):
        """绘制角点手柄（在原始图像上）"""
        self._clear_edit_handles()
        if not self.edit_corners:
            return
        self._draw_edit_handles_on_preview(0, 0)

    def _clear_edit_handles(self):
        for h in self.edit_handles:
            self.canvas.delete(h)
        for l in self.edit_lines:
            self.canvas.delete(l)
        self.edit_handles.clear()
        self.edit_lines.clear()

    def _ensure_1x_view(self):
        """强制缩放到 1.0x（进入编辑模式时）"""
        self.zoom_level = 1.0
        cw = self.canvas.winfo_width() or DEFAULT_WIDTH
        ch = self.canvas.winfo_height() or DEFAULT_HEIGHT
        w, h = self.original_image.size if self.original_image else (1, 1)
        self.pan_offset = [max(0, (cw-w)//2), max(0, (ch-h)//2)]
        self.zoom_bar.set(1.0)
        self.zoom_label.config(text="100%")

    # ── 鼠标事件 ──────────────────────────────────────

    def _on_mouse_down(self, event):
        if self.edit_mode and self.edit_corners:
            for i, (px, py) in enumerate(self.edit_corners):
                if abs(event.x-px) < CORNER_SIZE+6 and abs(event.y-py) < CORNER_SIZE+6:
                    self.edit_drag_idx = i
                    self.edit_corners[i] = [event.x, event.y]
                    return
            self.edit_drag_idx = -1
            self.pan_start = (event.x, event.y)
        else:
            self.pan_start = (event.x, event.y)

    def _on_mouse_drag(self, event):
        if self.edit_mode and self.edit_drag_idx >= 0:
            self.edit_corners[self.edit_drag_idx] = [event.x, event.y]
            self._render_preview()
            names = ["左上", "右上", "右下", "左下"]
            mode_name = "透视矫正" if self.edit_mode == "correct" else "透视变形"
            self.status.set(f"{mode_name}: 拖动{names[self.edit_drag_idx]} | Enter 确认 | Esc 取消")
            return

        if self.edit_mode and self.pan_start:
            dx = event.x - self.pan_start[0]
            dy = event.y - self.pan_start[1]
            self.pan_offset[0] += dx
            self.pan_offset[1] += dy
            self.pan_start = (event.x, event.y)
            self._redraw_canvas()
            return

        if self.pan_start and self.original_image:
            dx = event.x - self.pan_start[0]
            dy = event.y - self.pan_start[1]
            self.pan_offset[0] += dx
            self.pan_offset[1] += dy
            self.pan_start = (event.x, event.y)
            self._redraw_canvas()

    def _on_mouse_up(self, event):
        self.edit_drag_idx = -1
        self.pan_start = None

    def _on_mouse_wheel(self, event):
        if self.edit_mode:
            return  # 编辑模式禁用滚轮
        self.zoom_level = max(0.1, min(4.0,
            self.zoom_level * (1.1 if event.delta > 0 else 0.9)))
        self.zoom_bar.set(self.zoom_level)
        self.zoom_label.config(text=f"{int(self.zoom_level*100)}%")
        self._redraw_canvas()

    def _on_zoom_slider(self, val):
        if self.edit_mode:
            return
        self.zoom_level = float(val)
        self.zoom_label.config(text=f"{int(self.zoom_level*100)}%")
        self._redraw_canvas()

    def _on_canvas_resize(self, event):
        cw, ch = max(event.width, 1), max(event.height, 1)
        if abs(cw - self._cw) < 10 and abs(ch - self._ch) < 10:
            return
        self._cw, self._ch = cw, ch
        self._redraw_canvas()

    # ── 画布渲染 ──────────────────────────────────────

    def _reset_display(self):
        self.zoom_level = 1.0
        cw = self.canvas.winfo_width() or DEFAULT_WIDTH
        ch = self.canvas.winfo_height() or DEFAULT_HEIGHT
        w, h = self.original_image.size if self.original_image else (1, 1)
        self.pan_offset = [max(0, (cw-w)//2), max(0, (ch-h)//2)]
        self.zoom_bar.set(1.0)
        self.zoom_label.config(text="100%")
        self._update_display()
        self._update_thumb()

    def _redraw_canvas(self):
        if self.edit_mode:
            self._render_preview()
        else:
            self._update_display()

    def _update_display(self):
        self.canvas.delete("all")
        self.edit_handles.clear()
        self.edit_lines.clear()

        if self.original_image is None:
            return
        cw = self.canvas.winfo_width() or 1
        ch = self.canvas.winfo_height() or 1
        if cw <= 2 or ch <= 2:
            return

        z, ox, oy = self.zoom_level, self.pan_offset[0], self.pan_offset[1]
        wi, hi = self.original_image.size
        dw, dh = int(wi*z), int(hi*z)

        if dw > 3000 or dh > 3000:
            z = min(3000/wi, 3000/hi)
            self.zoom_level = z
            self.zoom_bar.set(z)
            self.zoom_label.config(text=f"{int(z*100)}%")
            dw, dh = int(wi*z), int(hi*z)

        interp = Image.Resampling.NEAREST if z < 0.5 else Image.Resampling.LANCZOS
        img_r = self.original_image.resize((dw, dh), interp)
        self.tk_image = ImageTk.PhotoImage(img_r)
        self.canvas.create_image(ox, oy, anchor=tk.NW, image=self.tk_image,
                                  tags=("main_img",))

    def _update_thumb(self):
        if self.original_image is None:
            self.thumb_label.config(image="", text="无图片")
            return
        t = self.original_image.copy()
        t.thumbnail(THUMBNAIL_SIZE, Image.Resampling.LANCZOS)
        self._thumb_tk = ImageTk.PhotoImage(t)
        self.thumb_label.config(image=self._thumb_tk, text="")

    def _update_info(self):
        if self.original_image is None:
            self.info_var.set("无图片")
            return
        w, h = self.original_image.size
        kb = 0
        if self.image_path and os.path.exists(self.image_path):
            kb = os.path.getsize(self.image_path) / 1024
        self.info_var.set(
            f"尺寸: {w} x {h} px\n"
            f"比例: {w/h:.2f}\n"
            f"文件: {os.path.basename(self.image_path or '未保存')}\n"
            f"大小: {kb:.1f} KB")

    def _enter_image_fit(self):
        if self.original_image is None:
            return
        cw = self.canvas.winfo_width() or 1
        ch = self.canvas.winfo_height() or 1
        wi, hi = self.original_image.size
        if cw <= 10 or ch <= 10:
            return
        zf = min(cw/wi, ch/hi, 1.0)
        self.zoom_level = zf
        self.pan_offset = [max(0, (cw-wi*zf)/2), max(0, (ch-hi*zf)/2)]
        self.zoom_bar.set(zf)
        self.zoom_label.config(text=f"{int(zf*100)}%")
        self._update_display()

    def _show_about(self):
        messagebox.showinfo("关于",
            f"{APP_NAME} v{APP_VERSION}\n\n"
            "轻量级科研图片编辑工具\n"
            "支持实时预览的透视矫正与透视变形\n\n"
            "Python + Pillow + NumPy + Tkinter")


# ══════════════════════════════════════════════════════
#  辅助对话框
# ══════════════════════════════════════════════════════

class CropDialog(tk.Toplevel):
    def __init__(self, parent, image, callback):
        super().__init__(parent)
        self.title("矩形裁剪 — 拖动框选")
        self.image = image
        self.callback = callback
        self.rect = None
        self.sx = self.sy = 0

        sw, sh = self.winfo_screenwidth()*0.7, self.winfo_screenheight()*0.7
        w, h = image.size
        r = min(sw/w, sh/h, 1.0)
        dw, dh = int(w*r), int(h*r)
        self.ratio = r

        self.canvas = tk.Canvas(self, width=dw, height=dh, bg="#333", cursor="crosshair")
        self.canvas.pack()
        self._tk = ImageTk.PhotoImage(image.resize((dw, dh), Image.Resampling.LANCZOS))
        self.canvas.create_image(0, 0, anchor=tk.NW, image=self._tk)

        self.canvas.bind("<ButtonPress-1>", self._press)
        self.canvas.bind("<B1-Motion>", self._drag)

        f = ttk.Frame(self)
        f.pack(pady=5)
        ttk.Button(f, text="确认裁剪", command=self._apply).pack(side=tk.LEFT, padx=5)
        ttk.Button(f, text="取消", command=self.destroy).pack(side=tk.LEFT, padx=5)

        self.grab_set()
        self.transient(parent)
        self.wait_window()

    def _press(self, e):
        self.sx, self.sy = e.x, e.y
        if self.rect:
            self.canvas.delete(self.rect)

    def _drag(self, e):
        if self.rect:
            self.canvas.delete(self.rect)
        self.rect = self.canvas.create_rectangle(
            self.sx, self.sy, e.x, e.y, outline="#00FF00", width=2, dash=(4,2))

    def _apply(self):
        if self.rect is None:
            messagebox.showinfo("提示", "请先拖动鼠标框选区域")
            return
        c = self.canvas.coords(self.rect)
        if len(c) < 4:
            return
        x1, y1, x2, y2 = min(c[0],c[2]), min(c[1],c[3]), max(c[0],c[2]), max(c[1],c[3])
        r = self.ratio
        box = (int(x1/r), int(y1/r), int(x2/r), int(y2/r))
        box = (max(0,box[0]), max(0,box[1]), min(self.image.size[0],box[2]),
               min(self.image.size[1],box[3]))
        if box[2]-box[0] < 5 or box[3]-box[1] < 5:
            messagebox.showinfo("提示", "选择区域太小")
            return
        self.destroy()
        self.callback(box)


class ResizeDialog(tk.Toplevel):
    def __init__(self, parent, w, h, callback):
        super().__init__(parent)
        self.title("调整大小")
        self.callback = callback
        self.ow, self.oh = w, h
        self.lock = tk.BooleanVar(value=True)
        self._lw, self._lh = w, h

        f = ttk.Frame(self, padding=15)
        f.pack()
        ttk.Label(f, text=f"原始: {w} x {h}").grid(row=0, column=0, columnspan=3, pady=(0,10))
        ttk.Label(f, text="宽:").grid(row=1, column=0, sticky=tk.E, padx=5)
        self.we = tk.StringVar(value=str(w))
        ttk.Spinbox(f, from_=1, to=99999, textvariable=self.we, width=8).grid(row=1, column=1, padx=5)
        ttk.Label(f, text="高:").grid(row=2, column=0, sticky=tk.E, padx=5)
        self.he = tk.StringVar(value=str(h))
        ttk.Spinbox(f, from_=1, to=99999, textvariable=self.he, width=8).grid(row=2, column=1, padx=5)
        ttk.Checkbutton(f, text="保持比例", variable=self.lock).grid(row=1, column=2, rowspan=2, padx=10)
        self.we.trace('w', lambda *a: self._on_w())
        self.he.trace('w', lambda *a: self._on_h())

        pf = ttk.LabelFrame(f, text="预设", padding=5)
        pf.grid(row=3, column=0, columnspan=3, pady=10, sticky=tk.EW)
        for i, (lb, fac) in enumerate([("50%",0.5), ("75%",0.75), ("150%",1.5), ("200%",2.0)]):
            ttk.Button(pf, text=lb, command=lambda f2=fac: self._preset(f2)).grid(row=0, column=i, padx=2)

        bf = ttk.Frame(f)
        bf.grid(row=4, column=0, columnspan=3, pady=(5,0))
        ttk.Button(bf, text="确定", command=self._apply).pack(side=tk.LEFT, padx=5)
        ttk.Button(bf, text="取消", command=self.destroy).pack(side=tk.LEFT, padx=5)
        self.grab_set()
        self.transient(parent)
        self.wait_window()

    def _preset(self, f):
        self.we.set(str(int(self.ow*f)))
        self.he.set(str(int(self.oh*f)))
        self._lw, self._lh = int(self.ow*f), int(self.oh*f)

    def _on_w(self):
        if not self.lock.get():
            return
        try:
            nw = int(self.we.get())
            self._lw = nw
            nh = int(self._lw / self.ow * self.oh)
            self.he.set(str(nh))
            self._lh = nh
        except (ValueError, ZeroDivisionError):
            pass

    def _on_h(self):
        if not self.lock.get():
            return
        try:
            nh = int(self.he.get())
            self._lh = nh
            nw = int(self._lh / self.oh * self.ow)
            self.we.set(str(nw))
            self._lw = nw
        except (ValueError, ZeroDivisionError):
            pass

    def _apply(self):
        try:
            nw, nh = int(self.we.get()), int(self.he.get())
            if nw < 1 or nh < 1:
                raise ValueError
            self.destroy()
            self.callback(nw, nh)
        except ValueError:
            messagebox.showerror("错误", "请输入有效整数尺寸")


class AdjustDialog(tk.Toplevel):
    def __init__(self, parent, mode, image, callback):
        super().__init__(parent)
        modes = {"brightness":"亮度","contrast":"对比度","saturation":"饱和度","sharpness":"锐度"}
        self.mode = mode
        self.title(f"调整{modes.get(mode, mode)}")
        self.image = image
        self.callback = callback

        f = ttk.Frame(self, padding=15)
        f.pack()
        pv = image.copy()
        pv.thumbnail((400, 300), Image.Resampling.LANCZOS)
        self._tp = ImageTk.PhotoImage(pv)
        self.pl = ttk.Label(f, image=self._tp)
        self.pl.pack(pady=(0,10))

        sf = ttk.Frame(f)
        sf.pack(fill=tk.X)
        ttk.Label(sf, text="0.1x").pack(side=tk.LEFT)
        self.sl = ttk.Scale(sf, from_=0.1, to=3.0, value=1.0,
                             orient=tk.HORIZONTAL, command=self._slide)
        self.sl.pack(side=tk.LEFT, fill=tk.X, expand=True, padx=5)
        self.vl = ttk.Label(sf, text="1.0x", width=6)
        self.vl.pack(side=tk.LEFT)

        bf = ttk.Frame(f)
        bf.pack(pady=(10,0))
        ttk.Button(bf, text="确定", command=self._apply).pack(side=tk.LEFT, padx=5)
        ttk.Button(bf, text="取消", command=self.destroy).pack(side=tk.LEFT, padx=5)
        self.grab_set()
        self.transient(parent)
        self.wait_window()

    def _slide(self, val):
        v = float(val)
        self.vl.config(text=f"{v:.1f}x")
        pv = self.image.copy()
        pv.thumbnail((400, 300), Image.Resampling.LANCZOS)
        enh = {"brightness":ImageEnhance.Brightness,"contrast":ImageEnhance.Contrast,
               "saturation":ImageEnhance.Color,"sharpness":ImageEnhance.Sharpness}
        pv = enh[self.mode](pv).enhance(v)
        self._tp = ImageTk.PhotoImage(pv)
        self.pl.config(image=self._tp)

    def _apply(self):
        v = float(self.sl.get())
        self.destroy()
        self.callback(self.mode, v)


# ─── 启动 ───────────────────────────────────────────
def main():
    root = tk.Tk()
    app = PhotoEditorApp(root)
    root.mainloop()

if __name__ == "__main__":
    main()
