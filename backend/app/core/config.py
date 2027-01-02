from functools import lru_cache
from pathlib import Path

from pydantic import AliasChoices, Field
from pydantic_settings import BaseSettings, SettingsConfigDict

# backend/app/core/config.py 向上两级即 backend/ 目录
BACKEND_DIR = Path(__file__).resolve().parents[2]
# 锚定到 backend/.env 的绝对路径，避免从仓库根等其它工作目录启动时按 cwd 相对路径找不到文件
ENV_FILE = BACKEND_DIR / ".env"


class Settings(BaseSettings):

    model_config = SettingsConfigDict(
        env_file=ENV_FILE,  ## 始终读取 backend/.env（绝对路径，与启动时的 cwd 无关）
        env_file_encoding="utf-8",  ## 指定读取 .env 文件时使用的字符编码
        case_sensitive=False,  ## 环境变量名匹配不区分大小写
        extra="ignore",  ## .env 中尚未在本阶段建模的键（DEEPSEEK/DASHSCOPE/COS/微信等）先忽略，避免启动即 ValidationError；P2 起按需补声明
    )
    
    app_name: str = Field(default="dz-knowledge-challenge")
    app_env: str = Field(default="development")
    app_version: str = Field(default="0.1.0")
    api_v1_prefix: str = Field(default="/api/v1")
    debug: bool = Field(default=True)
    # 代码入口（python -m app.main）监听的地址与端口；0.0.0.0 便于局域网真机访问，
    # 正式部署放在 Nginx 后面时应改为 127.0.0.1
    app_host: str = Field(default="0.0.0.0")
    app_port: int = Field(default=8000, ge=1, le=65535)
    # CORS 允许来源（逗号分隔）；默认 * 允许任意来源（Bearer token 鉴权不使用 Cookie，
    # 因此关闭 credentials）；生产环境应通过环境变量改为明确的域名白名单
    cors_allow_origins: str = Field(default="*")

    app_api_key: str = Field(default="dev-api-key-123")

    # 模型切换：调用级参数优先，未传时使用这里的默认值；首发支持 deepseek、qwen
    default_llm_provider: str = Field(default="deepseek")
    default_model: str = Field(default="deepseek-chat")
    supported_models: str = Field(default="deepseek-chat,qwen-plus")

    # DeepSeek（OpenAI 兼容协议）
    deepseek_api_key: str = Field(default="")
    deepseek_base_url: str = Field(default="https://api.deepseek.com")
    deepseek_model: str = Field(default="deepseek-chat")

    # 阿里百炼 / Qwen（OpenAI 兼容协议；Qwen 复用 DASHSCOPE_API_KEY）
    dashscope_api_key: str = Field(default="")
    dashscope_base_url: str = Field(
        default="https://dashscope.aliyuncs.com/compatible-mode/v1"
    )
    qwen_base_url: str = Field(default="")  ## 优先使用 QWEN_BASE_URL，为空时回退 dashscope_base_url
    qwen_model: str = Field(default="qwen-plus")

    # LLM 运行时默认参数（所有 provider 共用，构建 ChatOpenAI 时传入）
    llm_timeout_seconds: float = Field(default=60.0, gt=0)
    llm_max_retries: int = Field(default=2, ge=0)
    # 模型实例缓存 TTL（秒）；设为 0 关闭缓存
    llm_cache_ttl_seconds: float = Field(default=3600.0, ge=0)

    # Tavily 联网搜索（AI 出题参考资料，T13 新增）
    tavily_api_key: str = Field(default="")
    # 全局联网搜索开关（默认开启）；关闭后不调用 Tavily，搜索上下文为空，出题不受影响
    enable_web_search: bool = Field(default=True)
    # 搜索 Agent 整体超时（秒）
    web_search_timeout_seconds: float = Field(default=30.0, gt=0)
    # 单次搜索结果条数硬上限（AI 可动态设置 1~该值）
    web_search_max_results: int = Field(default=5, ge=1, le=20)
    # 搜索 Agent 最多工具调用次数（AI 自主决定调用时机，代码兜底上限）
    web_search_max_tool_calls: int = Field(default=4, ge=1, le=10)
    # 注入出题 Prompt 的搜索参考资料最大字符数
    web_search_context_max_chars: int = Field(default=4000, ge=100)
    # 单条搜索结果正文/摘要截断长度
    web_search_result_item_max_chars: int = Field(default=1200, ge=50)
    # 单个 URL 提取正文截断长度
    web_search_extract_item_max_chars: int = Field(default=1500, ge=50)
    # 搜索地区默认值（先只支持国内；设为空则不传 country）
    web_search_default_country: str = Field(default="china")
    # 异步出题任务总超时（秒，覆盖搜索 + 出题 LLM + 题目配图）
    quiz_task_timeout_seconds: float = Field(default=240.0, gt=0)
    # 出题接口防重与限流（T14）
    # 单个身份（登录用户 ID 或游客 IP）每分钟允许发起的出题请求次数（同步 + 异步共享窗口）
    quiz_generate_rate_limit_per_minute: int = Field(default=10, ge=1)
    # 单个登录用户同时进行中的异步出题任务上限（pending/running）
    quiz_max_active_tasks_per_user: int = Field(default=2, ge=1)
    # 全局同时进行中的异步出题任务上限（pending/running）
    quiz_max_active_tasks_global: int = Field(default=20, ge=1)

    # ---- 知识库 / RAG（T15） ----
    # 百炼向量模型（OpenAI 兼容接口）
    dashscope_embedding_model: str = Field(default="text-embedding-v4")
    # text-embedding-v4 默认输出 1024 维；与 langchain_pg_embedding.embedding vector(1024) 对齐
    kb_embedding_dimension: int = Field(default=1024, ge=1)
    # 文档上传与保留策略
    kb_upload_dir: str = Field(default="./data/uploads")
    kb_max_file_size_mb: int = Field(default=10, ge=1)
    kb_max_documents_per_user: int = Field(default=10, ge=1)
    kb_retention_days: int = Field(default=7, ge=1)
    # 过期文档周期清理间隔（秒）
    kb_cleanup_interval_seconds: int = Field(default=3600, ge=1)
    # 分块参数（目标约 600~800 字，overlap 100~150）
    kb_chunk_size: int = Field(default=700, ge=100, le=4000)
    kb_chunk_overlap: int = Field(default=120, ge=0, le=1000)
    # 混合检索参数：向量召回 + 关键词召回 → RRF 融合 → Rerank → top_k
    kb_dense_fetch_k: int = Field(default=20, ge=1, le=100)
    kb_keyword_fetch_k: int = Field(default=20, ge=1, le=100)
    kb_fusion_candidate_k: int = Field(default=12, ge=1, le=50)
    kb_rrf_k: int = Field(default=60, ge=1)
    kb_keyword_min_similarity: float = Field(default=0.05, ge=0.0, le=1.0)
    kb_retrieve_top_k: int = Field(default=4, ge=1, le=20)
    # DashScope Rerank：超时/异常/未配置 key 自动降级为 RRF 排序结果
    rerank_enabled: bool = Field(default=True)
    dashscope_rerank_model: str = Field(default="gte-rerank-v2")
    rerank_top_n: int = Field(default=4, ge=1, le=20)
    rerank_timeout_seconds: float = Field(default=10.0, gt=0)
    # 注入出题 Prompt 的知识库上下文最大字符数
    rag_context_max_chars: int = Field(default=3200, ge=100)

    # ---- 题目 AI 配图（T16，DashScope 千问-文生图 qwen-image） ----
    dashscope_image_model: str = Field(default="qwen-image-3.5")
    # 生图专用 API Key（留空时回退 dashscope_api_key）；
    # 部分 sk-ws- 工作空间 Key 按用途限定权限范围，Embedding 与生图可能需要各自的 Key
    dashscope_image_api_key: str = Field(default="")
    # 图像生成使用的原生 DashScope API 地址（与 OpenAI 兼容模式的 dashscope_base_url 不同）；
    # 留空时自动从 dashscope_base_url 派生（/compatible-mode/v1 -> /api/v1）
    dashscope_image_base_url: str = Field(default="")
    image_gen_size: str = Field(default="512*512")
    # 每个登录用户每天可成功生成的配图张数上限
    image_gen_daily_limit: int = Field(default=10, ge=1)
    # 单次批量生图的最大并发数（信号量限流）
    image_gen_max_concurrency: int = Field(default=5, ge=1)

    # ---- 腾讯云 COS 对象存储（头像、题目配图） ----
    cos_secret_id: str = Field(default="")
    cos_secret_key: str = Field(default="")
    cos_region: str = Field(default="")
    cos_bucket: str = Field(default="")
    # 题目配图对象前缀
    cos_upload_prefix: str = Field(default="quiz-images/")
    # 用户头像对象前缀
    cos_avatar_prefix: str = Field(default="avatars/")
    # 可选自定义访问域名；留空则使用 COS 默认域名
    cos_domain: str = Field(default="")

    # JWT 签发/解析密钥（与源项目同算法 HS256；生产环境必须替换为强随机值）
    jwt_secret: str = Field(default="change-me-in-production")
    # JWT 有效期（分钟）
    jwt_expire_minutes: int = Field(default=1440, gt=0)
    # 开发环境 mock 登录开关（生产环境即使为 true 也强制关闭）
    mock_login_enabled: bool = Field(default=False)

    # 微信小程序登录凭证（仅后端读取，禁止提交真实密钥）
    # 同时兼容 WECHAT_APP_* 与简写 WX_APP_* 两套环境变量名
    wechat_app_id: str = Field(
        default="",
        validation_alias=AliasChoices("WECHAT_APP_ID", "WX_APP_ID"),
    )
    wechat_app_secret: str = Field(
        default="",
        validation_alias=AliasChoices("WECHAT_APP_SECRET", "WX_APP_SECRET"),
    )

    # 内容安全过滤词表：逗号分隔，默认沿用源项目 11 个关键词
    blocked_keywords: str = Field(
        default="暴力,色情,赌博,毒品,自杀,恐怖,炸弹,爆炸,入侵,黑客攻击,武器"
    )

    # 应用侧数据库唯一契约：SQLAlchemy 2.x 异步引擎 URL（+asyncpg 驱动）。
    # 默认值仅用于本机开发，与 docker-compose.yml 提供的开发库一致；
    # 生产环境必须通过环境变量 DATABASE_URL 注入，不要在代码或镜像中携带真实密码。
    database_url: str = Field(
        default="postgresql+asyncpg://dzlearn:dzlearn_dev_pwd@127.0.0.1:5434/yu_ai_learn"
    )

    # SQLAlchemy 异步连接池参数（默认使用 AsyncAdaptedQueuePool）
    db_pool_size: int = Field(default=5)  ## 常驻连接数
    db_max_overflow: int = Field(default=10)  ## 突发流量下允许超出 pool_size 的最大连接数
    db_pool_pre_ping: bool = Field(default=True)  ## 取连接前先 ping，避免拿到已被数据库/网络关闭的死连接

    @property
    def kb_upload_path(self) -> Path:
        """知识库上传根目录：相对路径统一锚定到 backend/ 目录。"""
        path = Path(self.kb_upload_dir)
        if not path.is_absolute():
            path = BACKEND_DIR / path
        return path


@lru_cache
def get_settings() -> Settings:
    return Settings()


settings = get_settings()