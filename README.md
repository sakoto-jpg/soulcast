# SoulCast

活在真实时间里的专属语音伴侣：实时时间/天气感知 + 后台生活模拟引擎 + GPT-SoVITS v2Pro 语音条 + 仿微信 Web/PWA 界面 + 企业微信主动提醒。

## 快速开始（Docker Compose）

1. 复制环境变量配置并填入你的 DeepSeek API Key、GPT-SoVITS 地址与企业微信 Webhook：

```bash
cp .env.example .env
```

2. 按需编辑角色配置 [characters/tiandou.yaml](characters/tiandou.yaml)（支持修改后热加载，无需重启容器）：
   - 填入 GPT-SoVITS 服务端可访问的 `tts.ref_audio_path` 与 `tts.prompt_text`。
   - 后续“杂谈 STT 人格蒸馏”产出可直接按相同 YAML 格式替换。
   - 聊天中发现出戏（OOC）可直接往末尾 `corrections` 列表追加规则。

3. 启动服务：

```bash
docker compose up -d --build
```

启动后访问 `http://<你的IP>:8000`（手机浏览器可直接“添加到主屏幕”以 PWA 模式运行）。

## 本地开发

```bash
# 后端（需先安装 backend/requirements.txt）
uvicorn backend.main:app --reload --port 8000

# 前端（热更新，自动代理 /api 与 /ws 到 8000）
cd frontend && npm run dev
```

## 运行测试

```bash
.venv/bin/pytest -v
```
