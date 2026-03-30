# 💡 AI 资产自动化平台 (Fal/Meshy/Blender/Feishu Workflow)

[![Python 3.x](https://img.shields.io/badge/Python-3.8%2B-blue)](https://www.python.org/)
[![Streamlit](https://img.shields.io/badge/Streamlit-App-red)](https://streamlit.io/)

本项目提供了一个基于 **Streamlit** 的可视化界面，用于统一管理和执行 AI 图像编辑 (Fal/Nano)、3D 模型生成 (Meshy)、Blender 批量导入以及飞书表格上传的自动化工作流。

---

## 🚀 快速开始

### 1. 克隆项目与文件准备

首先，确保您的项目结构如下，并将所有脚本文件移动到 `scripts/` 文件夹内：

### 2. 安装依赖

#### 方式一：使用 uv（推荐 ⚡ 极速）

`uv` 是一个用 Rust 编写的极速 Python 包管理器，可以显著加快依赖安装速度（通常比 pip 快 10-100 倍）。

**安装 uv：**
```bash
# Windows (PowerShell)
powershell -ExecutionPolicy ByPass -c "irm https://astral.sh/uv/install.ps1 | iex"

# macOS/Linux
curl -LsSf https://astral.sh/uv/install.sh | sh
```

**使用 uv 安装依赖：**
```powershell
# 方式一：使用 requirements.txt（推荐，最简单）
uv pip install -r requirements.txt

# 方式二：使用 pyproject.toml（需要先修复构建配置）
# uv sync
```

**运行脚本：**
```powershell
# 运行 Streamlit 应用
uv run streamlit run streamlit.py
```

**uv 的优势：**
- ⚡ **极速安装**：比 pip 快 10-100 倍
- 🔒 **自动锁定**：生成 `uv.lock` 确保依赖版本一致
- 🎯 **自动管理虚拟环境**：无需手动创建和激活
- 📦 **统一管理**：替代 pip、virtualenv、poetry 等多个工具

#### 方式二：传统方式（使用 pip）

在项目根目录下，创建一个隔离的 Python 环境：

```powershell
# 创建虚拟环境 (名为 venv)
python -m venv venv 

# 激活虚拟环境
# Windows:
.\venv\Scripts\activate
# macOS/Linux:
source venv/bin/activate

pip install -r requirements.txt
```

### 3. 运行应用

#### 方式一：使用 uv（推荐 ⚡）

**推荐方式：直接在虚拟环境中运行（最简单）**

**第一次运行（安装依赖）：**
```powershell
# 1. 激活虚拟环境
.\.venv\Scripts\Activate.ps1

# 2. 安装依赖（如果还没安装）
uv pip install -r requirements.txt

# 3. 直接运行（无需 uv run）
streamlit run streamlit.py
```

**后续运行（依赖已安装）：**
```powershell
# 1. 激活虚拟环境
.\.venv\Scripts\Activate.ps1

# 2. 直接运行
streamlit run streamlit.py
```

**或者使用 PowerShell 的分号语法（一条命令）：**
```powershell
# PowerShell 使用分号（;）而不是 && 来连接命令
.\.venv\Scripts\Activate.ps1; streamlit run streamlit.py
```

> **注意**：`uv run` 会尝试构建包，对于脚本项目可能会出错。推荐直接在已激活的虚拟环境中运行。

#### 方式二：使用传统方式

```powershell
# 确保虚拟环境已激活
.\venv\Scripts\activate

# 运行 Streamlit 应用
streamlit run streamlit.py
```

#### 访问应用

- 浏览器会自动打开，或手动访问：`http://localhost:8501`
- 在界面中配置参数并启动工作流

### 4. 使用流程

1. **启动应用**：运行上述命令启动 Streamlit 应用
2. **配置参数**：在侧边栏配置：
   - 选择要启用的工作流（Fal、Meshy、Blender、飞书）
   - 在对应标签页填写 API Key、路径等配置
3. **启动工作流**：
   - 点击 "🚀 启动自动化工作流" 执行完整流程

### 5. 注意事项

- **端口占用**：
  - Streamlit 默认端口：`8501`
  - 如果端口被占用，Streamlit 会自动尝试下一个可用端口

- **停止应用**：
  - 在终端按 `Ctrl + C` 停止 Streamlit 应用

- **首次运行**：
  - 确保已安装所有依赖
  - 检查 API Key 和路径配置是否正确