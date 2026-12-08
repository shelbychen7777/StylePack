# StylePack

将任意参考图（1~N 张）的视觉风格提取为**标准化、去主体、跨模型可复用的 Style Pack 资产**，同时服务于：

- **AI Agent 与主流文生图模型**（Gemini Image / Imagen、GPT Image、Flux、Midjourney、SD/SDXL）
- **设计/编程类 Agent**（Web UI、PPT 幻灯片、平面海报——内置 OKLCH 空间 WCAG 2.1 对比度自动校准）
- **未来扩展槽**：Schema 原生预留 `extensions.neural_refs`（ComfyUI / IP-Adapter / Style LoRA / 视觉向量）

---

## 核心特性

1. **8 维风格解耦模型 + 提取前精准点选（v1.2 模块化专项包）**
   - 将风格拆解为 **8 个独立支柱**：媒介着色（`medium_shading`）、线条边缘（`line_edge`）、形体比例（`form_stylization`）、色彩影调（`color_value`）、光影光学（`lighting_optics`）、肌理颗粒（`texture_substrate`）、细节留白（`detail_economy`）、构图符号（`composition_motifs`）。
   - **提取前按需勾选**（支持 6 套一键预设：`full` / `line_only` / `line_and_form` / `composition_only` / `color_and_light` / `texture_medium`）。当未选择 `color_value` 时，系统自动**物理去色（灰度图喂给 VLM）+ 屏蔽 CV 原图色板 + 色彩串味 Linter 拦截**，彻底杜绝原图色彩污染，让你在复用时牢牢掌握配色主动权。
2. **纯轻量 CV 确定性测量 + VLM 语义推理混合管线**
   - 仅依赖 `Pillow + NumPy`（无 OpenCV 重依赖），在 **OKLAB/OKLCH 感知均匀色彩空间**完成色度加权 k-means++ 聚类、多图共识分析，以及 **10 项视觉与工艺指标**（平涂占比、暗色轮廓占比、细节集中度、边缘留白度、暗部/亮部色偏等）。
   - 杜绝大模型编造 HEX 色号或误判线条/着色范式。
3. **三段式双模式架构**
   - **宿主 Agent 协作模式（零额外 Key）**：通过 MCP / Skill 直接复用 Antigravity、Claude Code 等宿主多模态 Agent 的视觉能力完成看图解耦，本地引擎负责 CV 测量、强校验与编译。
   - **独立 BYOK 模式（CLI / Studio GUI）**：原生支持 Google Gemini API 与 OpenAI 兼容协议（OpenAI / OpenRouter / Qwen / DeepSeek / 本地 Ollama），支持一键拉取可用模型列表。
4. **默认静态校验闸门 + 自适应 Round-Trip 闭环验证**
   - 每次落盘自动执行：Pydantic v2 Schema 校验 → **主体泄露与色彩防串味 Linter**（拦截 `stripped_subjects` 以及无色彩专项包中漏出的 `#RRGGBB` 色号）→ **CV-语义工艺一致性校验**。
   - 按需执行 `verify`：自动挑选与源图主体正交的中性测试主体生成测试图，按专项包实际包含的维度**动态分配权重**（无色彩专项包自动跳过色彩分与 $\Delta E_{\text{OK}}$，专注评审线条/形体/构图与防泄露）。
5. **跨风格包叠加与自由控色 + 工程可用级 Design Tokens**
   - `apply` 原生支持 **叠加互补专项包**（`--overlay`，如「纯线条专项包 + 莫兰迪色彩专项包」）与 **自由补充方向**（`--custom`，复用时直接指定想要的色彩或光影）。
   - 含色彩的风格包自动进行 OKLCH WCAG 2.1 AA/AAA 对比度校准并输出 `tokens.json`、`tokens.css` 与 `design-brief.md`；无色彩专项包自动渲染中性灰度工艺卡片 `swatch.png` 并跳过色板 Token 生成。
6. **版权与 Git 友好 + 双层风格库**
   - 默认不打包原始图片，仅保留 SHA-256 指纹与程序生成的风格卡 `swatch.png`；支持 `--keep-refs` 将参考图隔离在 `refs/`（默认 `.gitignore` 且导出时自动剔除）。
   - 支持**全局用户库**（`~/.stylepack/styles/`）与**项目局部库**（`./.styles/`）双层检索与 `index.json` 精简索引。

---

## 快速安装

推荐使用 Python 3.11+（本项目在 Windows 下已基于 Python 3.12 验证）：

```powershell
cd D:\Antigravity\StylePack
python -m venv .venv
.\.venv\Scripts\python.exe -m pip install -e ".[dev,gui]"
```

### 启动原生桌面工作台（StylePack Studio）

- **免黑框双击启动**：直接双击项目根目录的 `launch_studio.bat`
- **命令行启动**：

```powershell
.\.venv\Scripts\stylepack.exe gui --project D:\Antigravity\StylePack
```

窗口内置三大工作台：① **提取台**（拖入 1~N 图实时看本地 10 项 CV 视觉与工艺指标，支持**提取前 8 维点选 / 6 套快捷预设 / 灰度防串味模式**、BYOK 一键提取与零 Key 协作桥接）、② **调优与实时预览台**（点击色块切换主强调色与极性、实时 WCAG 校准、Web UI & PPT 样张实时预览、实时防泄露与防色彩串味红绿灯校验）、③ **测试与验证台**（三方言三强度 + 5 模块开关 + **专项包叠加 & 自定义控色补充**动态 Prompt 试验台 + 并排对比与自适应闭环打分）。

---

## 使用示例

### 1. 宿主 Agent 协作模式（免配置额外 API Key）

```powershell
# 第一步：本地 CV 确定性测量并导出提取规范
.\.venv\Scripts\stylepack.exe cv .\ref1.png .\ref2.png --rubric -o cv_bundle.json

# 第二步：由多模态 Agent 结合原图与 cv_bundle.json 生成 draft.json

# 第三步：校验、WCAG 校准、多目标编译并保存 Style Pack
.\.venv\Scripts\stylepack.exe build draft.json --cv cv_bundle.json --scope local
```

### 2. 独立 BYOK 模式（CLI 一键提取）

```powershell
# Gemini 原生协议
$env:GEMINI_API_KEY = "your-key"
.\.venv\Scripts\stylepack.exe extract .\ref.png --name "雨夜霓虹胶片风" --intent "保留配色光影和颗粒，忽略构图"

# 或 OpenAI 兼容协议（OpenAI / OpenRouter / 国内多模态 / Ollama）
$env:OPENAI_API_KEY = "your-key"
$env:STYLEPACK_OPENAI_BASE_URL = "https://api.openai.com/v1"
.\.venv\Scripts\stylepack.exe extract .\ref.png --provider openai --model gpt-4o
```

### 3. 检索、动态应用与微调派生

```powershell
# 提取前精准点选：只提炼线条风格（物理灰度喂图，彻底屏蔽原图色彩）
.\.venv\Scripts\stylepack.exe extract .\ref.png --preset line_only --name "少年漫 G 笔纯线条"

# 或自由组合任意维度（例如：仅构图 + 细节留白）
.\.venv\Scripts\stylepack.exe extract .\ref.png --dims composition_motifs,detail_economy

# 复用专项包：自由指定配色，或直接叠加另一个色彩专项包
.\.venv\Scripts\stylepack.exe apply shonen-gpen-linework --subject "a ceramic teapot" --custom "莫兰迪低饱和青灰与暖米白配色，柔和晨光"
.\.venv\Scripts\stylepack.exe apply shonen-gpen-linework --overlay morandi-color-light --subject "a ceramic teapot"

# 检索风格库
.\.venv\Scripts\stylepack.exe list
.\.venv\Scripts\stylepack.exe search "胶片 暗调"

# 动态编译为不同生图方言或设计规范
.\.venv\Scripts\stylepack.exe apply neon-rain-analog --subject "a glass teapot on a wooden desk" --target natural --intensity balanced
.\.venv\Scripts\stylepack.exe apply neon-rain-analog --subject "a glass teapot on a wooden desk" --target midjourney --intensity strong --ar 16:9
.\.venv\Scripts\stylepack.exe apply neon-rain-analog --subject "AI 开发者文档首页" --target design

# 参数化微调并派生浅色变体（自动记录 parent_id 谱系并重算 WCAG）
.\.venv\Scripts\stylepack.exe refine neon-rain-analog --polarity light --as-variant neon-rain-light

# 按需闭环校验 & 便携导出（默认自动剥离 refs/ 原图）
.\.venv\Scripts\stylepack.exe verify neon-rain-analog
.\.venv\Scripts\stylepack.exe export neon-rain-analog -o neon-rain-analog.stylepack.zip
```

---

## 接入 MCP Server 与 Agent Skill

### stdio MCP Server 配置示例

```json
{
  "mcpServers": {
    "stylepack": {
      "command": "D:\\Antigravity\\StylePack\\.venv\\Scripts\\stylepack-mcp.exe",
      "args": []
    }
  }
}
```

### Agent Skill

项目内置通用 Skill：[skills/stylepack/SKILL.md](skills/stylepack/SKILL.md)，可直接复制到全局或工作区 skills 目录供 Antigravity / Claude Code 使用。

---

## Style Pack 目录结构

```text
<style-id>/
├── style.json                  # 唯一真源（Style IR）
├── STYLE.md                    # 人类与 Agent 免工具直读总览
├── swatch.png                  # 程序生成的轻量视觉色板卡（无原图）
├── targets/
│   ├── image/
│   │   ├── natural.md          # Gemini / GPT Image / Flux 模板
│   │   ├── midjourney.txt      # Midjourney 模板
│   │   └── sdxl.json           # SDXL 正负词预设
│   └── design/
│       ├── tokens.json         # W3C DTCG Design Tokens
│       ├── tokens.css          # CSS Custom Properties
│       └── design-brief.md     # UI / PPT / 海报设计落地指南
├── refs/                       # [可选] --keep-refs 时生成，默认 .gitignore 且导出剔除
└── verify/                     # [可选] verify 闭环校验报告与测试图
```

---

## 运行测试

```powershell
.\.venv\Scripts\pytest.exe -v
```
