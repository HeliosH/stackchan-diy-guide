# 让 CoreS3 陪你和 Codex 对话

把 M5Stack CoreS3 通过 USB-C 数据线连到 Mac。按住屏幕说“帮我介绍一下这个项目”，松手后，机器人会思考、眨眼，再用内置扬声器回答。也可以开启本地唤醒，说“小墙”，听到“我在”后再提问。下一轮可以接着问“从哪个文件开始读”。可以一直用 USB，也可以首次配对后改用 Wi-Fi。无线使用时要给小墙独立供电，Mac 需保持唤醒并运行桥接服务。

这是一个独立的 Arduino 固件。刷写会覆盖原有程序，若要保留原系统，请先备份固件和配置。本版不加载仓库里的 Moddable 模组，也不控制舵机。已有固件包和组装教程仍在[仓库首页](../README.md)。

## 先在 Mac 上试一下

以下命令均在 `codex-integration/` 执行。开发环境为 macOS、Python 3.12、已登录的 Codex CLI 和系统普通话语音 Tingting。确认终端能运行 `codex login status`。找不到命令时，先按 [Codex CLI 文档](https://developers.openai.com/codex/cli/)安装并登录。

```bash
./setup.sh
.venv/bin/python bridge.py --ask '你好，用一句话介绍一下你自己'
afplay reply.wav
```

安装脚本创建本地虚拟环境，下载并校验语音模型，最后在本机做一次合成和识别测试。看到“你好请介绍一下这个项目”或相近文字就算通过。`--ask` 会实际使用 Codex 额度，把最后一条回复保存为 `reply.wav`。只想验证本地语音，可运行 `.venv/bin/python bridge.py --self-test`。

## 用配置切换语音和对话服务

不传 `--config` 时，和原来一样在 Mac 上运行 Paraformer、系统语音 Tingting 和已登录的 Codex CLI。只有 Codex 推理需要联网。配置由 Mac 读取，修改后重启桥接程序即可，CoreS3 的 USB 协议和固件不变。

```bash
cp -n config.example.toml config.toml
.venv/bin/python bridge.py --config config.toml --check-config
.venv/bin/python bridge.py --config config.toml
```

[配置模板](config.example.toml)预留了三个独立服务的参数。仅加载通过 `--config` 指定的文件，缺省模块使用默认值。比如只换声音，可以用下面的内容作为完整的 `config.toml`。将地址、模型名和音色改成服务商实际提供的值。

```toml
[tts]
provider = "compatible"

[tts.compatible]
base_url = "https://speech.example.com/v1"
model = "your-tts-model"
voice = "your-voice"
api_key_env = "STACKCHAN_TTS_KEY"
```

密钥放在启动程序的环境变量 `STACKCHAN_TTS_KEY` 中，配置文件只写变量名。使用不需要鉴权的本机服务时，删除这一行。远程地址要求 HTTPS，只有 `localhost`、`127.0.0.1` 和 `[::1]` 可用 HTTP。只使用可信配置，确认服务地址后再启动。Git 忽略 `config.toml` 和 `*.local.toml`。要切回默认声音，把 `[tts]` 下的 `provider` 改回 `"say"`，可以保留原服务参数。

| 配置段 | 默认 provider | 切到 `"compatible"` 后发送的内容 | 接口要求 |
| --- | --- | --- | --- |
| `[asr]` | `paraformer` | 按住或唤醒后录下的 WAV | [转写](https://developers.openai.com/api/reference/resources/audio/subresources/transcriptions/methods/create)使用 `/audio/transcriptions`，接收 multipart 文件并返回 JSON 字段 `text` |
| `[tts]` | `say` | 整理后要朗读的文字 | [语音合成](https://developers.openai.com/api/reference/resources/audio/subresources/speech/methods/create)使用 `/audio/speech`，必须支持 `response_format="wav"` 和 PCM16 WAV |
| `[agent]` | `codex` | 当前文字和最近 6 轮对话 | [聊天](https://developers.openai.com/api/reference/resources/chat/subresources/completions/methods/create)使用非流式 `/chat/completions`，返回 `choices[0].message.content` 文本 |

`base_url` 填接口前缀（通常含 `/v1`），程序自动追加表中的路径。三个模块可以使用不同的服务商。兼容聊天模式只收发文字，不会读取项目或执行命令，请去掉 `--project` 和 `--allow-edits`。如需让桌宠读代码或改项目，保留 `agent.provider = "codex"`。切换到外部服务可能产生独立费用，出错时程序不会自行改用其他服务。

- `--check-config` 检查选中模块的参数、环境变量和本地依赖，不发起服务请求，也不验证线上模型是否可用。
- `--self-test` 只测试选中的 TTS 和 ASR。`--ask` 只调用选中的 Agent 和 TTS。选了外部服务时，这两种测试会实际调用对应接口。`--echo` 跳过所有服务。
- `--voice` 优先于配置中的 `voice`。默认音色可在 `[tts.say]` 中调整。说“开启新对话”会清空桥接程序中的上下文，不会删除服务端记录。

### 接入其他协议

在 [providers](providers/__init__.py) 中实现对应接口，并把构造函数登记到 `PROVIDERS` 的相应模块。构造参数来自 `[模块名.服务名]`，配置文件不能执行任意 Python 代码。ASR 的 `transcribe(pcm)` 返回文字，TTS 的 `synthesize(text)` 返回音频，Agent 的 `ask(text, *, progress=None)` 返回回复。支持工具的服务可调用 `progress("RUN")` 或 `progress("EDIT")` 上报活动。`reset()` 开启新会话。音频统一使用 16 kHz 单声道小端 PCM16 字节串，可复用 [WAV 转换函数](providers/audio.py)。新增服务的协议测试可参考 [test_providers.py](tests/test_providers.py)。

## 编译并刷写 CoreS3

1. 用支持数据的 USB-C 线接上板子。运行下列命令编译并查找串口。第一次编译会下载 ESP32 工具链，需预留数 GB 空间。

   ```bash
   .venv/bin/pio run -d firmware
   .venv/bin/python -m serial.tools.list_ports -v
   ```

2. 确认目标是 CoreS3，退出串口监视器，替换下面示例里的串口名，再刷写。如果没有串口或无法进入下载模式，长按侧面 RST 约 3 秒，绿灯亮后松开，再次查找串口。刷写完成后如未自动启动，短按 RST。

   ```bash
   .venv/bin/pio run -d firmware -t upload --upload-port /dev/cu.usbmodemXXXX
   ```

3. 在其他程序没有占用串口时，可先检查扬声器。默认用 Mac 的系统语音向设备发送“你好，我是你的桌面伙伴”。屏幕上的嘴巴应随语音开合。程序会显示可用 PSRAM 字节数、触摸和音频接口的启用状态，并等待播放完成。此检查不录音，也不调用 Agent。

   ```bash
   .venv/bin/python bridge.py --speaker-test
   ```

4. 用原声回放测试麦克风。出现 `按住说话` 后按住屏幕说话，松手应听到自己的声音。这个模式不连接 Codex。按 Ctrl+C 退出，再启动正式对话。

   ```bash
   .venv/bin/python bridge.py --echo
   ```

   ```bash
   .venv/bin/python bridge.py --project ..
   ```

   把 `--project` 换成你要聊的本地项目目录，省略时默认使用本目录。若连接了多台 ESP 设备，追加 `--port /dev/cu.usbmodemXXXX`。普通对话和 `--echo` 会等待设备接入并自动重连。刷写固件或运行独立的扬声器测试前，请先用 Ctrl+C 退出占用串口的桥接程序。

## Wi-Fi 优先，USB 备用

先按上面步骤刷入新版固件。准备一条 USB 数据线和能让两台设备互访的 2.4 GHz Wi-Fi。Mac 如果连接双频路由器的 5 GHz 频段，需要确保 2.4 GHz 端也能使用相同网络名和密码。使用 iPhone 个人热点时可开启“最大兼容性”。访客网络的设备隔离、Mac 休眠或防火墙拦截都可能导致无法连接。

### 首次配对或更换网络

在 `codex-integration/` 下执行。若运行着登录服务，先用 `.venv/bin/python autostart.py stop` 暂停。前台运行的桥接程序用 Ctrl+C 退出。用 `.venv/bin/python -m serial.tools.list_ports -v` 找到自己的 CoreS3，替换以下串口名。配对需要本机 `openssl` 命令。

```bash
.venv/bin/python pair_wifi.py --port /dev/cu.usbmodemXXXX --keychain
.venv/bin/python autostart.py install --wifi --wake --alerts --project .. --port /dev/cu.usbmodemXXXX
.venv/bin/python autostart.py status
```

- `--keychain` 只读取当前网络对应的 Mac 钥匙串条目。也可以去掉它，改为在本机终端输入网络名和密码，密码不会回显。网络接口默认 `en0`，其他接口用 `--interface en1` 等参数指定。
- 配对会更换本机和设备的配对证书，设备确认后自动重启。若重启后串口名变化，安装登录项时改用新名称。用自定义配置时在安装命令加 `--config config.toml`。安装登录项需要接着 USB，之后可以直接无线启动。前台运行可用 `.venv/bin/python bridge.py --wifi --wake --alerts --project ..`。
- 顶部显示 `WiFi` 或 `USB` 表示实际使用的通道。连接初期可能先显示 USB。设备空闲后自动优先切到 Wi-Fi，无线中断时，若数据线连着 Mac，会切回 USB。只接充电器无法走 USB 数据。无线恢复会再次自动连接。断线时正在进行的一轮可能没有回复，不会自动重发指令。
- 只想用 USB 时，重新安装登录项并省略 `--wifi`。若还要让小墙停止尝试联网，先暂停服务、连接 USB，再运行 `.venv/bin/python pair_wifi.py --port /dev/cu.usbmodemXXXX --forget`，然后重新安装不含 `--wifi` 的登录项。普通固件升级会保留配对，转交设备前请清除。

### 连接和隐私

小墙主动连接 Mac 的 TCP 43821 端口。Mac 仅在选定网络接口上监听，使用独立配对证书做双向 TLS 验证。小墙先尝试配对时的地址，失败后尝试用 Mac 的本地主机名通过 mDNS 重新查找。更换热点、改名或路由器限制 mDNS 时，可以重新配对。无需设置公网端口转发。无线模式不允许 `--allow-edits`。

配对程序只通过物理 USB 发送 Wi-Fi 凭据与设备身份。Mac 的证书和私钥存放在 Git 忽略的 `.cache/wifi/` 中，不要共享这个目录。配网程序不在 Mac 另存 Wi-Fi 密码。CoreS3 把网络凭据和设备私钥保存在 NVS，本固件没有开启闪存加密。请妥善保管设备和包含 NVS 的完整闪存备份。仅在信任的电脑上配对。

无线和 USB 复用同一套语音、状态、提醒及交互协议。打开唤醒时，麦克风待机音频会通过当前连接传到 Mac 本地检测。摄像头画面仍在板端处理。

## 和小墙互动

小墙待机时会眨眼、左右张望、发呆、打哈欠。大约 1 分钟没有互动就闭眼打盹。睡觉只是表情变化，顶部仍会显示唤醒开关。

| 操作 | 反应 |
| --- | --- |
| 轻点脸部，或在眼睛上方左右抚摸 | 小墙醒来，眯眼笑，飘出爱心 |
| 快速点脸三次 | 小墙皱眉，屏幕显示“别戳啦”，约两秒后恢复 |
| 按住底部文字，或按住脸部约 0.3 秒不滑动 | 等出现“松开发送”再开口，松手提交 |
| 轻点右上角“监听中” | 关闭或恢复语音唤醒，记住开关 |
| 正在收音、播报或等待追问时轻点 | 取消收音、停止播放或结束追问 |

## 相机、动作与自动亮度

使用带 [GC0308、BMI270 和 LTR-553 的 CoreS3](https://docs.m5stack.com/en/core/CoreS3)。首次刷入这版固件时相机默认开启。**左上角“相机开”** 用于关闭或重新开启相机，开关会记住上次选择。右上角单独控制语音唤醒。关闭相机后，动作、触摸、自动亮度和语音对话仍能使用。

| 试试这样做 | 小墙的反应 |
| --- | --- |
| 待机时让屏幕下方的镜头正对脸，保持一两秒 | 小墙睁眼，视线左右跟随，出现“你好呀” |
| 连接开启 `--alerts` 的 Mac 服务 | 看到人脸时默认说“嗨，见到你真开心”，开启陪伴后改为按时段问候，轻点可打断 |
| 拿起小墙，稍微转动机身 | 睁大眼睛，问“带我去哪儿呀” |
| 左右倾斜 | 眼睛跟着倾斜，上下错开 |
| 连续轻晃几下 | 眼睛转圈，显示“哎呀，头好晕” |
| 遮住屏幕下方的光感几秒，再移开 | 屏幕分档调暗、调亮，避免忽明忽暗 |

拿起和摇晃依据加速度和角速度估计，缓慢平移可能不触发。程序每 400 毫秒读取一次双通道光感，使用相对光强调整背光，不输出照度测量值。光感不可用时保留原亮度。

**视觉和隐私。** 相机在板上采集 320 × 240 画面，空闲时约每 450 毫秒用 ESP-DL 检测一次人脸。程序只判断有没有人脸及其横向位置，不辨认身份、不建立人脸档案、不保存照片，画面和坐标不发给 Mac 或 Codex。开启相机时，打盹期间仍能检测人脸。录音、播报和任务期间暂停新的检测，若要停止采集请关闭相机。

连续两帧检测到人脸才触发问候。持续有人时不会重复播报。要再次触发，需要在检测运行时离开画面至少 15 秒，且两次问候相隔至少 90 秒。启用 `--alerts` 后，Mac 用 `PRESENCE 1` 表示支持问候，板上只发出 `SEEN` 事件。Mac 在本地合成问候语，不调用 Agent，不在桥接日志中记录到访。任务提醒优先，超过 4 秒未播的问候自动丢弃。问候不会打开追问窗口。

## 长期记忆和主动陪伴

这部分运行在 Mac 上。已用上 Wi-Fi 版固件的设备无需重新刷写。先在 `config.toml` 里启用以下配置。若文件已有 `[companion]`，直接修改原来的值。

```toml
[companion]
enabled = true
quiet_start = 22
quiet_end = 8
cooldown_minutes = 30
```

前台运行用 `.venv/bin/python bridge.py --config config.toml --project .. --wake --alerts`，已配对无线的设备可以再加 `--wifi`。已经用这份配置安装过登录服务时，运行 `.venv/bin/python autostart.py stop` 和 `.venv/bin/python autostart.py start` 重新加载。没有启用配置时仍沿用原来的普通问候。记忆功能用于只读语音模式，`--ask` 不读取或修改记忆。

### 这样和小墙说

说“小墙”，听到“我在”后再说一句。也可以按住屏幕说话。每一类保存一条，重复设置会替换原内容。说错了可以直接再说一遍。

| 想做的事 | 口令示例 |
| --- | --- |
| 设置或更改称呼 | “以后叫我小明”“我叫什么名字” |
| 记住偏好 | “记住我喜欢简短的回答”“我喜欢什么” |
| 常用项目 | “记住我的项目是桌面机器人”“我的项目是什么” |
| 记下进度 | “记住我的任务是测试语音”“我上次在做什么” |
| 留一条备忘 | “记住周末给小车充电”“我的备忘是什么” |
| 用一条记忆提问 | “结合我的项目，建议下一步做什么” |
| 查看或删除 | “你记住了什么”“忘记我的名字”“忘记我的偏好”“忘记我的项目”“忘记我的任务”“忘记我的备忘” |
| 全部清除 | “忘记所有记忆”，在 30 秒内紧接着说“确认清空记忆”。保留暂停问候的设置 |
| 问 Codex 进度 | “今天完成了几个任务” |
| 临时不想被问候 | “暂停主动问候”“恢复主动问候”。选择会保留到下次启动 |

称呼最多 8 字，偏好和项目各 24 字，任务和备忘各 32 字。备忘只供问答，不会定时响铃。说“重新开始对话”会重置当前对话，保留长期记忆。修改或删除记忆后也会开启新对话，避免沿用之前的内容。

### 回到桌前

打开相机并启用 `--alerts` 后，小墙检测到有人回来时会按时段问候。当天任务数量有变化时，问候会带上完成和失败的数量。否则有时会提到还记着上次的任务。它不会主动读出项目、任务正文或备忘。任务数字按 Mac 本地日期统计可用的 Codex 桌面和 CLI 会话轮次，排除归档、子任务和语音发起的 exec 调用。它与手动记下的“我的任务”相互独立。

默认晚上 10 点到次日早上 8 点保持安静，其他时段问候间隔至少 30 分钟。起止小时相同表示全天可问候。间隔可设 1 到 1440 分钟，设备仍有自己的检测间隔。USB 和 Wi-Fi 切换时沿用冷却时间，重启服务后重新计时。静默时段和暂停口令只控制问候，任务审批、失败、完成提醒照常。

### 记忆放在哪里

- 当前 Mac 用户共用一份明文文件 `~/Library/Application Support/StackChan/companion.json`，首次保存时创建，权限为 `0600`。它在仓库之外。配置改为 `enabled = false` 只会停用功能，保留文件。若文件损坏，先停服务，移走文件留作备份再启动。
- 使用默认语音服务时，识别到的记忆口令和查询由 Mac 本地处理，使用系统语音播报。不会自动摘录日常聊天、保存照片或建立身份档案。附近的人也能查询、更改记忆或听到称呼。不要口述密码等敏感内容，关键词过滤无法识别所有秘密。
- “简短的回答”和“分点回答”会自动转换成固定的回答风格提示。“结合我的项目”“结合我的任务”“结合我的偏好”开头的问题会把对应条目交给当前 Agent，不切换工作目录。服务端或 Codex 会话可能保留已发送的内容，清除本地记忆不会删除这些记录。使用外部 ASR 时录音会先交给该服务，未识别成口令的问题走普通对话流程。

## 说“小墙”唤醒

先刷入本目录的新版固件，退出占用串口的程序。首次使用运行 `./setup.sh --wake` 安装并校验 [sherpa-onnx 中文关键词模型](https://k2-fsa.github.io/sherpa/onnx/kws/pretrained_models/index.html)。只想前台试用时，运行 `.venv/bin/python bridge.py --project .. --wake`。省略 `--wake` 时只支持按住说话。加上 `--echo --wake` 可以只测试唤醒和原声回放。

1. 看到顶部“监听中”，对着 CoreS3 说“小墙”。听到“我在”、看到“我在听”后再提问。提示音播放期间麦克风暂停收音。
2. 停顿约 1 秒自动提交，最长 15 秒。若约 5 秒没有检测到说话声，自动回到待机。收音时轻点屏幕取消，播报时轻点可打断。
3. 语音唤醒发起的回答播完后，屏幕会显示“可以追问”和倒计时条。10 秒内直接开口即可续问，每次正常回答后重新计时。例如先问“一加一等于几”，听到答案后接着问“再加三呢”。倒计时结束后再次说“小墙”即可，仍沿用当前会话。
4. 轻点屏幕即可结束追问。按住说话、打断播报、空转写、重置会话和原声回放都不会开启追问。要保留唤醒但关闭连续收音，在前台启动或登录项安装命令中追加 `--no-follow-up`。

正常对话模式在启动时通过所选 TTS 合成一次“我在”，在内存中复用。外部 TTS 可能收取费用。提示音不可用或使用 `--echo` 时，以屏幕“我在听”为准。

**注意周围声音。** 倒计时期间 CoreS3 在本地检测音量，持续的声音可能被当作追问，附近人的话也可能提交给所选服务。没有触发时不会上传这 10 秒的录音。

打开唤醒后，待机音频通过 USB 或双向 TLS 连接传到 Mac 进行本地关键词检测，不保存待机录音，也不把它交给 ASR 或 Agent。录制问题、等待结果和播放时暂停唤醒检测。Mac 停止回复心跳约 4.5 秒后，设备停止传送待机音频。短词可能误触发，“小强”等同音词也能唤醒，附近其他人也能发起对话。唤醒模式不接受 `--allow-edits`。问题录音、转写和回复仍按所选服务的配置处理。

## Mac 登录后自动启动

接好目标设备，先退出前台桥接程序。以下命令为当前用户安装登录项并立即启动，无需 sudo。若还没有安装语音模型，先运行 `./setup.sh --wake`。

```bash
.venv/bin/python autostart.py install --wake --project ..
.venv/bin/python autostart.py status
```

已有自定义配置时，在安装命令后追加 `--config config.toml`。多台设备可追加 `--port /dev/cu.usbmodemXXXX`。安装时会记录 USB 序列号，之后只连接这一台设备。登录时未插入设备也会等待接入。服务由当前用户的 `~/Library/LaunchAgents/local.stackchan.bridge.plist` 管理，进程退出后会重新启动。请保持代码目录和虚拟环境路径不变。登录项不会自动继承终端中临时导出的密钥。

```bash
.venv/bin/python autostart.py stop       # 暂停，方便刷写或前台排查
.venv/bin/python autostart.py start      # 恢复
.venv/bin/python autostart.py uninstall  # 停止并移除登录项
```

要改启动参数，重新执行安装命令即可。若只想按住说话，去掉安装命令中的 `--wake`。后台桥接日志 `.cache/service.log` 记录连接、唤醒和传输状态，隐藏提问和回复内容。Codex 自身仍会保留会话记录。若启动失败，用 `stop` 暂停服务后在前台运行相同配置查看错误详情。

## Codex 主动语音提醒

在新版固件上启动桥接时加上 `--alerts`。下面的命令会保留唤醒，使用当前仓库作为项目目录。自定义配置请同时传入 `--config config.toml`。

```bash
.venv/bin/python autostart.py install --wake --alerts --project ..
.venv/bin/python approval_hook.py install
```

| 触发条件 | 小墙的反应 |
| --- | --- |
| 本机交互式 Codex 主会话的一轮任务标记为 completed | 笑脸，播报任务完成 |
| 整轮状态为 failed | 闭眼，提醒查看电脑上的失败提示 |
| 收到 PermissionRequest 钩子信号 | 眼睛变成感叹号，提醒到电脑审批 |

**先审阅审批钩子。** 安装程序在当前用户的 `~/.codex/hooks.json` 中追加一条 [PermissionRequest 命令钩子](https://developers.openai.com/codex/hooks/)，保留已有配置。设置了 `CODEX_HOME` 时使用对应目录。请在 Mac 新开的 Codex CLI 会话中输入 `/hooks`，核对并信任 `/usr/bin/touch …/codex-integration/.cache/approval-request`。若当前客户端未重新加载，重新打开会话。钩子只更新一个空文件的时间，不读取输入、不返回审批决定。审批仍在电脑上完成。未受信任的钩子不会运行，也不会影响完成和失败提醒。仅在客户端发出这个事件时提醒，其他审批机制或自动审查未必触发。提醒不能判定你是否已经点击了审批。

**任务范围。** 登录项用当前账户的默认 Codex 数据目录，监测本机各项目的桌面及交互式 CLI 主会话。完成、失败采用只读 SQLite 适配器，读取 `thread_history_1.sqlite` 和 `state_5.sqlite` 的任务标识、状态、时间与来源等字段，跳过对话正文、命令、工具结果和错误详情。该结构是 Codex 内部实现，版本改变时可能需要更新 [alerts.py](alerts.py)。若无法读取，桥接会记录提示，语音对话仍可用。完成表示一轮结束，不保证测试通过。中断、子代理和单次命令出错不会单独播报。小墙自己发起的语音任务通过原对话回复，Agent 执行失败时播放简短失败提示。

**播报方式。** Mac 启动时用本地系统音色合成三句任务提示，保存在内存中。普通问候在启动时准备，个性化问候在收到到访事件后合成。只在空闲时播放，轻点可打断，播完不开启追问。关闭唤醒不影响主动提醒。审批优先，其次是失败和完成。同类待播事件合并，审批超过 12 秒、任务结果超过 120 秒不再补播。启动和重连时跳过已有记录。可用 `.venv/bin/python autostart.py status` 查看最近状态，`NOTICE END` 表示设备已完成播放。

要关闭提醒，重新执行原登录项安装命令并去掉 `--alerts`。运行 `.venv/bin/python approval_hook.py uninstall` 可移除本目录对应的审批钩子。前台也可以使用 `.venv/bin/python bridge.py --project .. --wake --alerts`，先停掉占用串口的后台服务。

## 状态表情和 USB 自动重连

升级时需要同时更新 Mac 程序和 CoreS3 固件。语音对话默认启用状态联动。桌宠会在识别语音时显示提示，思考时抬眼，执行命令时转动眼珠，修改文件时眼睛变成尖括号，收到回复后眯眼笑。正常播报仍可轻点打断。完成表示 Agent 已给出回复，任务结果以回复为准。默认只读模式下，通常不会出现修改文件的表情。

USB 断开后请保持 Mac 端程序运行，接回原设备即可。桥接每隔约 1.5 秒重试，优先按首次握手成功的 USB 序列号找回设备。即使系统分配了新串口名也能认回。没有序列号时只使用原串口。切换到另一块板子需要重新启动程序。Mac 端运行期间保留对话，重启程序会开始新会话。

若执行中断开，后台任务可能仍会完成。桥接不会自动重复提交指令。请先检查终端里的结果，特别是允许写入时。等待回复的设备在约 9 秒未收到状态更新后回到待机。断线期间完成的回复不会在重连后自动补播。

### 可选的其他 Codex 会话联动

由语音发起的 Codex 任务无需额外设置。若希望这个仓库里其他本地 Codex 会话也能在空闲时驱动桌宠，可使用 [项目钩子模板](hooks.example.json)。模板只适用于本仓库的目录结构。先检查 [activity.py](activity.py) 和模板，确认信任代码后，在 `codex-integration/` 运行以下命令。如果已有项目钩子，请手动合并需要的事件，`cp -n` 会保留原文件。

```bash
mkdir -p ../.codex
cp -n hooks.example.json ../.codex/hooks.json
```

在支持 [Codex Hooks](https://developers.openai.com/codex/hooks/) 的本地客户端中信任该项目并审阅钩子，CLI 可使用 `/hooks`。钩子只在本机的 `.cache/desktop-status` 写入一个状态名，不保存提示词、命令或输出。语音对话优先，空闲时每秒读取最新状态。完成和中断显示约 4 秒，其他状态最多保留 3 分钟。表情只显示最新会话活动。主动语音提醒单独通过 `--alerts` 开启，不朗读会话正文。

## 日常使用

- **按住说话**。每段约 0.35 至 15 秒，松手或到达上限就提交。等回到待机界面再提下一个问题。
- **轻点打断**。播报时轻点屏幕停止播放。终端保留完整回复，朗读会跳过代码块、缩短长文本，每次最多播放 45 秒。
- **换个话题**。单独说“重新开始对话”或“开启新对话”，也可以重启桥接程序。仅续接本次启动创建的专用会话，不接管已有桌面聊天。开启新对话不会删除 Codex 的历史记录。
- **切换语音**。用 `say -v '?'` 查看本机可用的音色，使用系统语音时可在启动命令中追加 `--voice Tingting`。若无普通话音色，在 macOS 辅助功能的朗读设置里安装。
- **权限和隐私**。默认向 [Codex CLI](https://developers.openai.com/codex/noninteractive/) 指定 `read-only`、关闭交互审批并忽略用户配置。只有确信现场说话者可信、能接受语音误识别时，才加 `--allow-edits` 切换到 `workspace-write`，这会允许 Codex 在工作区内修改文件，无逐条确认。建议仅在可恢复的测试分支使用。沙箱控制命令执行权限，不能保证项目内容保密。转写文字和 Codex 读取的项目上下文可能发往模型服务，输出也会在周围公开播放。请避免口述秘密或选用敏感目录。

## 实现和排查

| 组件 | 作用 |
| --- | --- |
| [firmware/src/main.cpp](firmware/src/main.cpp) | M5Unified 驱动触屏、麦克风和扬声器。用 PSRAM 暂存语音，录音和播报分时运行，表情按音量开合嘴巴。 |
| [vision.cpp](firmware/src/vision.cpp) | GC0308 相机及板上人脸检测，使用独立任务处理图像。 |
| [senses.h](firmware/src/senses.h) | 动作判定、光感平滑和问候冷却。 |
| [link.cpp](firmware/src/link.cpp) | 管理板端 USB 和无线连接，空闲时切换通道。 |
| [pair_wifi.py](pair_wifi.py) | 生成配对证书并通过 USB 配网。 |
| [wireless.py](wireless.py) | Mac 端双向 TLS 服务及分包处理。 |
| [bridge.py](bridge.py) | 默认用 [Paraformer 小型中英双语模型](https://k2-fsa.github.io/sherpa/onnx/pretrained_models/offline-paraformer/paraformer-models.html) 在 Mac 转写，调用 Codex 并按线程 ID 续聊，再用系统 say 合成语音。 |
| [companion.py](companion.py) | 本机记忆口令、问候时段与任务简报。 |
| [wake.py](wake.py) | 本地关键词检测，拼音和显示名称见 [xiaoqiang.txt](xiaoqiang.txt)。 |
| [autostart.py](autostart.py) | 安装和管理 Mac 登录项。 |
| [tests/test_bridge.py](tests/test_bridge.py) | 用伪终端模拟录音、坏包与分块回传。运行 `.venv/bin/python -m unittest discover -s tests -v`。 |

USB 串口以 115200 打开。握手为 `STACKCHAN 1` / `READY 1`。Mac 端用 `STATE 序号 状态名` 更新表情，序号 0 的状态仅在空闲时显示。板端发 `REC 序号 字节数 CRC32` 后跟 16 kHz、单声道、16 位小端 PCM。Mac 用 `PLAY 序号 字节数 CRC32` 应答，板端用 `NEXT 序号 字节偏移` 每次取最多 2048 字节。控制行以换行符结尾。CRC32 只检测传输错误，不认证设备。只连接自己信任的硬件。

启用唤醒时，Mac 用 `READY 1 WAKE` 应答。板端每 100 毫秒发送一帧 `MIC 序号 3200 CRC32` 和 PCM。检测到关键词后 Mac 发送 `LISTEN 序号`，板端仅在监听时接受最近 5 帧内的请求。需要提示音时在 `LISTEN` 末尾追加 `CUE`，设备停麦并回复 `CUE 序号` 后，Mac 使用 `PLAY 0` 发送提示音。播完录音并走常规 `REC` 流程。

正常回答的 `PLAY` 末尾可以追加 `FOLLOW`。只在免手动录音的回答自然播放结束后生效。设备重新握手，倒计时期间继续检查心跳。设备发送 `FOLLOW OPEN` 和 `FOLLOW VOICE`、`FOLLOW TIMEOUT` 或 `FOLLOW CANCEL` 记录结果。只有检测到声音且未取消时才发送新一轮 `REC`，会裁掉开口前较长的静音。

在 Mac 上可运行 `c++ -std=c++11 tests/pet_test.cpp -o .cache/pet_test && .cache/pet_test` 检查手势、待机、语音、动作、亮度和问候计时。待机时串口握手后发 `SENSORS` 可查看相机处理帧数、IMU 和光感采样数、相对光强、亮度、倾斜量与剩余堆内存。

CoreS3 的外部 PSRAM 使用四线模式。若串口输出 `opi psram: PSRAM ID read error` 或屏幕显示 `PSRAM unavailable`，检查 [platformio.ini](firmware/platformio.ini) 中的 `qio_qspi` 配置，重新构建并刷写。扬声器测试通过 `INFO` 查看驱动状态，使用保留的序号 0 传输测试语音。设备报告 `TEST DONE` 表示播放任务结束，实际声音需现场确认。

若停在 `请连接电脑并启动助手`，检查数据线、串口占用和 Mac 端进程。若出现 `请查看电脑终端`，先看终端原因，再分别用 `--self-test`、`--ask` 和 `--echo` 定位问题。硬件规格和下载模式见 [M5Stack CoreS3 官方说明](https://docs.m5stack.com/en/core/CoreS3)。
