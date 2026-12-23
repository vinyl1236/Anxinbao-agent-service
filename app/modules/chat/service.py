from fastapi.sse import ServerSentEvent
from langchain_core.messages import HumanMessage
from langgraph.graph.state import CompiledStateGraph
from sqlalchemy.ext.asyncio import AsyncSession

from app.agents.schemas import InsuranceAgentContext
from app.core.logging import get_logger
from app.modules.chat.schemas import ChatRequest
from app.modules.chat_thread.exceptions import ChatThreadNotFoundError
from app.modules.chat_thread.repository import ChatThreadRepository

logger = get_logger(__name__)


class ChatService:
    def __init__(self, session: AsyncSession, agent: CompiledStateGraph):
        self.repository = ChatThreadRepository(session)
        self.agent = agent

    async def chat_stream(
        self,
        user_id: int,
        request: ChatRequest,
    ) -> str:
        # 1.校验会话是否属于当前用户
        thread = await self.repository.find_owned(
            request.thread_id,
            user_id,
        )
        if thread is None:
            raise ChatThreadNotFoundError

        # 2.调用Agent
        # 2.1.消息输入
        _input = {"messages": [HumanMessage(content=request.message)]}
        # 2.2.会话ID
        config = {"configurable": {"thread_id": str(request.thread_id)}}
        context = InsuranceAgentContext(user_id=user_id)
        # 2.3.调用
        stream = await self.agent.astream_events(
            _input,
            config,
            version="v3",
            context=context
        )

        try:
            # 3.只读取消息中的文本增量
            async for message in stream.messages:
                async for text in message.text:
                    yield ServerSentEvent(data=text, event="message")
        except Exception as exc:
            # 4.出错时不要把 SSE 直接掐断，给前端一个明确的 error 事件
            logger.warning(
                f"对话流式输出失败：{type(exc).__name__}: {exc}",
                exc_info=True,
                thread_id=str(request.thread_id),
            )
            yield ServerSentEvent(data="对话服务暂时不可用，请稍后重试。", event="error")
        # 5.返回结束标识
        yield ServerSentEvent(data="[DONE]", event="done")