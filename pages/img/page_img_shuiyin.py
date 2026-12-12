from PIL import Image, ImageFont, ImageDraw
from PySide6.QtCore import QByteArray, QBuffer, QIODevice, Qt, QDir, QObject, Signal, QThread, QCoreApplication
from PySide6.QtGui import QColor, QIntValidator, QPixmap
from PySide6.QtWidgets import (QWidget, QLabel, QHBoxLayout, QGroupBox, QVBoxLayout, QLineEdit,
                               QPushButton, QColorDialog, QComboBox, QFileDialog, QPlainTextEdit,
                               QMessageBox, QSpinBox, )
import os
from pathlib import Path

class ShuiYin(QObject):
    progress = Signal(str)
    finished = Signal(str)

    def run(self, get_data):
        status=get_data["status"]
        if status != "success":
            self.progress.emit(f"⚠️配置信息填写错误")
            return
        get_img_path = Path(get_data["get_img_path"])
        if not get_img_path.is_dir():
            self.progress.emit(f"⚠️请选择存有图片的文件夹")
            return
        save_img_path = Path(get_data["save_img_path"])
        save_img_path.mkdir(parents=True, exist_ok=True)
        if not save_img_path.is_dir():
            self.progress.emit(f"⚠️存储路径不是文件夹")
            return
        image_exts = {".png", ".jpg", ".jpeg", ".bmp", ".webp"}
        images = [
            p for p in get_img_path.iterdir()
            if p.is_file() and p.suffix.lower() in image_exts
        ]

        if len(images) <1:
            self.progress.emit(f"⚠️选择的文件夹下没有图片")
            return

        for image_path in images:
            try:
                base = Image.open(image_path).convert("RGBA")
            except Exception as e:
                self.progress.emit(f"{image_path.name} 处理失败：{e}")
                return
            W, H = base.size
            font_path = get_data.get("font_family", "msyh.ttc")
            font_size = get_data.get("font_size", 30)
            font = ImageFont.truetype(font_path, font_size)
            tmp_draw = ImageDraw.Draw(Image.new("RGBA", (1, 1)))
            text = get_data.get("plain_text", "")
            bbox = tmp_draw.textbbox((0, 0), text, font=font)
            text_w = bbox[2] - bbox[0]
            text_h = bbox[3] - bbox[1]

            pad = 1  # 旋转留白
            layer_w = text_w + pad * 2
            layer_h = text_h + pad * 2
            text_layer = Image.new("RGBA", (layer_w, layer_h), (0, 0, 0, 0))
            layer_draw = ImageDraw.Draw(text_layer)
            qcolor = get_data.get("set_color", QColor(255, 255, 255))
            r = qcolor.red()
            g = qcolor.green()
            b = qcolor.blue()
            opacity = get_data.get("watermark_opacity", 80)
            # 2. 0-100 透明度 -> 0-255 alpha
            alpha = int(opacity / 100 * 255)

            # 3. 组装成 Pillow 需要的 RGBA 元组
            fill = (r, g, b, alpha)

            # 在图层中心绘制文字（减去 bbox 偏移，保证居中）
            layer_draw.text(
                (pad - bbox[0], pad - bbox[1]),
                text,
                font=font,
                fill=fill,
            )
            rotation = get_data.get("watermark_rotation", 0)
            # 4. 旋转图层（expand=True 保证旋转后不裁切）
            if rotation != 0:
                text_layer = text_layer.rotate(rotation, expand=True, resample=Image.BICUBIC)

            rw, rh = text_layer.size
            position = get_data.get("watermark_position", 0)
            watermark_padding_x = get_data.get("watermark_padding_x", 10)
            watermark_padding_y = get_data.get("watermark_padding_y", 10)
            # 5. 根据位置和边距计算粘贴坐标（左上角）
            if position == 0:
                x, y = watermark_padding_x, watermark_padding_y
            elif position == 1:
                x, y = int(W - rw - watermark_padding_x), watermark_padding_y
            elif position == 2:
                x, y = watermark_padding_x, H - rh - watermark_padding_y
            elif position == 3:
                x, y = W - rw - watermark_padding_x, H - rh - watermark_padding_y
            else:
                raise ValueError(f"未知位置: {position}")

            # 6. 用 alpha_composite 合成（保留文字透明度）
            base.alpha_composite(text_layer, (x, y))
            name=image_path.stem
            base.save(save_img_path / f"{name}_new.png")

            self.progress.emit(f"{name}完成")

        self.finished.emit("over")


class Ui_page(QWidget):
    def __init__(self, /):
        super().__init__()

        self.layout = QHBoxLayout()
        self.group_box = QGroupBox()
        self.group_box.setTitle("配置水印参数")
        self.group_box.setFixedWidth(400)
        self.config_lay = QVBoxLayout()

        self.config_get_lay = QHBoxLayout()
        self.cfg_get_label = QLabel("图片目录：")
        self.cfg_get_input = QLineEdit()
        self.cfg_get_input.setPlaceholderText("图片所在的文件夹")
        self.cfg_get_btn = QPushButton("📂 选择位置")
        self.cfg_get_btn.clicked.connect(self.open_get_picker)
        self.config_get_lay.addWidget(self.cfg_get_label)
        self.config_get_lay.addWidget(self.cfg_get_input)
        self.config_get_lay.addWidget(self.cfg_get_btn)

        self.config_watermark_position_lay = QHBoxLayout()
        self.cfg_w_p_label = QLabel("水印位置：")
        self.cfg_w_p_combo = QComboBox()
        self.cfg_w_p_combo.addItems(["左上", "右上", "左下", "右下"])

        self.cfg_w_p_combo.setStyleSheet("""
            QComboBox {
                combobox-popup: 0;
            }
        """)
        self.config_watermark_position_lay.addWidget(self.cfg_w_p_label)
        self.config_watermark_position_lay.addWidget(self.cfg_w_p_combo, 1)

        self.config_padding_lay = QHBoxLayout()
        self.cfg_padding_label = QLabel("水印边距：")
        self.cfg_padding_w_input = QLineEdit(placeholderText="10")
        self.cfg_padding_w_input.setToolTip("水印距左边或右边的水平距离")
        validator = QIntValidator()
        self.cfg_padding_w_input.setValidator(validator)
        self.cfg_padding_label1 = QLabel(";")
        self.cfg_padding_h_input = QLineEdit(placeholderText="10")
        self.cfg_padding_h_input.setToolTip("水印距顶边或底边的垂直距离")
        self.cfg_padding_h_input.setValidator(validator)
        self.config_padding_lay.addWidget(self.cfg_padding_label)
        self.config_padding_lay.addWidget(self.cfg_padding_w_input)
        self.config_padding_lay.addWidget(self.cfg_padding_label1)
        self.config_padding_lay.addWidget(self.cfg_padding_h_input)

        self.config_watermark_opacity_lay = QHBoxLayout()
        self.cfg_w_o_label = QLabel("水印透明：")
        self.opacity_spin = QSpinBox()
        self.opacity_spin.setRange(0, 100)
        self.opacity_spin.setSuffix(" %")
        self.opacity_spin.setValue(80)
        self.opacity_spin.setToolTip("0-100")
        self.config_watermark_opacity_lay.addWidget(self.cfg_w_o_label)
        self.config_watermark_opacity_lay.addWidget(self.opacity_spin, 1)

        self.config_watermark_rotation_lay = QHBoxLayout()
        self.cfg_w_r_label = QLabel("水印偏转：")
        self.cfg_w_r_spin = QSpinBox()
        self.cfg_w_r_spin.setRange(-180, 180)
        self.cfg_w_r_spin.setSuffix(" °")
        self.cfg_w_r_spin.setValue(0)
        self.cfg_w_r_spin.setToolTip("-180到180")
        self.config_watermark_rotation_lay.addWidget(self.cfg_w_r_label)
        self.config_watermark_rotation_lay.addWidget(self.cfg_w_r_spin, 1)

        self.config_font_family_lay = QHBoxLayout()
        self.cfg_f_f_label = QLabel("字体风格：")
        self.cfg_f_f_combo = QComboBox()
        self.cfg_f_f_combo.setMaxVisibleItems(10)

        self.cfg_f_f_combo.setStyleSheet("""
            QComboBox {
                combobox-popup: 0;
            }
        """)
        self.config_font_family_lay.addWidget(self.cfg_f_f_label)
        self.config_font_family_lay.addWidget(self.cfg_f_f_combo, 1)

        self.config_font_size_lay = QHBoxLayout()
        self.cfg_f_s_label = QLabel("字体大小：")
        self.cfg_f_s_input = QLineEdit(placeholderText="请输入字体大小（仅支持数字）")
        self.cfg_f_s_input.setValidator(validator)
        self.config_font_size_lay.addWidget(self.cfg_f_s_label)
        self.config_font_size_lay.addWidget(self.cfg_f_s_input)

        self.config_font_color_lay = QHBoxLayout()
        self.cfg_f_c_label = QLabel("字体颜色：")
        self.cfg_f_c_input = QLineEdit()
        self.cfg_f_c_input.setPlaceholderText("支持16进制和颜色单词")

        self.cfg_f_c_btn = QPushButton("🎨 打开调色盘")
        self.cfg_f_c_btn.clicked.connect(self.open_color_picker_f_c)

        self.config_font_color_lay.addWidget(self.cfg_f_c_label)
        self.config_font_color_lay.addWidget(self.cfg_f_c_input)
        self.config_font_color_lay.addWidget(self.cfg_f_c_btn)

        self.config_save_lay = QHBoxLayout()
        self.cfg_save_label = QLabel("存储目录：")
        self.cfg_save_input = QLineEdit()
        self.cfg_save_input.setPlaceholderText("新的图片存哪里")
        self.cfg_save_btn = QPushButton("📂 选择位置")
        self.cfg_save_btn.clicked.connect(self.open_save_picker)
        self.config_save_lay.addWidget(self.cfg_save_label)
        self.config_save_lay.addWidget(self.cfg_save_input)
        self.config_save_lay.addWidget(self.cfg_save_btn)

        self.text_label = QLabel("水印内容：")
        self.text_plain_edit = QPlainTextEdit("请将要添加的水印内容放这里")

        self.save_btn = QPushButton("💾 批量生成")

        self.status_label = QLabel("任务未开始")

        self.config_lay.addLayout(self.config_get_lay)
        self.config_lay.addLayout(self.config_watermark_position_lay)
        self.config_lay.addLayout(self.config_padding_lay)
        self.config_lay.addLayout(self.config_watermark_opacity_lay)
        self.config_lay.addLayout(self.config_watermark_rotation_lay)
        self.config_lay.addLayout(self.config_font_family_lay)
        self.config_lay.addLayout(self.config_font_size_lay)
        self.config_lay.addLayout(self.config_font_color_lay)
        self.config_lay.addLayout(self.config_save_lay)
        self.config_lay.addWidget(self.text_label)
        self.config_lay.addWidget(self.text_plain_edit)
        self.config_lay.addWidget(self.save_btn)

        self.config_lay.addStretch()
        self.config_lay.addWidget(self.status_label)
        self.group_box.setLayout(self.config_lay)

        self.img_box = QGroupBox()
        self.img_box.setTitle("预览")
        self.img_layout = QHBoxLayout()
        self.show_label = QLabel()

        self.img_layout.addStretch()
        self.img_layout.addWidget(self.show_label)
        self.img_layout.addStretch()
        self.img_box.setLayout(self.img_layout)

        self.layout.addWidget(self.group_box)
        self.layout.addWidget(self.img_box)
        self.setLayout(self.layout)

        self.cfg_f_f_add_item()

        self.save_btn.clicked.connect(self.save_img)
        self.cfg_get_input.textChanged.connect(self.show_img)
        self.cfg_w_p_combo.currentIndexChanged.connect(self.show_img)
        self.cfg_padding_w_input.textChanged.connect(self.show_img)
        self.cfg_padding_h_input.textChanged.connect(self.show_img)
        self.opacity_spin.textChanged.connect(self.show_img)
        self.cfg_w_r_spin.textChanged.connect(self.show_img)
        self.cfg_f_f_combo.currentTextChanged.connect(self.show_img)
        self.cfg_f_s_input.textChanged.connect(self.show_img)
        self.cfg_f_c_input.textChanged.connect(self.show_img)
        #
        self.text_plain_edit.textChanged.connect(self.show_img)

    def open_color_picker_f_c(self):
        # 打开颜色选择器 设置字体颜色
        init_color = self.cfg_f_c_input.text()
        q_init_color = QColor(init_color)
        q_init_color_isValid = q_init_color.isValid()
        if q_init_color_isValid:
            color = QColorDialog.getColor(q_init_color, parent=self)
        else:
            color = QColorDialog.getColor(parent=self)
        if color.isValid():
            hex_color = color.name()
            self.cfg_f_c_input.setText(hex_color)

    def open_save_picker(self):
        # 设置存储位置
        folder_path = QFileDialog.getExistingDirectory(
            self,
            "选择文件夹",
            QDir.homePath(),  # 默认打开用户主目录
            QFileDialog.ShowDirsOnly | QFileDialog.DontResolveSymlinks
        )
        if folder_path:
            self.cfg_save_input.setText(folder_path)

    def open_get_picker(self):
        # 设置获取图片的文件夹
        folder_path = QFileDialog.getExistingDirectory(
            self,
            "选择文件夹",
            QDir.homePath(),  # 默认打开用户主目录
            QFileDialog.ShowDirsOnly | QFileDialog.DontResolveSymlinks
        )
        if folder_path:
            self.cfg_get_input.setText(folder_path)

    def cfg_f_f_add_item(self):
        # 将字体风格列表映射到下拉框
        path = "C:\Windows\Fonts"
        all_font_family = []
        files = os.listdir(path)
        for file in files:
            if file.endswith(".ttc") or file.endswith(".ttf"):
                all_font_family.append(file)

        self.cfg_f_f_combo.addItems(all_font_family)
        if "msyh.ttc" in all_font_family:
            self.cfg_f_f_combo.setCurrentText("msyh.ttc")

    def show_img(self):
        # 展示图片
        result = self.create_img()
        if result["status"]=="fail":
            print(f'生成图片错误，错误信息为：{result["msg"]}')
            return
        img=result.get("img")
        if img == None:
            return
        byte_array = QByteArray()
        buffer = QBuffer(byte_array)
        buffer.open(QIODevice.OpenModeFlag(2))

        img.save(buffer, "PNG")

        buffer.close()

        pixmap = QPixmap()
        pixmap.loadFromData(byte_array)
        scaled = pixmap.scaled(600, 600, Qt.KeepAspectRatio, Qt.SmoothTransformation)
        self.show_label.setPixmap(scaled)

    def get_info(self):
        # 获取配置参数
        get_img_path = self.cfg_get_input.text()
        if not get_img_path:
            return {
                "status": "fail",
                "msg": "图片路径未配置"
            }
        watermark_position = self.cfg_w_p_combo.currentIndex()
        watermark_padding_x = self.cfg_padding_w_input.text()
        watermark_padding_y = self.cfg_padding_h_input.text()
        if not watermark_padding_x:
            watermark_padding_x = 10
        watermark_padding_x = int(watermark_padding_x)
        if not watermark_padding_y:
            watermark_padding_y = 10
        watermark_padding_y = int(watermark_padding_y)
        watermark_opacity = self.opacity_spin.value()
        watermark_rotation = self.cfg_w_r_spin.value()
        font_family = self.cfg_f_f_combo.currentText()
        if font_family == "":
            font_family = "msyh.ttc"

        font_size = self.cfg_f_s_input.text()
        if font_size == "":
            font_size = 30
        font_size = int(font_size)
        font_color = self.cfg_f_c_input.text()
        if font_color == "":
            font_color = "#000000"
        set_color = QColor(font_color)
        if not set_color.isValid():
            return {"status": "fail", "msg": "颜色设置错误"}

        save_img_path = self.cfg_save_input.text()
        if not save_img_path:
            save_img_path=get_img_path

        plain_text = self.text_plain_edit.toPlainText()

        datas = {
            "get_img_path": get_img_path,
            "watermark_position": watermark_position,
            "watermark_padding_x": watermark_padding_x,
            "watermark_padding_y": watermark_padding_y,
            "watermark_opacity": watermark_opacity,
            "watermark_rotation": watermark_rotation,
            "font_family": font_family,
            "font_size": font_size,
            "set_color": set_color,
            "save_img_path": save_img_path,
            "plain_text": plain_text,
            "status": "success"
        }
        return datas

    def create_img(self):
        # 创建图片
        get_data = self.get_info()

        if get_data["status"] == "fail":
            return {
                "status":"fail",
                "msg":get_data["msg"]
            }
        get_img_path=get_data.get("get_img_path")
        folder = Path(get_img_path)
        if not folder.is_dir():
            return {
                "status": "fail",
                "msg": "选择的路径不是文件夹"
            }
        image_exts = {".png", ".jpg", ".jpeg", ".bmp", ".webp"}
        images = sorted(
            p for p in folder.iterdir()
            if p.is_file() and p.suffix.lower() in image_exts
        )
        if len(images)>0:
            image_path=images[0]
        else:
            return {
                "status": "fail",
                "msg": "当前目录下没有图片"
            }

        base = Image.open(image_path).convert("RGBA")
        W, H = base.size
        font_path=get_data.get("font_family","msyh.ttc")
        font_size=get_data.get("font_size",30)
        font = ImageFont.truetype(font_path, font_size)
        tmp_draw = ImageDraw.Draw(Image.new("RGBA", (1, 1)))
        text=get_data.get("plain_text","")
        bbox = tmp_draw.textbbox((0, 0), text, font=font)
        text_w = bbox[2] - bbox[0]
        text_h = bbox[3] - bbox[1]

        pad = 1  # 旋转留白
        layer_w = text_w + pad * 2
        layer_h = text_h + pad * 2
        text_layer = Image.new("RGBA", (layer_w, layer_h), (0, 0, 0, 0))
        layer_draw = ImageDraw.Draw(text_layer)
        qcolor=get_data.get("set_color",QColor(255, 255, 255))
        r = qcolor.red()
        g = qcolor.green()
        b = qcolor.blue()
        opacity=get_data.get("watermark_opacity",80)
        # 2. 0-100 透明度 -> 0-255 alpha
        alpha = int(opacity / 100 * 255)

        # 3. 组装成 Pillow 需要的 RGBA 元组
        fill = (r, g, b, alpha)

        # 在图层中心绘制文字（减去 bbox 偏移，保证居中）
        layer_draw.text(
            (pad - bbox[0], pad - bbox[1]),
            text,
            font=font,
            fill=fill,
        )
        rotation=get_data.get("watermark_rotation",0)
        # 4. 旋转图层（expand=True 保证旋转后不裁切）
        if rotation != 0:
            text_layer = text_layer.rotate(rotation, expand=True, resample=Image.BICUBIC)

        rw, rh = text_layer.size
        position=get_data.get("watermark_position",0)
        watermark_padding_x=get_data.get("watermark_padding_x",10)
        watermark_padding_y=get_data.get("watermark_padding_y",10)
        # 5. 根据位置和边距计算粘贴坐标（左上角）
        if position == 0:
            x, y = watermark_padding_x, watermark_padding_y
        elif position == 1:
            x, y = int(W - rw - watermark_padding_x), watermark_padding_y
        elif position == 2:
            x, y = watermark_padding_x, H - rh - watermark_padding_y
        elif position == 3:
            x, y = W - rw - watermark_padding_x, H - rh - watermark_padding_y
        else:
            raise ValueError(f"未知位置: {position}")

        # 6. 用 alpha_composite 合成（保留文字透明度）
        base.alpha_composite(text_layer, (x, y))

        return {
            "status":"success",
            "img":base
        }

    def save_img(self):
        # 存储图片 这里开始任务
        save_path = self.cfg_save_input.text()
        if save_path == "":
            QMessageBox.warning(self, "警告", "未设置存储位置")
            return
        if not os.path.isdir(save_path):
            QMessageBox.warning(self, "警告", "文件夹路径无效")
            return

        datas = self.get_info()
        self.thread = QThread()
        self.processor = ShuiYin()
        self.processor.moveToThread(self.thread)
        self.thread.started.connect(lambda: self.processor.run(datas), Qt.DirectConnection)

        self.processor.progress.connect(self.status_update)
        self.processor.finished.connect(self.thread.quit)
        self.processor.finished.connect(self.processor_finished)
        self.thread.finished.connect(self.thread.deleteLater)

        self.thread.start()

    def status_update(self, show_text):
        self.status_label.setText(f"任务进行中：{show_text}")
        # QApplication.processEvents()

    def processor_finished(self):
        self.status_label.setText(f"✅️ 任务完成")
