"""Persistent local BYOK model configuration and Qt Settings Dialog."""

from __future__ import annotations

import json
import os
from pathlib import Path
from typing import Optional

from pydantic import BaseModel
from PySide6.QtWidgets import (
    QComboBox,
    QDialog,
    QDialogButtonBox,
    QFormLayout,
    QHBoxLayout,
    QLabel,
    QLineEdit,
    QMessageBox,
    QPushButton,
    QVBoxLayout,
    QWidget,
)

from stylepack.gui.workers import run_in_background
from stylepack.providers.base import BaseImageGenProvider, BaseVLMProvider
from stylepack.providers.gemini import (
    GeminiImageGenProvider,
    GeminiVLMProvider,
    list_gemini_models,
)
from stylepack.providers.openai_compat import (
    OpenAICompatImageGenProvider,
    OpenAICompatVLMProvider,
    list_openai_compat_models,
)
from stylepack.registry.store import default_global_home

VLM_MODEL_PRESETS: dict[str, list[str]] = {
    "gemini": [
        "gemini-2.5-flash",
        "gemini-2.5-pro",
        "gemini-3-flash-preview",
        "gemini-3-pro-preview",
    ],
    "openai": [
        "gpt-4o-mini",
        "gpt-4o",
        "gpt-4.1-mini",
        "qwen-vl-max",
    ],
    "ollama": [
        "qwen2.5vl:7b",
        "qwen2.5vl:32b",
        "llama3.2-vision",
    ],
    "none": [],
}

IMAGE_MODEL_PRESETS: dict[str, list[str]] = {
    "gemini": [
        "gemini-3.1-flash-image",
        "gemini-2.5-flash-image",
        "gemini-3-pro-image",
        "gemini-3.1-flash-lite-image",
        "gemini-3.1-flash-image-preview",
    ],
    "openai": [
        "gpt-image-1",
        "dall-e-3",
    ],
    "none": [],
}


class GuiModelConfig(BaseModel):
    vlm_provider: str = "gemini"  # "gemini" | "openai" | "ollama" | "none"
    vlm_api_key: str = ""
    vlm_base_url: str = ""
    vlm_model: str = "gemini-2.5-flash"

    image_provider: str = "none"  # "none" | "gemini" | "openai"
    image_api_key: str = ""
    image_base_url: str = ""
    image_model: str = "gemini-3.1-flash-image"

    def is_vlm_ready(self) -> bool:
        if self.vlm_provider == "none":
            return False
        if self.vlm_provider == "ollama":
            return True
        if self.vlm_api_key.strip():
            return True
        if self.vlm_provider == "gemini":
            return bool(os.environ.get("GEMINI_API_KEY") or os.environ.get("GOOGLE_API_KEY"))
        if self.vlm_provider == "openai":
            return bool(os.environ.get("OPENAI_API_KEY") or os.environ.get("STYLEPACK_OPENAI_API_KEY"))
        return False

    def is_image_ready(self) -> bool:
        if self.image_provider == "none":
            return False
        if self.image_api_key.strip() or self.vlm_api_key.strip():
            return True
        if self.image_provider == "gemini":
            return bool(os.environ.get("GEMINI_API_KEY") or os.environ.get("GOOGLE_API_KEY"))
        if self.image_provider == "openai":
            return bool(os.environ.get("OPENAI_API_KEY") or os.environ.get("STYLEPACK_OPENAI_API_KEY"))
        return False

    def build_vlm_provider(self) -> BaseVLMProvider:
        if self.vlm_provider == "gemini":
            return GeminiVLMProvider(
                api_key=self.vlm_api_key.strip() or None,
                model=self.vlm_model.strip() or "gemini-2.5-flash",
                base_url=self.vlm_base_url.strip() or None,
            )
        if self.vlm_provider == "ollama":
            return OpenAICompatVLMProvider(
                api_key=self.vlm_api_key.strip() or "ollama",
                base_url=self.vlm_base_url.strip() or "http://127.0.0.1:11434/v1",
                model=self.vlm_model.strip() or "qwen2.5vl:7b",
            )
        if self.vlm_provider == "openai":
            return OpenAICompatVLMProvider(
                api_key=self.vlm_api_key.strip() or None,
                base_url=self.vlm_base_url.strip() or None,
                model=self.vlm_model.strip() or "gpt-4o-mini",
            )
        raise ValueError("尚未配置 BYOK VLM 模型，请在右上角「模型设置」中配置或使用零 Key 协作桥接。")

    def build_image_provider(self) -> Optional[BaseImageGenProvider]:
        if self.image_provider == "none":
            return None
        key = self.image_api_key.strip() or (
            self.vlm_api_key.strip() if self.image_provider == self.vlm_provider else ""
        )
        if self.image_provider == "gemini":
            return GeminiImageGenProvider(
                api_key=key or None,
                model=self.image_model.strip() or "gemini-3.1-flash-image",
                base_url=self.image_base_url.strip() or None,
            )
        if self.image_provider == "openai":
            return OpenAICompatImageGenProvider(
                api_key=key or None,
                base_url=self.image_base_url.strip() or None,
                model=self.image_model.strip() or "gpt-image-1",
            )
        return None


def config_file_path() -> Path:
    return default_global_home() / "gui_config.json"


def load_gui_config(path: Optional[Path] = None) -> GuiModelConfig:
    p = path or config_file_path()
    if p.is_file():
        try:
            return GuiModelConfig.model_validate_json(p.read_text(encoding="utf-8"))
        except Exception:
            pass
    # Sensible default from env vars if present
    if os.environ.get("GEMINI_API_KEY") or os.environ.get("GOOGLE_API_KEY"):
        return GuiModelConfig(vlm_provider="gemini", vlm_model="gemini-2.5-flash")
    if os.environ.get("OPENAI_API_KEY"):
        return GuiModelConfig(vlm_provider="openai", vlm_model="gpt-4o-mini")
    return GuiModelConfig(vlm_provider="none")


def save_gui_config(cfg: GuiModelConfig, path: Optional[Path] = None) -> Path:
    p = path or config_file_path()
    p.parent.mkdir(parents=True, exist_ok=True)
    p.write_text(
        json.dumps(cfg.model_dump(), ensure_ascii=False, indent=2) + "\n",
        encoding="utf-8",
    )
    return p


class ModelSettingsDialog(QDialog):
    """Dialog for configuring BYOK VLM and optional Round-Trip ImageGen providers."""

    def __init__(self, cfg: GuiModelConfig, parent: Optional[QWidget] = None) -> None:
        super().__init__(parent)
        self.setWindowTitle("模型配置（BYOK / 本地 Ollama）")
        self.setMinimumWidth(560)
        self._cfg = cfg.model_copy(deep=True)
        self._active_workers: list[object] = []

        root = QVBoxLayout(self)
        root.setSpacing(12)

        intro = QLabel(
            "本地 CV 测量、WCAG 配色预览、参数调优与 Prompt 编译均无需 Key。\n"
            "如需在窗口内一键执行 VLM 语义提取或自动 Round-Trip 测试生图，请配置下方协议（留空则自动读取系统环境变量），"
            "可点「拉取可用模型」直接列出当前 Key 真实可用的模型 ID。"
        )
        intro.setObjectName("MutedLabel")
        intro.setWordWrap(True)
        root.addWidget(intro)

        # VLM Section
        vlm_hdr = QHBoxLayout()
        vlm_title = QLabel("1. VLM 语义提取 / 评审模型")
        vlm_title.setObjectName("SectionHeader")
        self.fetch_vlm_btn = QPushButton("拉取可用模型")
        self.fetch_vlm_btn.setObjectName("AccentOutlineBtn")
        self.fetch_vlm_btn.clicked.connect(lambda: self._fetch_models(for_image=False))
        vlm_hdr.addWidget(vlm_title)
        vlm_hdr.addStretch(1)
        vlm_hdr.addWidget(self.fetch_vlm_btn)
        root.addLayout(vlm_hdr)

        form_vlm = QFormLayout()
        self.vlm_provider = QComboBox()
        self.vlm_provider.addItems(["none", "gemini", "openai", "ollama"])
        self.vlm_provider.setCurrentText(self._cfg.vlm_provider)
        self.vlm_provider.currentTextChanged.connect(self._on_vlm_provider_changed)

        self.vlm_model = QComboBox()
        self.vlm_model.setEditable(True)
        self._populate_combo(self.vlm_model, VLM_MODEL_PRESETS.get(self._cfg.vlm_provider, []), self._cfg.vlm_model)

        self.vlm_base_url = QLineEdit(self._cfg.vlm_base_url)
        self.vlm_base_url.setPlaceholderText("默认官方地址，或填写 OpenRouter / Ollama / 国内兼容地址")

        key_row = QHBoxLayout()
        self.vlm_key = QLineEdit(self._cfg.vlm_api_key)
        self.vlm_key.setEchoMode(QLineEdit.EchoMode.Password)
        self.vlm_key.setPlaceholderText("留空将自动读取 GEMINI_API_KEY / OPENAI_API_KEY")
        toggle_vlm_key = QPushButton("显示")
        toggle_vlm_key.setCheckable(True)
        toggle_vlm_key.toggled.connect(
            lambda checked: self.vlm_key.setEchoMode(
                QLineEdit.EchoMode.Normal if checked else QLineEdit.EchoMode.Password
            )
        )
        key_row.addWidget(self.vlm_key, 1)
        key_row.addWidget(toggle_vlm_key)

        form_vlm.addRow("协议类型:", self.vlm_provider)
        form_vlm.addRow("模型名称:", self.vlm_model)
        form_vlm.addRow("API Key:", key_row)
        form_vlm.addRow("Base URL:", self.vlm_base_url)
        root.addLayout(form_vlm)

        # Image Gen Section
        img_hdr = QHBoxLayout()
        img_title = QLabel("2. Round-Trip 自动测试生图模型（可选）")
        img_title.setObjectName("SectionHeader")
        self.fetch_img_btn = QPushButton("拉取可用生图模型")
        self.fetch_img_btn.setObjectName("AccentOutlineBtn")
        self.fetch_img_btn.clicked.connect(lambda: self._fetch_models(for_image=True))
        img_hdr.addWidget(img_title)
        img_hdr.addStretch(1)
        img_hdr.addWidget(self.fetch_img_btn)
        root.addLayout(img_hdr)

        form_img = QFormLayout()
        self.img_provider = QComboBox()
        self.img_provider.addItems(["none", "gemini", "openai"])
        self.img_provider.setCurrentText(self._cfg.image_provider)
        self.img_provider.currentTextChanged.connect(self._on_img_provider_changed)

        self.img_model = QComboBox()
        self.img_model.setEditable(True)
        self._populate_combo(self.img_model, IMAGE_MODEL_PRESETS.get(self._cfg.image_provider, []), self._cfg.image_model)

        self.img_base_url = QLineEdit(self._cfg.image_base_url)
        self.img_base_url.setPlaceholderText("留空使用默认地址")
        self.img_key = QLineEdit(self._cfg.image_api_key)
        self.img_key.setEchoMode(QLineEdit.EchoMode.Password)
        self.img_key.setPlaceholderText("同协议时可留空复用上方 VLM Key")

        form_img.addRow("生图协议:", self.img_provider)
        form_img.addRow("生图模型:", self.img_model)
        form_img.addRow("API Key:", self.img_key)
        form_img.addRow("Base URL:", self.img_base_url)
        root.addLayout(form_img)

        self.fetch_status = QLabel("")
        self.fetch_status.setObjectName("MutedLabel")
        root.addWidget(self.fetch_status)

        buttons = QDialogButtonBox(
            QDialogButtonBox.StandardButton.Save | QDialogButtonBox.StandardButton.Cancel
        )
        buttons.accepted.connect(self.accept)
        buttons.rejected.connect(self.reject)
        root.addWidget(buttons)

    @staticmethod
    def _populate_combo(combo: QComboBox, items: list[str], current_text: str) -> None:
        combo.blockSignals(True)
        combo.clear()
        merged = list(dict.fromkeys(([current_text] if current_text.strip() else []) + items))
        combo.addItems(merged)
        combo.setCurrentText(current_text)
        combo.blockSignals(False)

    def _on_vlm_provider_changed(self, provider: str) -> None:
        presets = VLM_MODEL_PRESETS.get(provider, [])
        default_m = presets[0] if presets else ""
        self._populate_combo(self.vlm_model, presets, default_m)
        if provider == "ollama" and not self.vlm_base_url.text().strip():
            self.vlm_base_url.setText("http://127.0.0.1:11434/v1")

    def _on_img_provider_changed(self, provider: str) -> None:
        presets = IMAGE_MODEL_PRESETS.get(provider, [])
        default_m = presets[0] if presets else ""
        self._populate_combo(self.img_model, presets, default_m)

    def _fetch_models(self, for_image: bool) -> None:
        provider = self.img_provider.currentText() if for_image else self.vlm_provider.currentText()
        if provider == "none":
            QMessageBox.information(self, "请先选择协议", "请先将协议切换为 gemini / openai / ollama。")
            return

        if for_image:
            key = self.img_key.text().strip() or (
                self.vlm_key.text().strip() if provider == self.vlm_provider.currentText() else ""
            )
            base_url = self.img_base_url.text().strip() or (
                self.vlm_base_url.text().strip() if provider == self.vlm_provider.currentText() else ""
            )
        else:
            key = self.vlm_key.text().strip()
            base_url = self.vlm_base_url.text().strip()

        btn = self.fetch_img_btn if for_image else self.fetch_vlm_btn
        btn.setEnabled(False)
        self.fetch_status.setText(f"正在从 {provider} 拉取当前 Key 可用模型列表...")

        def _job() -> list[str]:
            if provider == "gemini":
                return list_gemini_models(api_key=key or None, base_url=base_url or None)
            if provider == "ollama":
                return list_openai_compat_models(
                    api_key=key or "ollama",
                    base_url=base_url or "http://127.0.0.1:11434/v1",
                )
            return list_openai_compat_models(api_key=key or None, base_url=base_url or None)

        def _done(models: list[str]) -> None:
            if not models:
                self.fetch_status.setText("未获取到模型列表。")
                return
            if for_image:
                # Prioritize image-capable models at the top of the dropdown
                img_first = [m for m in models if any(k in m.lower() for k in ("image", "imagen", "dall", "flux"))]
                ordered = img_first + [m for m in models if m not in img_first]
                chosen = img_first[0] if img_first else ordered[0]
                self._populate_combo(self.img_model, ordered, chosen)
                self.fetch_status.setText(f"已拉取 {len(models)} 个模型（其中 {len(img_first)} 个生图相关模型已置顶）")
            else:
                vlm_first = [m for m in models if "embed" not in m.lower() and "aqa" not in m.lower()]
                ordered = vlm_first + [m for m in models if m not in vlm_first]
                cur = self.vlm_model.currentText().strip()
                chosen = cur if cur in ordered else ordered[0]
                self._populate_combo(self.vlm_model, ordered, chosen)
                self.fetch_status.setText(f"已拉取 {len(models)} 个可用模型，可在下拉框直接选择")

        def _err(msg: str) -> None:
            self.fetch_status.setText(f"拉取失败：{msg.splitlines()[0]}")

        def _fin() -> None:
            btn.setEnabled(True)

        worker = run_in_background(_job, _done, _err, _fin)
        self._active_workers.append(worker)

    def get_config(self) -> GuiModelConfig:
        return GuiModelConfig(
            vlm_provider=self.vlm_provider.currentText(),
            vlm_api_key=self.vlm_key.text().strip(),
            vlm_base_url=self.vlm_base_url.text().strip(),
            vlm_model=self.vlm_model.currentText().strip(),
            image_provider=self.img_provider.currentText(),
            image_api_key=self.img_key.text().strip(),
            image_base_url=self.img_base_url.text().strip(),
            image_model=self.img_model.currentText().strip(),
        )
