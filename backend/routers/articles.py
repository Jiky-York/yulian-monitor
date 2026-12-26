from fastapi import APIRouter, Depends, Query
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy import select, func
from database import get_db
from models.article import Article
from models.user import User
from auth.dependencies import get_current_user
from schemas import ArticleOut, ArticleListResponse

router = APIRouter(prefix="/api/articles", tags=["articles"])


@router.get("/", response_model=ArticleListResponse)
async def list_articles(
    page: int = Query(1, ge=1),
    page_size: int = Query(20, ge=1, le=100),
    platform: str = Query(None),
    keyword: str = Query(None),
    ai_passed: bool = Query(None),
    db: AsyncSession = Depends(get_db),
    _: User = Depends(get_current_user),
):
    query = select(Article)
    count_query = select(func.count()).select_from(Article)

    if platform:
        query = query.where(Article.platform == platform)
        count_query = count_query.where(Article.platform == platform)
    if keyword:
        query = query.where(Article.keyword.ilike(f"%{keyword}%"))
        count_query = count_query.where(Article.keyword.ilike(f"%{keyword}%"))
    if ai_passed is not None:
        query = query.where(Article.ai_passed == ai_passed)
        count_query = count_query.where(Article.ai_passed == ai_passed)

    total_result = await db.execute(count_query)
    total = total_result.scalar()

    query = query.order_by(Article.id.desc()).offset((page - 1) * page_size).limit(page_size)
    result = await db.execute(query)
    items = result.scalars().all()

    return ArticleListResponse(total=total, page=page, page_size=page_size, items=items)


@router.get("/{article_id}", response_model=ArticleOut)
async def get_article(
    article_id: int,
    db: AsyncSession = Depends(get_db),
    _: User = Depends(get_current_user),
):
    result = await db.execute(select(Article).where(Article.id == article_id))
    article = result.scalar_one_or_none()
    if not article:
        from fastapi import HTTPException
        raise HTTPException(status_code=404, detail="Article not found")
    return article
