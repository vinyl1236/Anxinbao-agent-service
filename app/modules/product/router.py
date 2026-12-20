from fastapi import APIRouter, Depends
from sqlalchemy.ext.asyncio import AsyncSession

from app.infra.database import get_session
from app.modules.product.schemas import ProductResponse
from app.modules.product.service import ProductService

router = APIRouter(prefix="/api/v1/products", tags=["products"])

#当前函数负责处理 GET 请求，并且返回一个由 ProductResponse 组成的产品列表。
@router.get("", response_model=list[ProductResponse])   #路径参数
#这是一个异步的产品列表接口。URL 里可以选填 category 来筛选分类；
#数据库 Session 不用我手动创建，FastAPI 会通过 get_session() 自动创建并在请求结束后关闭
async def list_products(
    category: str | None = None,                              #查询参数
    #不要我手动创建数据库 Session，交给 FastAPI 自动创建、自动传入、请求结束后自动关闭。
    session: AsyncSession = Depends(get_session),
) -> list[ProductResponse]:
    # 1.获取Service
    service = ProductService(session)
    # 2.查询并返回产品列表
    return await service.list_products(category)