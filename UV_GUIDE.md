# 🚀 UV 快速使用指南

## 什么是 uv？

`uv` 是由 Astral（Ruff 的开发者）用 Rust 编写的极速 Python 包管理器。它比传统的 pip 快 **10-100 倍**，可以显著加快你的开发流程。

## 📦 安装 uv

### Windows (PowerShell)
```powershell
powershell -ExecutionPolicy ByPass -c "irm https://astral.sh/uv/install.ps1 | iex"
```

### macOS / Linux
```bash
curl -LsSf https://astral.sh/uv/install.sh | sh
```

安装后，重启终端或运行：
```bash
# Windows
$env:PATH += ";$env:USERPROFILE\.cargo\bin"

# macOS/Linux
source $HOME/.cargo/env
```

## 🎯 基本使用

### 1. 安装项目依赖（自动创建虚拟环境）
```bash
uv sync
```
这会：
- 自动创建虚拟环境（`.venv`）
- 安装 `pyproject.toml` 中的所有依赖
- 生成锁定文件 `uv.lock`（确保依赖版本一致）

### 2. 运行脚本（自动使用虚拟环境）
```bash
# 运行 Streamlit 应用
uv run python streamlit.py

# 运行其他脚本
uv run python scirpts/run_meshy_task.py
```

### 3. 添加新依赖
```bash
# 添加依赖（会自动更新 pyproject.toml 和 uv.lock）
uv add package-name

# 添加开发依赖
uv add --dev pytest
```

### 4. 移除依赖
```bash
uv remove package-name
```

### 5. 更新依赖
```bash
# 更新所有依赖到最新版本
uv sync --upgrade

# 更新特定包
uv add package-name@latest
```

## ⚡ 性能对比

| 操作 | pip | uv | 提升 |
|------|-----|----|----|
| 安装依赖（首次） | ~60s | ~3s | **20x** |
| 安装依赖（缓存） | ~30s | ~1s | **30x** |
| 依赖解析 | ~10s | ~0.5s | **20x** |

## 🔧 常用命令

```bash
# 查看已安装的包
uv pip list

# 查看项目信息
uv tree

# 清理缓存
uv cache clean

# 导出为 requirements.txt（兼容性）
uv pip compile pyproject.toml -o requirements.txt
```

## 💡 优势总结

1. **极速安装**：Rust 编写，比 pip 快 10-100 倍
2. **自动管理**：无需手动创建/激活虚拟环境
3. **锁定文件**：`uv.lock` 确保团队依赖版本一致
4. **统一工具**：替代 pip、virtualenv、pip-tools 等多个工具
5. **兼容性好**：完全兼容 pip 和 PyPI

## 🆚 与传统方式对比

### 传统方式（pip + venv）
```bash
python -m venv venv
.\venv\Scripts\activate  # Windows
pip install -r requirements.txt  # 慢！
python script.py
```

### 使用 uv
```bash
uv sync  # 快！自动创建虚拟环境
uv run python script.py  # 自动使用虚拟环境
```

## 📝 注意事项

- `uv.lock` 文件应该提交到 Git（确保团队依赖一致）
- `.venv` 文件夹会被自动创建，建议添加到 `.gitignore`
- `uv` 完全兼容现有的 `requirements.txt` 和 `pyproject.toml`

## 🔗 更多资源

- [uv 官方文档](https://docs.astral.sh/uv/)
- [uv GitHub](https://github.com/astral-sh/uv)

