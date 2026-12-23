"""修复「残缺」的工具调用历史。

背景：
    LangGraph 在每个 superstep 结束时都会落一次 checkpoint。
    模型输出 AIMessage(tool_calls=[...]) 是一个 superstep，工具返回 ToolMessage 是下一个 superstep。
    如果两次之间出了任何意外（工具抛异常、客户端断开 SSE、进程被杀、触发递归上限……），
    checkpoint 里就会留下一条「带 tool_calls 却没有任何 ToolMessage」的 AIMessage。

    OpenAI / DeepSeek 等接口对这条是硬校验，会直接返回 400：
        An assistant message with 'tool_calls' must be followed by tool messages
        responding to each 'tool_call_id'.
        (insufficient tool messages following tool_calls message)

    更麻烦的是：这段坏历史会一直留在该 thread 的 checkpoint 里，
    导致这个会话之后的每一次请求都 400 —— 也就是「怎么同一个会话老是报错」。

所以这里在调用模型前统一做一次「补齐 + 清理」，保证发给模型的消息序列永远合法。
"""

from __future__ import annotations

from langchain_core.messages import AIMessage, BaseMessage, ToolMessage

from app.core.logging import get_logger

logger = get_logger(__name__)

# 占位内容：告诉模型这次工具调用没拿到结果，别当成真实数据用
MISSING_TOOL_CONTENT = (
    "该工具调用被中断，没有返回结果。不要把它当成真实数据，"
    "请基于已知信息继续回答；确实需要数据时再重新调用一次。"
)


def repair_tool_call_pairs(messages: list[BaseMessage]) -> list[BaseMessage]:
    """把消息序列修成 OpenAI 兼容接口能接受的样子。

    1. 每条带 tool_calls 的 AIMessage 后面，必须紧跟每个 tool_call_id 对应的 ToolMessage，
       缺哪条补哪条（补一条 status="error" 的占位 ToolMessage）。
    2. 找不到对应 tool_call 的「孤儿」ToolMessage 直接丢弃。
    3. 其它消息原样保留，相对顺序不变。
    """
    repaired: list[BaseMessage] = []
    filled: list[str] = []
    dropped: list[str] = []

    i, total = 0, len(messages)
    while i < total:
        message = messages[i]

        # 孤儿 ToolMessage：前面没有等着它的 tool_calls，接口同样会报 400
        if isinstance(message, ToolMessage):
            dropped.append(message.tool_call_id)
            i += 1
            continue

        repaired.append(message)
        i += 1

        if not (isinstance(message, AIMessage) and message.tool_calls):
            continue

        expected = [call.get("id") for call in message.tool_calls]

        # 1.收集紧随其后的 ToolMessage
        answered: dict[str, ToolMessage] = {}
        while i < total and isinstance(messages[i], ToolMessage):
            tool_message = messages[i]
            if (
                tool_message.tool_call_id in expected
                and tool_message.tool_call_id not in answered
            ):
                answered[tool_message.tool_call_id] = tool_message
            else:
                dropped.append(tool_message.tool_call_id)
            i += 1

        # 2.缺哪个补哪个，保证数量和顺序都对齐
        for call_id in expected:
            tool_message = answered.get(call_id)
            if tool_message is None:
                filled.append(call_id)
                tool_message = ToolMessage(
                    content=MISSING_TOOL_CONTENT,
                    tool_call_id=call_id,
                    status="error",
                )
            repaired.append(tool_message)

    if filled or dropped:
        logger.warning(
            f"修复了残缺的 tool_calls 历史：补齐 {len(filled)} 条，丢弃孤儿 {len(dropped)} 条",
            filled_tool_call_ids=filled,
            dropped_tool_call_ids=dropped,
        )

    return repaired