# 数据库实例管理系统（DB Instance Manager）

基于 **Python 3.12 + Django 5.2 + Django REST Framework + Celery + Redis + SQLite** 构建的企业内部数据库实例管理系统，提供资产建模与 CRUD 接口、TCP 端口可达性主动探测、凭据字段级加密与每 12 小时自动密码轮换、每日 00:00 按部门和集群维度统计入库、全链路请求耗时中间件以及内置的可视化管理控制台。

详细架构与实现方案请参阅开发设计文档：[docs/design.md](docs/design.md)。

---

## 核心功能

1. **多维度资产管理**
   - 维护部门（`Department`）、集群（`Cluster`）与数据库实例（`DatabaseInstance`）三类核心实体，以及密码轮换审计日志（`PasswordRotationLog`）和每日统计快照（`DailyInstanceStat`）。
   - `DatabaseInstance` 同时外键关联 `Department` 与 `Cluster`（`on_delete=PROTECT`），删除仍有关联实例的部门或集群时统一返回 `409 Conflict`。
   - 对 `(host, port)` 建立联合唯一约束，对 `(department, cluster)` 与 `status` 建立数据库索引。
2. **RESTful CRUD 与主动 TCP 探测**
   - 提供完整的部门、集群、数据库实例增删改查接口，支持分页、多条件过滤、关键字搜索与字段排序。
   - 提供 `POST /api/v1/instances/{id}/probe/` 接口，通过 `socket.create_connection` 在受控超时时间（默认 3s，上限 10s）内探测实例 TCP 端口可达性，记录连通结果、延迟（ms）、错误原因与探测时间并回写实例快照。
   - 自动生成 OpenAPI 3 Schema（`/api/schema/`）与 Swagger UI（`/api/docs/`）。
3. **敏感凭据加密与每 12 小时密码轮换**
   - 自定义 `EncryptedTextField`，基于 `cryptography.fernet.MultiFernet` 对数据库密码和历史轮换记录进行透明对称认证加密（带 `fernet:v1:` 版本前缀），支持多密钥配置实现无停机密钥轮换。
   - API 响应和 Django Admin 均屏蔽明文密码；编辑实例时未传 `password` 自动保留原有加密密码。
   - Celery Beat 每隔 12 小时触发 `instances.tasks.rotate_all_instance_passwords`，使用 `secrets` 生成 24 位强随机密码，单实例事务更新并写入加密审计日志，批量任务具备单实例故障隔离。
4. **每日 00:00 多维度统计入库**
   - 统一使用 `Asia/Shanghai` 时区，Celery Beat 每天 `00:00` 触发 `instances.tasks.collect_daily_instance_stats`。
   - 在数据库层按 `(department, cluster)` 聚合实例总数与运行中（`active`）数量，基于 `(stat_date, department, cluster)` 联合唯一约束幂等写入，并清理同日期已归零的过期维度。
   - 提供只读报表查询接口 `GET /api/v1/stats/daily/` 与手动补跑接口 `POST /api/v1/stats/daily/collect/`。
5. **请求耗时统计中间件**
   - `RequestTimingMiddleware` 注册在 `MIDDLEWARE` 首位，使用单调时钟 `time.perf_counter()` 测量每个请求的端到端耗时（ms）。
   - 自动注入响应头 `X-Request-Duration-Ms`，在 `try ... finally` 中确保异常请求也能输出结构化日志，超过慢请求阈值（默认 `500ms`）自动输出 `WARNING` 告警。
6. **内置可视化管理控制台**
   - 访问 `/` 即可使用零外部 CDN 依赖的 Web 控制台，包含：总览 KPI 与部门×集群 SVG 水平堆叠图、数据库引擎环形图与状态占比条、实例筛选/CRUD/一键 TCP 探测/密码轮换与加密审计抽屉、部门与集群双栏管理、浅/深色主题切换，以及实时采集 `X-Request-Duration-Ms` 响应头的请求耗时监控抽屉。

---

## 技术栈

| 分类 | 组件 / 选型 |
| --- | --- |
| 运行时与框架 | Python 3.12、Django 5.2、Django REST Framework 3.18 |
| 过滤与接口文档 | `django-filter`、`drf-spectacular`（Swagger UI / OpenAPI 3） |
| 异步与定时调度 | Celery 5、Celery Beat、Redis 7 |
| 数据加密 | `cryptography`（`Fernet` / `MultiFernet`） |
| 数据库 | SQLite（自动启用 `WAL` 模式、`busy_timeout=5000`、`foreign_keys=ON`） |
| WSGI 与容器化 | Gunicorn、Docker、Docker Compose |
| 自动化测试 | `pytest`、`pytest-django` |

---

## 项目目录结构

```text
.
├── config/
│   ├── __init__.py
│   ├── asgi.py
│   ├── celery.py
│   ├── settings.py
│   ├── urls.py
│   └── wsgi.py
├── core/
│   ├── apps.py
│   ├── exceptions.py
│   ├── fields.py
│   ├── middleware.py
│   ├── models.py
│   └── signals.py
├── docs/
│   └── design.md
├── instances/
│   ├── admin.py
│   ├── apps.py
│   ├── filters.py
│   ├── management/
│   │   └── commands/
│   │       └── seed_demo_data.py
│   ├── migrations/
│   │   └── 0001_initial.py
│   ├── models.py
│   ├── serializers.py
│   ├── services/
│   │   ├── probe.py
│   │   ├── rotation.py
│   │   └── statistics.py
│   ├── tasks.py
│   ├── templates/
│   │   └── instances/
│   │       ├── dashboard.html
│   │       └── partials/
│   │           ├── _scripts.html
│   │           └── _styles.html
│   ├── urls.py
│   └── views.py
├── tests/
│   ├── conftest.py
│   ├── test_crud_api.py
│   ├── test_daily_stats.py
│   ├── test_dashboard.py
│   ├── test_models_and_encryption.py
│   ├── test_password_rotation.py
│   ├── test_tcp_probe.py
│   └── test_timing_middleware.py
├── Dockerfile
├── docker-compose.yml
├── manage.py
├── pytest.ini
├── requirements.txt
├── .env.example
└── README.md
```

---

## 快速启动

### 方式一：Docker Compose 启动

1. 按需创建 `.env` 并生成正式加密密钥（开发模式下未设置 `FIELD_ENCRYPTION_KEYS` 时会自动基于 `SECRET_KEY` 派生开发密钥）：

```bash
cp .env.example .env
python3 -c "from cryptography.fernet import Fernet; print(Fernet.generate_key().decode())"
```

2. 一键构建并启动 `redis`、`web`、`celery_worker`、`celery_beat` 四个容器：

```bash
docker compose up --build
```

3. 可选写入演示数据（幂等命令，可重复执行）：

```bash
docker compose exec web python manage.py seed_demo_data --local-port=8000
```

### 方式二：本地 Python 虚拟环境启动

```bash
python3 -m venv .venv
source .venv/bin/activate
pip install -r requirements.txt

export CELERY_TASK_ALWAYS_EAGER=true
python manage.py migrate
python manage.py seed_demo_data --local-port=8000
python manage.py runserver 0.0.0.0:8000
```

若本机运行有 Redis，可取消 `CELERY_TASK_ALWAYS_EAGER` 并另开终端启动 Worker 与 Beat：

```bash
celery -A config worker -l info
celery -A config beat -l info
```

### 服务访问入口

| 入口 | 路径 | 说明 |
| --- | --- | --- |
| 可视化控制台 | `http://localhost:8000/` | 资产总览图表、CRUD、TCP 探测、密码轮换审计、耗时监控 |
| Swagger UI | `http://localhost:8000/api/docs/` | 交互式 OpenAPI 调试界面 |
| OpenAPI Schema | `http://localhost:8000/api/schema/` | OpenAPI 3 JSON/YAML 规范 |
| API 根目录 | `http://localhost:8000/api/v1/` | DRF 可浏览接口入口 |
| Django Admin | `http://localhost:8000/admin/` | 后台管理（隐藏明文密码字段） |
| 健康检查 | `http://localhost:8000/health/` | 数据库连通性探活 |

---

## 环境变量说明

| 变量名 | 默认值 | 说明 |
| --- | --- | --- |
| `DJANGO_SECRET_KEY` | 开发占位值 | Django 签名密钥，生产环境必须替换 |
| `DJANGO_DEBUG` | `true` | 是否开启调试模式；设为 `false` 时强制要求配置 `FIELD_ENCRYPTION_KEYS` |
| `DJANGO_ALLOWED_HOSTS` | `localhost,127.0.0.1,0.0.0.0,testserver` | 允许访问的主机名列表（逗号分隔） |
| `SQLITE_DB_PATH` | `data/db.sqlite3` | SQLite 文件路径（Docker 中为 `/app/data/db.sqlite3`） |
| `FIELD_ENCRYPTION_KEYS` | 空（开发自动派生） | 逗号分隔的 Fernet 密钥列表，首个用于加密新值，全部可用于解密 |
| `CELERY_BROKER_URL` | `redis://localhost:6379/0` | Celery 消息队列地址 |
| `CELERY_RESULT_BACKEND` | `redis://localhost:6379/1` | Celery 结果存储地址 |
| `CELERY_TASK_ALWAYS_EAGER` | `false` | 设为 `true` 时同步执行 Celery 任务（适用于无 Redis 本地调试） |
| `TCP_PROBE_DEFAULT_TIMEOUT` | `3.0` | TCP 探测默认超时时间（秒） |
| `TCP_PROBE_MAX_TIMEOUT` | `10.0` | TCP 探测允许设置的最大超时时间（秒） |
| `PASSWORD_ROTATION_LENGTH` | `24` | 自动轮换生成的随机密码长度（最小 12） |
| `SLOW_REQUEST_THRESHOLD_MS` | `500.0` | 慢请求告警日志阈值（毫秒） |

---

## API 接口清单

| 模块 | 方法与路径 | 支持的查询参数 |
| --- | --- | --- |
| 部门 CRUD | `GET/POST /api/v1/departments/`<br>`GET/PUT/PATCH/DELETE /api/v1/departments/{id}/` | `search`、`ordering`、`page` |
| 集群 CRUD | `GET/POST /api/v1/clusters/`<br>`GET/PUT/PATCH/DELETE /api/v1/clusters/{id}/` | `environment`、`region`、`search`、`ordering`、`page` |
| 实例 CRUD | `GET/POST /api/v1/instances/`<br>`GET/PUT/PATCH/DELETE /api/v1/instances/{id}/` | `department`、`cluster`、`engine`、`role`、`status`、`last_probe_reachable`、`search`、`ordering`、`page` |
| TCP 端口探测 | `POST /api/v1/instances/{id}/probe/` | Body 可选 `{"timeout": 2.0}` |
| 手动密码轮换 | `POST /api/v1/instances/{id}/rotate-password/` | 无 |
| 密码轮换日志 | `GET /api/v1/instances/{id}/rotation-logs/` | `page` |
| 每日统计查询 | `GET /api/v1/stats/daily/` | `stat_date`、`stat_date_after`、`stat_date_before`、`department`、`cluster`、`ordering`、`page` |
| 手动触发统计 | `POST /api/v1/stats/daily/collect/` | Body 可选 `{"stat_date": "2026-12-08"}` |

### `curl` 调用示例

```bash
curl -s -X POST http://127.0.0.1:8000/api/v1/departments/ \
  -H "Content-Type: application/json" \
  -d '{"name": "基础架构部", "code": "infra", "owner": "张明"}'

curl -s -X POST http://127.0.0.1:8000/api/v1/clusters/ \
  -H "Content-Type: application/json" \
  -d '{"name": "华东生产主集群", "code": "hz-prod-01", "environment": "prod", "region": "cn-hangzhou"}'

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

curl -i -X POST http://127.0.0.1:8000/api/v1/instances/1/probe/ \
  -H "Content-Type: application/json" \
  -d '{"timeout": 2.0}'

curl -s -X POST http://127.0.0.1:8000/api/v1/instances/1/rotate-password/
curl -s http://127.0.0.1:8000/api/v1/instances/1/rotation-logs/

curl -s -X POST http://127.0.0.1:8000/api/v1/stats/daily/collect/ \
  -H "Content-Type: application/json" -d '{}'
curl -s http://127.0.0.1:8000/api/v1/stats/daily/
```

---

## Celery 定时任务

| 调度名称 | 任务路径 | 调度周期（时区 `Asia/Shanghai`） | 说明 |
| --- | --- | --- | --- |
| `rotate-instance-passwords-every-12h` | `instances.tasks.rotate_all_instance_passwords` | `timedelta(hours=12)` | 随机轮换全部实例密码并加密写入实例表与审计日志表 |
| `collect-daily-instance-stats-midnight` | `instances.tasks.collect_daily_instance_stats` | `crontab(hour=0, minute=0)` | 按部门和集群维度统计实例数与运行中数量并幂等入库 |

---

## 自动化测试

```bash
pytest
```

共 7 个测试文件、27 项测试用例：

- `tests/test_models_and_encryption.py`：原生 SQL 校验密文落库、`QuerySet.update` 加密、`MultiFernet` 密钥轮换、`(host, port)` 唯一约束、外键 `PROTECT`
- `tests/test_crud_api.py`：部门/集群/实例 CRUD、受保护资源删除返回 `409 Conflict`、密码脱敏与编辑保留原密码、`django_assert_num_queries` 防 N+1 查询断言、探活与 OpenAPI 接口
- `tests/test_tcp_probe.py`：真实本地监听 Socket 可达探测、连接被拒、连接超时及非法 `timeout` 参数校验
- `tests/test_password_rotation.py`：强随机密码复杂度、12h Celery Beat 调度校验、批量定时轮换密文落库与审计记录、单实例故障隔离、手动轮换与日志接口
- `tests/test_daily_stats.py`：每日 00:00 Beat 调度与时区校验、多维聚合统计准确性、同日重跑与删除后过期组合清理的严格幂等性、统计查询与手动收集接口
- `tests/test_timing_middleware.py`：`X-Request-Duration-Ms` 响应头注入、正常日志记录、慢请求 `WARNING` 告警、视图抛异常时 `finally` 兜底记录
- `tests/test_dashboard.py`：可视化控制台页面渲染与耗时响应头、`seed_demo_data` 管理命令幂等性
