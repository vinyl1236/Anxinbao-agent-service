import httpx
from langchain.agents import create_agent
from langchain.agents.middleware import ToolErrorMiddleware, wrap_model_call
from langchain.chat_models import init_chat_model
from langgraph.checkpoint.postgres.aio import AsyncPostgresSaver

from app.agents.message_repair import repair_tool_call_pairs
from app.agents.schemas import InsuranceAgentContext
from app.agents.tools import query_candidate_products, save_insurance_plan
from app.core.config import settings
from app.core.logging import get_logger
logger = get_logger(__name__)


SYSTEM_PROMPT = """
你是“安心保”的智能保险顾问。
你需要使用专业、准确、容易理解的语言回答用户的保险问题。
当信息不足时，应先向用户追问，不要编造保险产品或保障内容。
"""


@wrap_model_call
async def repair_dangling_tool_calls(request, handler):
    """调用模型前，把 checkpoint 里残缺的 tool_calls 历史补齐。

    见 app/agents/message_repair.py：只要某次工具执行中断过，该 thread 的历史里就会留下
    「有 tool_calls 没有 ToolMessage」的 AIMessage，DeepSeek/OpenAI 会一直返回 400。

    这里只修「发给模型的输入」，不改状态，所以不影响会话历史展示，
    也能让已经中毒的老会话自动恢复正常。
    """
    return await handler(
        request.override(messages=repair_tool_call_pairs(request.messages))
    )


def _handle_tool_error(exc: Exception, request) -> str:
    """工具执行报错时，把错误当成一条 ToolMessage 返回给模型，而不是让整段对话崩掉。

    注意：以前这里不处理异常，工具一抛错就会中断整次运行，
    而「模型已经回复了 tool_calls」这个消息已经写进 checkpoint，
    于是这个会话后面每次请求都会 400 —— 这就是报错的根源。
    """
    tool_name = (request.tool_call or {}).get("name", "unknown")
    logger.warning(
        f"工具 {tool_name} 执行失败：{type(exc).__name__}: {exc}", exc_info=True
    )
    return (
        f"工具 {tool_name} 执行失败（{type(exc).__name__}）。"
        "请如实告诉用户这次没能查到产品数据，可以稍后再试，不要编造产品信息。"
    )


def init_insurance_agent(checkpointer: AsyncPostgresSaver):
    """初始化保险顾问Agent"""

    # 1.初始化模型
    model = init_chat_model(
        model=settings.llm.chat_model,
        model_provider="deepseek",
        api_key=settings.llm.api_key,
        extra_body={"thinking": {"type": "disabled"}},
        http_async_client=httpx.AsyncClient(trust_env=False)
    )

    # 2.创建Agent
    agent = create_agent(
        model=model,
        tools=[query_candidate_products,save_insurance_plan],
        system_prompt=SYSTEM_PROMPT,
        middleware=[
            # 2.1.兜底：调模型前修复残缺的 tool_calls 历史（防 400、自动救活老会话）
            repair_dangling_tool_calls,
            # 2.2.工具异常转成 ToolMessage 返回给模型（防整次运行中断、防 checkpoint 被写坏）
            ToolErrorMiddleware(on_error=_handle_tool_error),
        ],
        checkpointer=checkpointer,
        context_schema=InsuranceAgentContext,  # Context约束
    )
    logger.info("保险顾问Agent初始化成功~✅️")
    return agent