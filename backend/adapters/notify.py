import logging
import httpx

logger = logging.getLogger(__name__)


class NotifyAdapter:
    """支持企业微信群机器人 Webhook 与通用 Apprise-API 的主动提醒通道。"""

    def __init__(self, webhook_url: str, app_public_url: str = ""):
        self.webhook_url = webhook_url.strip()
        self.app_public_url = app_public_url.strip()

    @property
    def enabled(self) -> bool:
        return bool(self.webhook_url)

    async def send(self, sender_name: str, message_text: str) -> bool:
        if not self.enabled:
            return False

        try:
            async with httpx.AsyncClient(timeout=10.0) as client:
                if "qyapi.weixin.qq.com/cgi-bin/webhook/send" in self.webhook_url:
                    content = f"**{sender_name}** 发来一条消息：\n> {message_text}"
                    if self.app_public_url:
                        content += f"\n\n[打开 SoulCast 查看]({self.app_public_url})"
                    payload = {"msgtype": "markdown", "markdown": {"content": content}}
                else:
                    body = message_text
                    if self.app_public_url:
                        body += f"\n\n打开 SoulCast: {self.app_public_url}"
                    payload = {"title": f"{sender_name} 找你聊天", "body": body}

                resp = await client.post(self.webhook_url, json=payload)
                resp.raise_for_status()
                return True
        except Exception as exc:
            logger.warning("Notification push failed: %s", exc)
            return False
