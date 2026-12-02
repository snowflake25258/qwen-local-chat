# 本地大模型问答 Web（Qwen2.5-1.5B + Flask 流式）

在**本地 CPU** 上跑通一个能用的问答页面：Flask 后端 + 原生前端，回复按字流式返回；同一入口可以在 `transformers` 与 `Ollama` 两条后端之间切换。

## 为什么做

想搞清楚三件平时容易含糊的事：

1. **本地推理到底有多慢、慢在哪** —— 1.5B fp32 权重大约 6 GB，每生成一个字都要把参数读一遍，瓶颈是内存带宽，不是 CPU 算力；
2. **量化能救多少** —— 同一模型换成 Ollama 的 GGUF Q4_K_M（约 1 GB）后，速度从约 2 字/秒提到 34 字/秒（约 15 倍）；
3. **流式输出怎么接** —— 不等整段生成完，逐 token 推给浏览器，首字 0.5 秒就能看见。

## 功能

- 电影评论**情感分类**：输入影评，输出「正面 / 负面」并给一句理由
- **流式输出**：字一个一个蹦出来，不用等整段
- **双后端**：默认 `transformers` 直接推理；勾选「快速模式」走 Ollama
- **解释器自愈**：启动时发现当前环境不是项目 `.venv`，自动切过去（避免 transformers 与 torch 版本错配导致进程崩溃）
- **父进程看护**：在 IDE 里点停止后子进程 2 秒内自己退出，不占着 5000 端口

## 目录

```
app.py                  Flask 后端：两条推理路径 + 流式响应 + 环境自愈
templates/index.html    前端页面（原生 HTML/JS，无构建步骤）
run.bat                 Windows 一键启动
README.md
```

## 快速开始

```bash
pip install -r requirements.txt

# 模型放本地（目录结构按 transformers 标准：config.json + *.safetensors）
set QWEN_MODEL_DIR=D:\models\Qwen2.5-1.5B-Instruct

python app.py
# 浏览器打开 http://127.0.0.1:5000
```

快速模式需要先在本地起 Ollama 并拉好模型：

```bash
ollama run qwen2.5:1.5b-instruct
```

## 实测（本机 CPU，电池供电）

| 方式 | 首字 | 生成速度 | 整段耗时 |
|---|---|---|---|
| transformers（fp32，1.5B） | 0.5 s | 约 2 字/秒 | 约 90 s |
| Ollama（GGUF Q4_K_M） | <1 s | 34 字/秒 | 约 6 s |

插上电源、电源计划改「高性能」后两项都会明显变快。结论：**日常用调量化版，排查问题时用原版**，两条后端互不影响。

## 技术栈

Python、Flask、transformers 4.44.2、Qwen2.5-1.5B-Instruct、Ollama（GGUF 量化）、原生 HTML/JS（SSE 流式）
