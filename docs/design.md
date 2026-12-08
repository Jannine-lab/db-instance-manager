# 数据库实例管理系统 — 开发设计文档

## 1. 概述与设计目标

### 1.1 背景与范围
本系统用于统一管理企业内部的数据库实例资产，覆盖以下核心能力：
- 多维度资产建模与管理：部门（`Department`）、集群（`Cluster`）、数据库实例（`DatabaseInstance`）。
- 标准化 RESTful API 与主动网络探测：全模型 CRUD 接口及按需 TCP 端口可达性探测。
- 凭据全生命周期安全治理：账号密码字段级加密落库、接口与后台脱敏、每 12 小时自动随机轮换并加密审计记录。
- 自动化资产统计：每日 00:00 按部门与集群维度统计实例数量并幂等入库。
- 全链路性能观测：HTTP 中间件统一统计每次请求耗时、注入响应头并识别慢请求。
- 可视化控制台：内置零外部 CDN 依赖的 Web 界面，直观呈现图表统计、运维操作与实时耗时指标。

### 1.2 非功能性目标
- **安全性**：敏感字段禁止明文入库、禁止在接口响应或后台列表回显，密钥禁止硬编码于代码仓库。
- **幂等性与容错**：每日定时统计支持任意次重跑不产生脏数据；批量密码轮换实现单实例异常隔离。
- **并发可靠性**：默认采用 SQLite，同时通过 WAL 模式与锁等待机制保证 Docker Compose 多容器并发写入不发生锁表。
- **可维护与可测试**：业务逻辑下沉至独立服务层（`services/`），API、Celery 任务与单元测试复用同一核心实现。

---

## 2. 系统总体架构

### 2.1 运行拓扑

```mermaid
flowchart LR
    Client["浏览器 / API 调用方"] --> Web["Gunicorn + Django Web<br/>RequestTimingMiddleware"]
    Web --> Dashboard["Dashboard View (/)"]
    Web --> API["DRF ViewSets (/api/v1/)"]
    API --> Services["Domain Services<br/>probe / rotation / statistics"]
    Services --> ORM["Django ORM<br/>EncryptedTextField"]
    ORM --> SQLite[("SQLite Volume<br/>WAL + busy_timeout")]
    Beat["Celery Beat<br/>12h / 00:00"] --> Redis[("Redis Broker & Backend")]
    Redis --> Worker["Celery Worker"]
    Worker --> Services
    Services -. "TCP 探测" .-> TargetDB["目标数据库实例<br/>host:port"]
```

### 2.2 代码分层职责

| 层级 | 目录 / 模块 | 职责边界 |
| --- | --- | --- |
| 配置与入口层 | `config/settings.py`、`config/urls.py`、`config/celery.py` | 环境变量加载、Django/DRF/Celery 配置、定时任务调度表与路由分发 |
| 公共基础设施层 | `core/fields.py`、`core/middleware.py`、`core/exceptions.py`、`core/signals.py`、`core/models.py` | 透明加密字段、请求耗时中间件、异常规范化、SQLite 并发参数初始化、公共抽象模型 |
| 数据模型层 | `instances/models.py` | 数据库表结构、外键删除策略、唯一约束与查询索引 |
| 领域服务层 | `instances/services/probe.py`、`rotation.py`、`statistics.py` | 无 HTTP/Broker 耦合的核心业务逻辑实现 |
| 接口与展示层 | `instances/views.py`、`serializers.py`、`filters.py`、`templates/` | 参数校验、序列化脱敏、过滤分页、OpenAPI 描述与可视化控制台渲染 |
| 异步调度层 | `instances/tasks.py` | Celery `@shared_task` 薄封装，负责序列化参数转换与调用服务层 |

---

## 3. 数据模型与数据库设计

### 3.1 实体关系图（ER）

```mermaid
erDiagram
    Department ||--o{ DatabaseInstance : "owns (PROTECT)"
    Cluster ||--o{ DatabaseInstance : "hosts (PROTECT)"
    DatabaseInstance ||--o{ PasswordRotationLog : "rotates (CASCADE)"
    Department ||--o{ DailyInstanceStat : "aggregates (CASCADE)"
    Cluster ||--o{ DailyInstanceStat : "aggregates (CASCADE)"
```

### 3.2 核心建模决策
1. **部门与集群解耦**：企业中单个共享集群可承载多个部门的数据库实例，单个部门亦可能跨地域部署于多个集群。将 `department` 与 `cluster` 同时作为 `DatabaseInstance` 的直接外键，既符合第三范式（3NF），也使按「部门 × 集群」二维交叉统计具备真实业务区分度。
2. **外键保护与语义化错误**：`DatabaseInstance` 对 `Department` 和 `Cluster` 使用 `on_delete=PROTECT`，防止误删在用组织或集群引发级联数据丢失；`core/exceptions.py` 捕获 Django `ProtectedError` 并统一转换为 HTTP `409 Conflict`（`code: "resource_in_use"`）。
3. **查询性能优化**：
   - 实例表建立 `(department, cluster)` 联合索引加速每日聚合，建立 `status` 索引加速状态过滤；
   - `(host, port)` 建立联合唯一约束防止同一数据库端点重复录入；
   - 列表视图使用 `select_related("department", "cluster")` 与 `Count("instances")` 注解，彻底消除 N+1 查询。

### 3.3 数据表结构明细

#### 3.3.1 `instances_department`（部门表）
| 字段 | 类型 | 约束 | 说明 |
| --- | --- | --- | --- |
| `id` | `BigAutoField` | PK | 主键 |
| `name` | `CharField(100)` | `UNIQUE` | 部门名称 |
| `code` | `CharField(50)` | `UNIQUE` | 部门编码 |
| `owner` | `CharField(100)` | 可空字符串 | 负责人 |
| `description` | `TextField` | 可空字符串 | 描述 |
| `created_at` / `updated_at` | `DateTimeField` | 自动维护 | 创建 / 更新时间 |

#### 3.3.2 `instances_cluster`（集群表）
| 字段 | 类型 | 约束 | 说明 |
| --- | --- | --- | --- |
| `id` | `BigAutoField` | PK | 主键 |
| `name` | `CharField(100)` | `UNIQUE` | 集群名称 |
| `code` | `CharField(50)` | `UNIQUE` | 集群编码 |
| `environment` | `CharField(20)` | 枚举 `dev/staging/prod` | 所属环境，默认 `prod` |
| `region` | `CharField(64)` | 可空字符串 | 机房 / 地域 |
| `description` | `TextField` | 可空字符串 | 描述 |
| `created_at` / `updated_at` | `DateTimeField` | 自动维护 | 创建 / 更新时间 |

#### 3.3.3 `instances_databaseinstance`（数据库实例表）
| 字段 | 类型 | 约束 / 索引 | 说明 |
| --- | --- | --- | --- |
| `id` | `BigAutoField` | PK | 主键 |
| `name` | `CharField(128)` | `UNIQUE` | 实例唯一名称 |
| `engine` | `CharField(32)` | 枚举 `mysql/postgresql/redis/mongodb/oracle/other` | 数据库引擎 |
| `host` | `CharField(255)` | 联合唯一 `(host, port)` | IP 或域名 |
| `port` | `PositiveIntegerField` | `1..65535`，联合唯一 `(host, port)` | TCP 端口 |
| `role` | `CharField(20)` | 枚举 `primary/replica/standalone` | 节点角色 |
| `status` | `CharField(20)` | 索引，枚举 `active/maintenance/offline` | 运行状态 |
| `department_id` | `ForeignKey` | `PROTECT`，联合索引 `(department, cluster)` | 所属部门 |
| `cluster_id` | `ForeignKey` | `PROTECT`，联合索引 `(department, cluster)` | 所属集群 |
| `username` | `CharField(128)` | 非空 | 维护账号 |
| `password` | `EncryptedTextField` | 非空 | Fernet 加密存储的密文密码 |
| `password_rotated_at` | `DateTimeField` | 可空 | 最近一次成功轮换时间 |
| `last_probe_reachable` | `BooleanField` | 可空 | 最近一次 TCP 探测是否可达 |
| `last_probe_latency_ms` | `FloatField` | 可空 | 最近一次 TCP 探测耗时（ms） |
| `last_probed_at` | `DateTimeField` | 可空 | 最近一次探测时间 |
| `description` | `TextField` | 可空字符串 | 备注 |

#### 3.3.4 `instances_passwordrotationlog`（密码轮换审计表）
| 字段 | 类型 | 约束 / 索引 | 说明 |
| --- | --- | --- | --- |
| `id` | `BigAutoField` | PK | 主键 |
| `instance_id` | `ForeignKey` | `CASCADE` | 关联数据库实例 |
| `username` | `CharField(128)` | 非空 | 轮换时刻账号快照 |
| `encrypted_password` | `EncryptedTextField` | 可空字符串 | 新密码的加密快照（失败时为空） |
| `trigger_source` | `CharField(20)` | 枚举 `scheduled/manual` | 定时轮换 / 手动触发 |
| `status` | `CharField(20)` | 枚举 `success/failed` | 执行结果 |
| `error_message` | `TextField` | 可空字符串 | 失败原因 |
| `rotated_at` | `DateTimeField` | 索引，自动写入 | 轮换时间 |

#### 3.3.5 `instances_dailyinstancestat`（每日实例统计表）
| 字段 | 类型 | 约束 / 索引 | 说明 |
| --- | --- | --- | --- |
| `id` | `BigAutoField` | PK | 主键 |
| `stat_date` | `DateField` | 索引，联合唯一 `(stat_date, department, cluster)` | 统计日期 |
| `department_id` | `ForeignKey` | `CASCADE`，联合唯一 | 统计维度：部门 |
| `cluster_id` | `ForeignKey` | `CASCADE`，联合唯一 | 统计维度：集群 |
| `instance_count` | `PositiveIntegerField` | 非空 | 该维度下实例总数 |
| `active_count` | `PositiveIntegerField` | 默认 `0` | 该维度下运行中实例数 |
| `created_at` / `updated_at` | `DateTimeField` | 自动维护 | 入库 / 更新时间 |

### 3.4 SQLite 多容器并发设计
在 `core/apps.py` 启动时监听 Django `connection_created` 信号，由 `core/signals.py` 在每次建立 SQLite 连接时自动配置：
- `PRAGMA foreign_keys=ON;`（启用外键完整性约束）
- 文件型 SQLite 额外启用：
  - `PRAGMA journal_mode=WAL;`（写前日志，支持并发读写）
  - `PRAGMA synchronous=NORMAL;`（兼顾性能与持久化安全）
  - `PRAGMA busy_timeout=5000;`（配合 `DATABASES['default']['OPTIONS']['timeout'] = 20`，避免并发写瞬间抛锁表异常）

---

## 4. 核心模块详细设计

### 4.1 敏感字段透明加密（`core/fields.py`）
1. **加密原语**：采用 `cryptography.fernet.MultiFernet`（底层 AES-128-CBC + HMAC-SHA256 认证加密，自带随机 IV，相同明文每次落库密文不同）。
2. **存储格式**：统一携带版本前缀 `fernet:v1:`，既便于排障区分密文与异常数据，也为后续算法升级保留版本标识。
3. **ORM 透明加解密**：
   - 继承 `models.TextField`，避免密文膨胀导致 `CharField` 长度截断；
   - `get_prep_value` 在 `.save()` 与 `QuerySet.update()` 前加密；
   - `from_db_value` 在数据库查询返回 Python 对象时解密。
4. **密钥管理与无停机轮换**：
   - 从环境变量 `FIELD_ENCRYPTION_KEYS` 读取逗号分隔的多把 Fernet 密钥：首把用于加密新值，全部密钥均可用于解密历史值；
   - 提供 `rotate_ciphertext()` 调用 `MultiFernet.rotate`，按「新增主密钥至首位 → 后台重加密存量密文 → 移除旧密钥」三步实现零停机密钥轮换；
   - `DJANGO_DEBUG=false` 时若未显式配置有效密钥，系统启动阶段直接抛出 `ImproperlyConfigured` 阻止带缺陷上线；`DJANGO_DEBUG=true` 时允许基于 `SECRET_KEY` 派生开发密钥并发出 `RuntimeWarning`。

### 4.2 密码随机轮换与故障隔离（`instances/services/rotation.py`）
1. **强随机密码生成**：
   - 使用密码学安全随机数模块 `secrets`（CSPRNG），默认生成 24 位（下限 12 位）；
   - 强制从大写字母、小写字母、数字以及 DSN/Shell 安全特殊字符集 `!^*_-+=`（规避 `@ : / ?`、引号、空白等连接串冲突字符）中各抽取至少 2 位，补齐剩余长度后使用 `secrets.SystemRandom().shuffle` 打乱。
2. **可扩展同步抽象**：
   - 定义 `CredentialApplier` 协议接口 `apply_password(instance, new_password)`；
   - 默认实现 `LocalRecordCredentialApplier` 记录变更日志，生产环境可按 `instance.engine` 注入对应驱动执行真实数据库 `ALTER USER` / `ACL SETUSER`。
3. **单实例事务与批量故障隔离**：

```mermaid
sequenceDiagram
    participant Task as Celery 12h 任务
    participant Service as rotate_all_passwords
    participant Applier as CredentialApplier
    participant DB as SQLite (transaction.atomic)

    Task->>Service: 遍历全部 DatabaseInstance
    loop 每个实例独立 try/except
        Service->>Service: generate_strong_password(24)
        Service->>Applier: apply_password(instance, new_password)
        alt 应用成功
            Applier-->>Service: OK
            Service->>DB: 更新 instance.password(加密) & rotated_at<br/>写入 PasswordRotationLog(SUCCESS, 加密快照)
        else 应用失败
            Applier-->>Service: Raise Exception
            Service->>DB: 保留原密码不变<br/>写入 PasswordRotationLog(FAILED, error_message)
        end
    end
    Service-->>Task: 返回汇总 {total, succeeded, failed, failed_instance_ids}
```

### 4.3 TCP 端口可达性主动探测（`instances/services/probe.py`）
- 入口：`POST /api/v1/instances/{id}/probe/`，接收可选参数 `timeout`（校验范围 `0.1 <= timeout <= TCP_PROBE_MAX_TIMEOUT`，默认 `3.0s`，上限 `10.0s`）。
- 探测实现：基于 `socket.create_connection((host, port), timeout=effective_timeout)` 并使用 `with` 上下文确保连接建立后立即释放 Socket；外层以 `time.perf_counter()` 精确计算毫秒级延迟。
- 异常分类映射：
  - `TimeoutError` / `socket.timeout` → `TCP connection timed out after {timeout:.2f}s`
  - `socket.gaierror` → `DNS resolution failed: ...`
  - `ConnectionRefusedError` → `Connection refused`
  - 其他 `OSError` → 原始系统错误描述
- 快照更新：使用 `instance.save(update_fields=["last_probe_reachable", "last_probe_latency_ms", "last_probed_at", "updated_at"])`，避免整行保存触发 `password` 字段被无意义重加密。

### 4.4 每日 00:00 多维度统计入库（`instances/services/statistics.py`）
1. **时区统一**：Django `TIME_ZONE` 与 Celery `CELERY_TIMEZONE` 统一设置为 `Asia/Shanghai`（`USE_TZ = True`、`CELERY_ENABLE_UTC = True`），保证 `crontab(hour=0, minute=0)` 准确在东八区 00:00 触发，默认统计日期取 `timezone.localdate()`。
2. **数据库层聚合**：使用 ORM `values("department_id", "cluster_id").annotate(instance_count=Count("id"), active_count=Count("id", filter=Q(status="active")))` 直接在数据库内完成分组统计。
3. **严格幂等入库**：
   - 在 `transaction.atomic()` 中逐组执行 `DailyInstanceStat.objects.update_or_create(stat_date=target_date, department_id=..., cluster_id=..., defaults=...)`；
   - 收集本次聚合出现的维度集合 `seen_pairs`，删除同 `stat_date` 下不在 `seen_pairs` 中的历史残留记录，确保当日实例删改后重跑或定时任务重试均严格幂等。
4. **参数序列化安全**：Celery 任务 `collect_daily_instance_stats(stat_date_str=None)` 接收 ISO 日期字符串而非 Python `date` 对象，兼容 Celery JSON 序列化规范。

### 4.5 HTTP 请求耗时中间件（`core/middleware.py`）
- 注册于 `MIDDLEWARE` 列表首位，完整覆盖所有下游中间件与视图执行耗时。
- 计时采用单调时钟 `time.perf_counter()`，不受 NTP 校时或系统时钟回拨影响。
- 通过 `try ... finally` 保障即使视图抛出未捕获异常仍记录 `status=500` 与耗时。
- 正常响应自动注入 `X-Request-Duration-Ms`（保留 2 位小数）；日志通过 `request.timing` logger 输出请求方法、完整路径、状态码、耗时与客户端 IP（支持 `X-Forwarded-For`），超过 `SLOW_REQUEST_THRESHOLD_MS` 时升级为 `WARNING` 并附加 `[SLOW REQUEST]` 标识。

### 4.6 可视化控制台设计（`instances/templates/instances/`）
- **零外部构建与离线可用**：基于 Django 模板分片（`dashboard.html` + `_styles.html` + `_scripts.html`）+ 原生 JS + 纯 SVG，在 `DEBUG=false` + Gunicorn 下无需额外静态文件代理或外部 CDN。
- **视觉与交互体系**：
  - 定义 4px 间距尺与浅/深色双主题语义变量（`--ui-*`、`--chart-c1..c6`），确保正文与主操作对比度达 WCAG 2.2 AA（≥ 4.5:1），数字列统一 `tabular-nums`。
  - 数据可视化组件：部门 × 集群水平堆叠条形图（SVG）、数据库引擎分布环形图（SVG）与运行状态堆叠占比条、最近请求耗时柱状趋势图（SVG）。
  - 实时中间件遥测：统一 `apiFetch` 封装自动读取每次响应的 `X-Request-Duration-Ms` 头，驱动顶部实时耗时胶囊、总览均值 KPI 与耗时监控抽屉，同时自动携带 `X-CSRFToken` 兼容已登录 Django Admin 的浏览器会话。
  - 无障碍细节：提供 Skip Link、分段 Tab 键盘方向键切换、可见 `:focus-visible` 焦点环、抽屉/弹窗 `Esc` 关闭与焦点恢复、关闭态抽屉同步设置 `inert` 与 `visibility: hidden`，并遵循 `prefers-reduced-motion` 与 `prefers-reduced-transparency`。

---

## 5. 接口契约与脱敏规范

### 5.1 核心接口汇总

| 方法 | 路径 | 用途 | 关键行为 |
| --- | --- | --- | --- |
| `GET` | `/` | 可视化管理控制台 | 渲染 HTML 控制台并携带 `X-Request-Duration-Ms` |
| `GET` | `/health/` | 服务健康检查 | 执行 `SELECT 1` 验证数据库连通性 |
| `GET/POST` | `/api/v1/departments/` | 部门列表 / 新增 | 列表附带 `instance_count` 注解 |
| `GET/PUT/PATCH/DELETE` | `/api/v1/departments/{id}/` | 部门详情 / 修改 / 删除 | 有实例引用时删除返回 `409 Conflict` |
| `GET/POST` | `/api/v1/clusters/` | 集群列表 / 新增 | 支持按 `environment`、`region` 过滤 |
| `GET/PUT/PATCH/DELETE` | `/api/v1/clusters/{id}/` | 集群详情 / 修改 / 删除 | 有实例引用时删除返回 `409 Conflict` |
| `GET/POST` | `/api/v1/instances/` | 实例列表 / 新增 | 新增必填 `password`；响应隐藏明文 |
| `GET/PUT/PATCH/DELETE` | `/api/v1/instances/{id}/` | 实例详情 / 修改 / 删除 | 更新省略 `password` 时保留原加密密码 |
| `POST` | `/api/v1/instances/{id}/probe/` | 主动 TCP 端口探测 | 返回 `reachable`、`latency_ms`、`error`、`probed_at` |
| `POST` | `/api/v1/instances/{id}/rotate-password/` | 手动触发单实例轮换 | 成功返回 `200`，应用失败返回 `502` |
| `GET` | `/api/v1/instances/{id}/rotation-logs/` | 查询密码轮换日志 | 分页返回加密归档状态，绝不回显密码 |
| `GET` | `/api/v1/stats/daily/` | 查询每日统计报表 | 支持按日期区间、部门、集群过滤 |
| `POST` | `/api/v1/stats/daily/collect/` | 手动触发统计入库 | 幂等执行并返回汇总统计 |

### 5.2 安全脱敏边界
- `DatabaseInstanceSerializer`：`password` 为 `write_only=True`，响应仅返回 `has_password: bool` 与 `password_rotated_at`。
- `PasswordRotationLogSerializer`：不包含 `encrypted_password` 字段，仅返回 `has_encrypted_password: bool`。
- `DatabaseInstanceAdmin` 与 `PasswordRotationLogAdmin`：显式配置 `exclude = ("password",)` 与 `exclude = ("encrypted_password",)`。

---

## 6. 容器编排与部署设计

`docker-compose.yml` 编排四个服务并确保确定性启动顺序：
1. `redis`（`redis:7-alpine`）：提供 Celery Broker（DB 0）与 Result Backend（DB 1），通过 `redis-cli ping` 健康检查。
2. `web`：基于 `python:3.12-slim` 构建，启动时先执行 `python manage.py migrate --noinput`，随后启动 2 Worker 的 Gunicorn 服务；通过内置 Python `urllib` 探测 `/health/` 完成健康检查。
3. `celery_worker`：等待 `redis` 与 `web` 均 `service_healthy`（确保迁移已完成）后启动，挂载同一 `sqlite_data:/app/data` 卷。
4. `celery_beat`：等待 `redis` 与 `web` 均 `service_healthy` 后启动，调度持久化文件写入 `/app/data/celerybeat-schedule`。

---

## 7. 测试与质量验证

| 测试模块 | 验证重点 |
| --- | --- |
| `tests/test_models_and_encryption.py` | 原生 SQL 直查确认密文前缀且不含明文、`QuerySet.update` 加密、`MultiFernet` 双密钥灰度轮换与旧密钥下线、`(host, port)` 唯一约束、`PROTECT` 保护 |
| `tests/test_crud_api.py` | 全实体 CRUD、删除被引用部门返回 `409 Conflict`、密码隐藏与 `PATCH`/`PUT` 省略保留、`django_assert_num_queries(2)` 零 N+1 验证、`/health/` 与 OpenAPI 端点 |
| `tests/test_tcp_probe.py` | 本地真实监听 Socket 连通探测、连接被拒、连接超时、超范围 `timeout` 参数 `400` 校验 |
| `tests/test_password_rotation.py` | 密码复杂度与随机性、12h Celery Beat 调度定义、批量定时任务双表密文校验、故障注入单实例隔离、手动轮换与审计日志 API |
| `tests/test_daily_stats.py` | 每日 00:00 Beat 调度与 `Asia/Shanghai` 时区校验、多维聚合统计、重跑与实例删除后的严格幂等性、统计查询与补跑 API |
| `tests/test_timing_middleware.py` | `X-Request-Duration-Ms` 响应头注入、正常 `INFO` 日志、慢请求 `WARNING` 日志、视图异常 `status=500` 兜底记录 |
| `tests/test_dashboard.py` | 首页 HTML 渲染与耗时响应头、`seed_demo_data` 幂等性 |

静态与运行时检查命令：
- `pytest`（全套 27 项自动化测试）
- `python manage.py check`（Django 系统检查）
- `python manage.py spectacular --validate --fail-on-warn --file /dev/null`（OpenAPI 3 Schema 零告警校验）

---

## 8. 生产环境演进规划

当前实现完整满足企业中小规模场景与本地/容器化部署要求，面向大规模生产环境可按以下路径平滑演进：
1. **真实数据库无损改密**：按数据库引擎实现 `CredentialApplier`（如 MySQL 8.0 Dual Password `RETAIN CURRENT PASSWORD` 或双账号蓝绿切换），并引入 `PENDING → ACTIVE` 两阶段状态机防止跨系统双写不一致。
2. **大规模轮换并发与锁控制**：将 `rotate_all_instance_passwords` 拆分为单实例子任务（Fan-out）并配合 Redis 分布式锁（防任务重入）与 `rate_limit` 限流。
3. **鉴权与网络访问控制**：接入企业 SSO/JWT 与 RBAC 角色权限；实例录入与 TCP 探测增加内网网段白名单校验以防范 SSRF。
4. **密钥托管与监控升级**：接入 KMS / HashiCorp Vault 托管主密钥；在 `RequestTimingMiddleware` 中按路由模板接入 Prometheus Histogram（P50/P95/P99）与 OpenTelemetry Trace。
5. **数据库水平扩展**：所有 ORM 查询与迁移均无 SQLite 方言依赖，切换至 PostgreSQL / MySQL 仅需调整 `DATABASES` 配置，SQLite 专属 WAL 信号会自动按 `connection.vendor` 跳过。
