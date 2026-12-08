# 数据库实例管理系统（DB Instance Manager）

基于 **Python 3.12 + Django 5.2 + Django REST Framework + Celery + Redis + SQLite** 实现的企业内部数据库实例管理系统。

## 功能对照

| 需求项 | 实现方式与核心代码位置 |
| --- | --- |
| 1. 实例、集群、部门等多表模型设计 | `instances/models.py`：`Department`、`Cluster`、`DatabaseInstance`、`PasswordRotationLog`、`DailyInstanceStat` |
| 2. 对应模型 CRUD 接口 + TCP 端口可达探测 API | `instances/views.py`、`instances/serializers.py`、`instances/services/probe.py`（支持分页、筛选、搜索、OpenAPI Swagger 文档） |
| 3. 账号密码维护 + 每 12 小时随机轮换并加密记录 | `core/fields.py`（`MultiFernet` 透明加解密字段）、`instances/services/rotation.py`、`instances/tasks.py`（`timedelta(hours=12)`） |
| 4. 每天 00:00 按部门和集群维度统计实例数量入库 | `instances/services/statistics.py`（DB 层聚合 + 事务幂等入库）、`instances/tasks.py`（`crontab(hour=0, minute=0)`，时区 `Asia/Shanghai`） |
| 5. 统计每个请求耗时的中间件 | `core/middleware.py`（`RequestTimingMiddleware`：单调高精度计时、注入 `X-Request-Duration-Ms` 响应头、输出结构化耗时日志与慢请求告警） |
| 6. 可视化管理控制台（加分项） | `/` 首页（`instances/templates/instances/dashboard.html`）：零外部 CDN 依赖，提供部门×集群 SVG 统计图、引擎分布环形图、实例 CRUD、一键 TCP 探测、密码轮换审计抽屉、中间件耗时实时监控及浅/深色主题 |

---

## 项目结构

```text
.
├── config/                     # Django 配置、URL 路由、Celery 与 Beat 调度配置
├── core/                       # 公共基础设施
│   ├── fields.py               # EncryptedTextField（MultiFernet 对称认证加密 + 密钥轮换支持）
│   ├── middleware.py           # RequestTimingMiddleware（请求耗时统计中间件）
│   ├── exceptions.py           # DRF 异常处理（ProtectedError -> 409 Conflict）
│   ├── signals.py              # SQLite WAL 模式 & busy_timeout 自动开启
│   └── models.py               # TimestampedModel 抽象基类
├── instances/                  # 数据库实例管理核心业务应用
│   ├── models.py               # 部门、集群、实例、密码轮换记录、每日统计模型
│   ├── serializers.py          # DRF 序列化器（敏感字段 write_only 脱敏）
│   ├── filters.py              # 列表多维过滤
│   ├── views.py                # 可视化首页视图 + CRUD ViewSets + TCP 探测/轮换/统计接口
│   ├── tasks.py                # Celery 定时任务（12h 密码轮换、00:00 每日统计）
│   ├── templates/instances/    # 零外部依赖可视化控制台模板（SVG 图表 + 深浅色 Token）
│   ├── management/commands/    # `seed_demo_data` 演示数据幂等初始化命令
│   └── services/               # 领域服务层（probe / rotation / statistics）
├── tests/                      # pytest 自动化测试套件
├── Dockerfile
├── docker-compose.yml
├── .env.example
└── requirements.txt
```

---

## 核心设计亮点

1. **规范化的多表关联与防误删保护**
   - `DatabaseInstance` 同时关联 `Department` 和 `Cluster`（均为 `on_delete=PROTECT`），支持跨部门共享集群、单部门多集群的真实企业架构，使「部门 × 集群」二维统计具备实际业务意义。
   - 删除仍有关联实例的部门或集群时，自定义异常处理器统一返回 `409 Conflict`（而非 500 报错）。
   - 列表接口通过 `select_related` 和 `Count` 注解消除 N+1 查询（已在自动化测试中用 `django_assert_num_queries` 验证）。
2. **字段级对称认证加密与接口脱敏**
   - 基于 `cryptography.fernet.MultiFernet`（AES-128-CBC + HMAC-SHA256）实现 `EncryptedTextField`，数据库仅保存带版本前缀 `fernet:v1:` 的密文，支持逗号分隔多密钥以实现无停机密钥轮换。
   - API 响应始终隐藏明文密码（`password` 为 `write_only`，仅返回 `has_password` 与 `password_rotated_at`），Django Admin 同样屏蔽明文展示。
3. **可扩展、故障隔离的 12 小时密码轮换**
   - 使用密码学安全随机数 `secrets` 生成 24 位强随机密码（兼顾大小写、数字及 DSN 友好特殊字符）。
   - 抽象 `CredentialApplier` 接口（默认内置本地模拟记录实现，生产环境可按引擎扩展对接 MySQL/PostgreSQL 执行 `ALTER USER`）。
   - 单实例更新与 `PasswordRotationLog` 加密归档包裹在 `transaction.atomic()` 中，批量执行时单实例失败不会中断其他实例。
4. **严格幂等的每日 00:00 统计入库**
   - 统一使用 `Asia/Shanghai` 时区；数据库层直接通过 `values("department_id", "cluster_id").annotate(...)` 聚合实例总数与 `active` 运行中数量。
   - 统计表对 `(stat_date, department, cluster)` 建立联合唯一约束，写入采用 `update_or_create` 并清理同日已归零的过期维度，多次重跑严格幂等。
5. **SQLite 多容器并发安全**
   - 在数据库连接建立时通过 Django 信号自动启用 `PRAGMA journal_mode=WAL`、`PRAGMA synchronous=NORMAL`、`PRAGMA busy_timeout=5000` 和 `PRAGMA foreign_keys=ON`，保障 Docker Compose 中 `web`、`celery_worker`、`celery_beat` 共享 SQLite 数据卷时的并发可靠性。

---

## 快速启动

### 方式一：Docker Compose 一键启动（推荐）

可选先生成加密密钥并写入 `.env`（若不配置，开发模式会自动基于 `SECRET_KEY` 派生开发密钥以便开箱即用）：

```bash
cp .env.example .env
# 可选：生成正式 Fernet 密钥并填入 .env 的 FIELD_ENCRYPTION_KEYS
python3 -c "from cryptography.fernet import Fernet; print(Fernet.generate_key().decode())"
```

启动全部服务（Django Web + Redis + Celery Worker + Celery Beat）：

```bash
docker compose up --build
```

启动后访问：
- **可视化管理控制台**：`http://localhost:8000/`
- Swagger 接口文档：`http://localhost:8000/api/docs/`
- 健康检查：`http://localhost:8000/health/`

如需一键灌入演示数据（部门、集群、实例、轮换记录与统计快照，支持幂等重跑）：

```bash
docker compose exec web python manage.py seed_demo_data --local-port=8000
```

### 方式二：本地 Python 虚拟环境运行

```bash
python3 -m venv .venv
source .venv/bin/activate
pip install -r requirements.txt

# 仅验证 Web API（无 Redis 时可开启 eager 模式同步执行 Celery 任务）
export CELERY_TASK_ALWAYS_EAGER=true
python manage.py migrate
python manage.py seed_demo_data --local-port=8000   # 可选：写入演示数据
python manage.py runserver 0.0.0.0:8000
```

如本机已启动 Redis，可另开终端分别启动 Worker 与 Beat：

```bash
celery -A config worker -l info
celery -A config beat -l info
```

---

## API 概览与调用示例

| 功能 | 方法与路径 |
| --- | --- |
| 部门 CRUD | `GET/POST /api/v1/departments/`，`GET/PUT/PATCH/DELETE /api/v1/departments/{id}/` |
| 集群 CRUD | `GET/POST /api/v1/clusters/`，`GET/PUT/PATCH/DELETE /api/v1/clusters/{id}/` |
| 数据库实例 CRUD | `GET/POST /api/v1/instances/`，`GET/PUT/PATCH/DELETE /api/v1/instances/{id}/` |
| 主动 TCP 端口探测 | `POST /api/v1/instances/{id}/probe/` |
| 手动密码轮换 / 查看轮换日志 | `POST /api/v1/instances/{id}/rotate-password/`，`GET /api/v1/instances/{id}/rotation-logs/` |
| 查询每日统计 / 手动补跑统计 | `GET /api/v1/stats/daily/`，`POST /api/v1/stats/daily/collect/` |
| OpenAPI 文档与健康检查 | `GET /api/docs/`，`GET /api/schema/`，`GET /health/` |

### `curl` 快速验证

```bash
# 1. 创建部门与集群
curl -s -X POST http://127.0.0.1:8000/api/v1/departments/ \
  -H "Content-Type: application/json" \
  -d '{"name": "基础架构部", "code": "infra", "owner": "张三"}'

curl -s -X POST http://127.0.0.1:8000/api/v1/clusters/ \
  -H "Content-Type: application/json" \
  -d '{"name": "华东生产集群", "code": "mysql-prod-hz-01", "environment": "prod", "region": "cn-hangzhou"}'

# 2. 创建数据库实例（密码仅写入、加密入库、响应不回显）
curl -s -X POST http://127.0.0.1:8000/api/v1/instances/ \
  -H "Content-Type: application/json" \
  -d '{
    "name": "order-mysql-primary",
    "engine": "mysql",
    "host": "127.0.0.1",
    "port": 8000,
    "role": "primary",
    "status": "active",
    "department": 1,
    "cluster": 1,
    "username": "db_admin",
    "password": "Initial#SecretPassword123"
  }'

# 3. 探测实例 TCP 端口是否可达（注意响应头中的 X-Request-Duration-Ms）
curl -i -X POST http://127.0.0.1:8000/api/v1/instances/1/probe/ \
  -H "Content-Type: application/json" \
  -d '{"timeout": 2.0}'

# 4. 手动触发单实例密码轮换并查看审计记录
curl -s -X POST http://127.0.0.1:8000/api/v1/instances/1/rotate-password/
curl -s http://127.0.0.1:8000/api/v1/instances/1/rotation-logs/

# 5. 手动触发每日统计入库并查询报表
curl -s -X POST http://127.0.0.1:8000/api/v1/stats/daily/collect/ \
  -H "Content-Type: application/json" -d '{}'
curl -s http://127.0.0.1:8000/api/v1/stats/daily/
```

---

## 自动化测试

```bash
pytest
```

测试套件共 27 项用例，覆盖：
- `tests/test_models_and_encryption.py`：原生 SQL 密文落库校验、`QuerySet.update` 加密、`MultiFernet` 密钥轮换、联合唯一约束与外键 `PROTECT`
- `tests/test_crud_api.py`：部门/集群/实例 CRUD、删除受保护资源返回 `409 Conflict`、密码脱敏与局部更新保留原密码、零 N+1 查询断言、Swagger/健康检查接口
- `tests/test_dashboard.py`：可视化控制台页面渲染与 `X-Request-Duration-Ms` 响应头校验、`seed_demo_data` 幂等性校验
- `tests/test_tcp_probe.py`：真实本地 TCP Socket 监听可达探测、连接被拒、超时控制与非法参数校验
- `tests/test_password_rotation.py`：密码复杂度与随机性、12h Celery Beat 调度校验、批量定时轮换加密入库与审计日志、单实例故障隔离、手动轮换 API
- `tests/test_daily_stats.py`：每日 00:00 Celery Beat 调度与时区校验、多维聚合准确性、重复执行与实例变更后的严格幂等性、统计报表查询 API
- `tests/test_timing_middleware.py`：`X-Request-Duration-Ms` 响应头注入、正常日志记录、慢请求 `WARNING` 告警、视图抛异常时的 `finally` 耗时兜底记录
