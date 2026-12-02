# -*- coding: utf-8 -*-
# ↑ 声明本文件用 UTF-8 编码保存。Python 3 默认就是 UTF-8，写这一行是为了别人用 GBK 的编辑器打开时
#   中文注释也不至于乱码，属于好习惯（也方便别人 review 时一眼看到编码声明）。
r"""
电影评论情感分类 —— 极简前端（Flask + 流式输出）

启动方式（二选一）：
    双击   前端界面\启动.bat
    命令行 python app.py

然后浏览器打开 http://127.0.0.1:5000

两种引擎：
    · 本机模型（默认）—— 走 transformers 直接推理，慢但完全本地
    · 快速模式（勾选）—— 调用已经在跑的 Ollama，快 15 倍
"""
# ↑ 文档字符串开头的 r 表示"原始字符串"（raw string）：里面的 \ 不再被当成转义符。
#   必须加 r，否则下一行路径里的 \U 会被 Python 当成 Unicode 转义，直接报 SyntaxError。

# ==================== 第一部分：导入标准库 ====================
# 下面这些都是 Python 自带的库，不需要 pip 安装。
import json          # 把 Python 字典转成 JSON 文本（发给 Ollama），再把 Ollama 吐回来的 JSON 解析成字典
import os            # 读环境变量、判断文件/目录是否存在、拼接路径（解释器自愈和看门狗都要用）
import subprocess    # 用子进程方式启动"另一个解释器"来跑自己（解释器不对时自动换过去）
import sys           # 拿当前环境的 sys.prefix、命令行参数 sys.argv，以及用 sys.exit 退出
import threading     # 把"生成文字"放到后台线程里跑，主线程才能一边收一边发（流式输出必需）
import time          # 看门狗线程每 2 秒睡一次，用来轮询父进程还活着没
import webbrowser    # 服务起来 1.5 秒后自动帮用户打开浏览器，省得手动输网址

# ==================== 第二部分：解释器自愈 ====================
# 背景：在 PyCharm 里点 Run 时，用的解释器可能是别的项目（比如 bigdata_ai40）的环境，
#       那里的 transformers 版本和 torch 对不上（transformers 5 要求 torch ≥ 2.6，而它是 2.1），
#       一加载模型进程就崩（0xC0000005），浏览器只能显示 network error。
# 解决：脚本一启动就检查"我现在是不是跑在项目 .venv 里"，不是就用 .venv 重新启动自己。
VENV_PY = os.path.join(os.path.dirname(os.path.abspath(__file__)),  # 项目根目录
                        ".venv", "Scripts", "python.exe")  # 仓库自己的虚拟环境，换电脑也不用改


def _same_file(a, b):                  # 判断两个路径是不是指向同一个东西（同一文件/同一目录）
    try:                               # 先试严格判断：同一个文件（能正确处理 8.3 短名、符号链接等）
        return os.path.samefile(a, b)  # samefile 要求两边都存在，不存在会抛异常
    except OSError:                    # 万一路径有一边不存在（比如环境变量没配），退化成字符串比较
        return os.path.normcase(os.path.abspath(a)) == os.path.normcase(os.path.abspath(b))
        # ↑ normcase 在 Windows 上会统一转小写并把 / 换成 \；abspath 先转绝对路径，避免相对路径误判


_VENV_DIR = os.path.dirname(os.path.dirname(VENV_PY))
# ↑ 从 "...\.venv\Scripts\python.exe" 往上退两级，得到 "...\.venv" 这个"环境根目录"。
#   第一次 dirname 去掉 python.exe，第二次 dirname 去掉 Scripts。

if (                                                    # 三个条件同时成立才需要"换环境重启自己"：
    os.environ.get("QWEN_APP_CHILD") != "1"             # ① 当前不是被自己拉起来的子进程（否则会无限重启）
    and os.path.exists(VENV_PY)                         # ② 项目的 .venv 真的存在（没有就别乱跳，直接原样跑）
    and not _same_file(sys.prefix, _VENV_DIR)           # ③ 当前环境不是项目 .venv（sys.prefix 就是当前 Python 的环境根目录）
):
    print(f"[启动] 当前环境: {sys.prefix}")              # 先告诉用户"你用的环境不对"，方便排查
    print(f"[启动] 切换到项目环境: {_VENV_DIR}")         # 再说明要切到哪里去
    _env = dict(os.environ, QWEN_APP_CHILD="1", QWEN_PARENT_PID=str(os.getpid()))
    # ↑ 复制一份当前的系统环境变量，额外塞进两个标记：
    #   QWEN_APP_CHILD=1     —— 子进程看到它就明白"我是被转过来的，别再转了"
    #   QWEN_PARENT_PID=当前PID —— 子进程靠它知道"我爹是谁"，爹没了我就自己退出
    sys.exit(subprocess.call([VENV_PY, os.path.abspath(__file__)] + sys.argv[1:], env=_env))
    # ↑ subprocess.call 会等子进程跑完；这里用 sys.exit 把子进程的退出码原样当自己的退出码，
    #   PyCharm 的"运行"窗口因此不会显示成异常结束。
    #   __file__ 可能是个相对路径，先用 abspath 转绝对，子进程换了工作目录也能找到自己；
    #   sys.argv[1:] 把本来传给自己的额外参数（比如 --port 5001）继续往下传。


def _pid_alive(pid):                          # 判断某个进程号还活着没有（看门狗用）
    """Windows 下判断进程是否还活着（os.kill(pid,0) 在 Windows 上会真的杀进程，不能用）"""
    import ctypes                             # ctypes 是标准库，能直接调 Windows 的 kernel32.dll；写在这里是为了只有用到时才加载

    h = ctypes.windll.kernel32.OpenProcess(0x1000, False, pid)
    # ↑ 0x1000 = PROCESS_QUERY_LIMITED_INFORMATION 权限，这是查询进程状态需要的最小权限；
    #   第二个参数 False 表示不继承句柄；返回的是句柄，0 表示打不开（进程已经没了或没权限）
    if not h:                                 # 句柄为 0 → 进程不存在
        return False                          # 直接判定"死了"
    code = ctypes.c_ulong()                   # 准备一个 32 位无符号整数来接进程的退出码
    ok = ctypes.windll.kernel32.GetExitCodeProcess(h, ctypes.byref(code))
    # ↑ 拿退出码；byref(code) 相当于把 code 的地址传进去，函数把结果写回 code
    ctypes.windll.kernel32.CloseHandle(h)     # 用完必须关句柄，否则句柄泄漏
    return bool(ok) and code.value == 259     # 259 是 STILL_ACTIVE（还在跑）的约定值；两者都满足才算活着


_parent_pid = os.environ.get("QWEN_PARENT_PID")   # 读环境变量：只有"被重启后的子进程"才有这个值，直接运行时是 None
if _parent_pid:                                    # 有父进程号，才需要装看门狗
    def _watch_parent():                           # 看门狗函数：父进程一没，自己立刻退出
        """父进程（PyCharm 的 Run）被停掉后自动退出，免得一直占着 5000 端口"""
        while True:                                # 死循环，每 2 秒查一次
            time.sleep(2)                          # 睡 2 秒，避免疯狂占 CPU
            if not _pid_alive(int(_parent_pid)):   # 父进程没了（PyCharm 点了红色停止按钮）
                os._exit(0)                        # os._exit 是"立刻退出"，不跑 finally、不刷缓冲区，保证端口马上释放

    threading.Thread(target=_watch_parent, daemon=True).start()
    # ↑ 开一个后台线程盯着；daemon=True 表示它是"守护线程"，主程序退出时它跟着死，不会把进程吊住


def _check_env():                                  # 环境体检：依赖版本不对时给人话提示，而不是直接崩
    """版本不兼容时给出人话提示，而不是 0xC0000005 崩溃"""
    try:                                           # 先试着导包，导不进来说明环境缺东西
        import torch                               # 深度学习框架（这里只用 CPU 版）
        import transformers                        # 模型加载库（AutoModelForCausalLM 等都在里面）
    except Exception as exc:                       # 任何导入失败
        print(f"[错误] 依赖导入失败: {exc}")        # 把真正的异常打印出来
        print("[错误] 请用项目解释器运行: " + VENV_PY)
        sys.exit(1)                                # 退出码 1 表示出错，PyCharm 会标红

    need = tuple(int(x) for x in transformers.__version__.split(".")[:2])
    # ↑ 把 "4.44.2" 拆成 ["4","44","2"]，取前两段转成 (4, 44)，方便做版本比较
    tv = tuple(int(x) for x in torch.__version__.split("+")[0].split(".")[:2])
    # ↑ torch 版本可能带后缀（"2.1.0+cpu"），先按 "+" 切掉后缀，再取前两段得到 (2, 1)
    if need >= (5, 0) and tv < (2, 6):             # transformers 5.x 硬性要求 torch ≥ 2.6，版本不够就拒绝启动
        print(f"[错误] transformers {transformers.__version__} 需要 torch>=2.6，但当前是 {torch.__version__}")
        print("[错误] 换用项目解释器: " + VENV_PY)  # 告诉用户该换哪个解释器
        sys.exit(1)                                # 干净退出，避免后面加载模型时出现内存访问冲突


_check_env()                                       # 启动前先做一次体检

# ==================== 第三部分：第三方库 ====================
import torch                                                          # noqa: E402 —— 计算后端；这里实际只用它设置线程数和数据类型
from flask import Flask, Response, render_template, request            # noqa: E402 —— Web 框架：建应用、返回流式响应、渲染页面、读请求
# ↑ noqa: E402 是给代码检查工具看的注释，意思是"我知道 import 没写在文件最上面，别报警"

# ==================== 第四部分：配置项 ====================
MODEL_DIR = os.environ.get("QWEN_MODEL_DIR", r"D:\models\Qwen2.5-1.5B-Instruct")      # 模型文件夹（可用环境变量 QWEN_MODEL_DIR 覆盖）
PROMPT_TEMPLATE = "请判断以下文本属于哪个类别：{text}。可选类别有：正面、负面、中立。"
# ↑ 情感分类模板；{text} 是占位符，后面用 .format() 替换成用户输入
MAX_NEW_TOKENS = 64                                  # 最多生成 64 个 token；CPU 上每 token 约 0.7 秒，再多会让人等太久
PORT = 5000                                          # 网页服务端口，浏览器访问 http://127.0.0.1:5000

OLLAMA_URL = "http://127.0.0.1:11434/api/generate"    # Ollama 的生成接口（它默认监听 11434）
OLLAMA_MODEL = "qwen2.5:1.5b-instruct"               # Ollama 里那个 GGUF 模型的名字（用 ollama list 能看到）

# ==================== 第五部分：模型懒加载 ====================
app = Flask(__name__)                                # 创建 Flask 应用；__name__ 用来定位 templates 目录
_lock = threading.Lock()                             # 互斥锁：防止两个请求同时触发加载，导致模型被加载两遍（内存翻倍）
_state = {"model": None, "tok": None}                # 用一个字典存全局状态：模型对象和分词器，初始都是空


def load_model():                                    # 真正加载模型，只加载一次，之后复用
    from transformers import AutoModelForCausalLM, AutoTokenizer
    # ↑ 把重量级导入放进函数里：一是加快"只是打开页面"时的启动速度，二是避免和前面的 _check_env 重复导入

    with _lock:                                      # 加锁，保证同一时刻只有一个线程在加载
        if _state["model"] is None:                  # 双检：拿到锁后再确认一遍确实还没加载（别人可能已经加载好了）
            torch.set_num_threads(min(14, os.cpu_count() or 4))
            # ↑ 设置 PyTorch 用的 CPU 线程数。取 14 和 CPU 核数的较小值：
            #   本机是 20 个逻辑核，但实测 8/14/20 速度几乎一样（瓶颈在内存带宽），14 够了；
            #   os.cpu_count() 万一返回 None，就退回 4，保证不会崩
            _state["tok"] = AutoTokenizer.from_pretrained(MODEL_DIR)
            # ↑ 加载分词器：负责把中文句子切成 token 编号，再把模型输出的编号还原成文字
            _state["model"] = AutoModelForCausalLM.from_pretrained(
                MODEL_DIR, torch_dtype=torch.float32
            )
            # ↑ 加载 2.9 GB 的 safetensors 权重。torch_dtype=float32 是显式指定用 32 位浮点：
            #   模型文件本身是 bfloat16，但在没有 AVX512-BF16 的普通 CPU 上，bf16 反而慢十几倍
            #   （实测 0.24 tok/s vs 2.0 tok/s），所以这里强制转成 float32
            _state["model"].eval()                   # 切到"推理模式"：关掉 dropout 等只在训练时用的行为
    return _state["model"], _state["tok"]            # 把模型和分词器交出去


def stream_local(prompt):                            # 用本地 transformers 模型生成，一个字一个字往外蹦
    """用本地 transformers 模型逐字生成"""
    from transformers import TextIteratorStreamer    # 这个类能把 generate() 的输出变成"可迭代的流"

    model, tok = load_model()                        # 拿到（必要时才加载）模型和分词器
    inputs = tok(prompt, return_tensors="pt")        # 把提示词编码成 PyTorch 张量（input_ids 和 attention_mask）
    streamer = TextIteratorStreamer(tok, skip_prompt=True, skip_special_tokens=True)
    # ↑ skip_prompt=True：不要把"我们自己输入的那段提示词"再吐出来一遍；
    #   skip_special_tokens=True：过滤掉 <|im_start|> 这类控制字符，页面上只留正常文字
    kwargs = dict(                                   # 把 generate 的参数整理成字典，方便原样交给后台线程
        **inputs,                                    # input_ids / attention_mask 展开传进去
        max_new_tokens=MAX_NEW_TOKENS,               # 最多生成多少个新 token
        streamer=streamer,                           # 每生成一段就丢进这个队列里
        do_sample=False,                             # 贪心解码：每次选概率最高的词，输出稳定、可复现（演示更好）
        pad_token_id=tok.eos_token_id,               # 显式给个 pad 标记，避免某些模型没配 pad 时报 warning 甚至报错
    )
    threading.Thread(target=model.generate, kwargs=kwargs, daemon=True).start()
    # ↑ generate() 是阻塞的，必须扔到后台线程；主线程负责把 streamer 里的内容不断取出来返回给网页
    for piece in streamer:                           # 不断从队列里取"刚生成的一小段文字"
        yield piece                                  # yield 让它变成一个生成器：取到一段就立刻返回给浏览器


def stream_ollama(prompt):                           # 把请求转发给 Ollama，同样是一段一段往外吐
    """转发给 Ollama 的顺序流"""
    import urllib.request                            # 标准库的 HTTP 客户端，不用额外装 requests

    body = json.dumps(
        {"model": OLLAMA_MODEL, "prompt": prompt, "stream": True, "options": {"temperature": 0.7}}
    ).encode("utf-8")
    # ↑ 组装请求体：指定模型名、提示词、stream=True（要流式）、温度 0.7（和 Modelfile 里一致）；
    #   encode("utf-8") 是关键——必须手动编码成 UTF-8 字节，否则中文会被当成 Latin-1 发过去变乱码
    req = urllib.request.Request(
        OLLAMA_URL, data=body, headers={"Content-Type": "application/json"}
    )
    # ↑ 构造 POST 请求，并声明内容是 JSON
    with urllib.request.urlopen(req, timeout=600) as resp:   # 发请求；超时给 600 秒，防止长文本被提前掐断
        for raw in resp:                             # Ollama 的流式返回是"一行一个 JSON"，直接按行迭代
            if not raw.strip():                      # 跳过空行（有些版本会插空行）
                continue                             # 继续读下一行
            obj = json.loads(raw)                    # 把这一行 JSON 解析成字典
            if obj.get("response"):                  # 字段 response 才是真正的文字片段
                yield obj["response"]                # 有内容就吐出去
            if obj.get("done"):                      # done=True 表示生成结束
                break                                # 跳出循环，结束这次响应


# ==================== 第六部分：路由（URL → 函数） ====================
@app.route("/")                                      # 装饰器：把下面的函数绑定到根路径 "/"
def index():                                         # 浏览器访问 http://127.0.0.1:5000/ 时执行
    return render_template("index.html")             # 去 templates 目录找 index.html 渲染后返回


@app.post("/api/classify")                           # 只接受 POST（前端用 fetch 发 JSON 过来）
def classify():                                      # 分类接口主体
    data = request.get_json(silent=True) or {}       # 解析请求体里的 JSON；silent=True 表示格式不对也不抛异常，返回空字典兜底
    text = (data.get("text") or "").strip()          # 取出用户输入并去掉首尾空白；没有就当成空字符串
    fast = bool(data.get("fast"))                    # 前端那个"快速模式"开关，转成布尔值
    if not text:                                     # 输入为空
        return {"error": "请输入一条电影评论"}, 400   # 返回 400 和错误信息，前端会把它显示在结果区

    prompt = PROMPT_TEMPLATE.format(text=text)       # 把用户输入填进模板，得到最终提示词

    def body():                                      # 生成器：产生要发给浏览器的内容
        try:                                         # 整个生成过程包一层 try，出错也要让用户看到原因
            if not fast and _state["model"] is None:  # 首次用本机模型：还没加载
                yield "（首次运行，正在加载 2.9 GB 模型，约 8 秒…）\n\n"
                # ↑ 先吐一句提示，这样页面立刻有反应，不会像卡死一样
            for piece in (stream_ollama(prompt) if fast else stream_local(prompt)):
                # ↑ 根据开关选引擎：勾了就转发给 Ollama，否则用本地模型
                yield piece                          # 每拿到一段就立刻转发给浏览器（流式的关键）
        except Exception as exc:                     # 出任何错
            yield f"\n\n[出错] {type(exc).__name__}: {exc}"
            # ↑ 把异常类型和信息显示在页面上，比只看到 network error 好排查

    return Response(
        body(),                                      # 把生成器交给 Flask，它会边产生边发送
        mimetype="text/plain",                       # Flask 会自动补上 charset=utf-8；这里只写 text/plain，避免出现两次 charset
        headers={"Cache-Control": "no-cache", "X-Accel-Buffering": "no"},
        # ↑ no-cache 让浏览器不要缓存这段流；X-Accel-Buffering 是给反向代理用的，禁止它缓冲（本机用不到，留着无妨）
    )


# ==================== 第七部分：启动 ====================
if __name__ == "__main__":                           # 只有"直接运行本文件"时才启动服务（被 import 时不启动）
    if os.environ.get("OPEN_BROWSER", "1") == "1":   # 默认自动开浏览器；测试时设 OPEN_BROWSER=0 可以关掉
        threading.Timer(1.5, lambda: webbrowser.open(f"http://127.0.0.1:{PORT}")).start()
        # ↑ 延迟 1.5 秒再开：给 Flask 一点时间把端口监听起来，否则浏览器会先打开一个"无法访问"的页面
    app.run(host="127.0.0.1", port=PORT, debug=False, threaded=True)
    # ↑ 只监听本机 127.0.0.1（别人连不进来，安全）；
    #   debug=False 关闭调试模式（调试模式会启动两个进程，和我们的看门狗冲突）；
    #   threaded=True 允许多个请求并发，页面不会因为一个请求在生成就整个卡住
