import core.fields
import django.core.validators
import django.db.models.deletion
from django.db import migrations, models


class Migration(migrations.Migration):
    initial = True

    dependencies = [
    ]

    operations = [
        migrations.CreateModel(
            name='Cluster',
            fields=[
                ('id', models.BigAutoField(auto_created=True, primary_key=True, serialize=False, verbose_name='ID')),
                ('created_at', models.DateTimeField(auto_now_add=True, verbose_name='创建时间')),
                ('updated_at', models.DateTimeField(auto_now=True, verbose_name='更新时间')),
                ('name', models.CharField(max_length=100, unique=True, verbose_name='集群名称')),
                ('code', models.CharField(max_length=50, unique=True, verbose_name='集群编码')),
                ('environment', models.CharField(choices=[('dev', '开发环境'), ('staging', '预发环境'), ('prod', '生产环境')], default='prod', max_length=20, verbose_name='环境')),
                ('region', models.CharField(blank=True, default='', max_length=64, verbose_name='地域/机房')),
                ('description', models.TextField(blank=True, default='', verbose_name='描述')),
            ],
            options={
                'verbose_name': '集群',
                'verbose_name_plural': '集群',
                'ordering': ['id'],
            },
        ),
        migrations.CreateModel(
            name='Department',
            fields=[
                ('id', models.BigAutoField(auto_created=True, primary_key=True, serialize=False, verbose_name='ID')),
                ('created_at', models.DateTimeField(auto_now_add=True, verbose_name='创建时间')),
                ('updated_at', models.DateTimeField(auto_now=True, verbose_name='更新时间')),
                ('name', models.CharField(max_length=100, unique=True, verbose_name='部门名称')),
                ('code', models.CharField(max_length=50, unique=True, verbose_name='部门编码')),
                ('owner', models.CharField(blank=True, default='', max_length=100, verbose_name='负责人')),
                ('description', models.TextField(blank=True, default='', verbose_name='描述')),
            ],
            options={
                'verbose_name': '部门',
                'verbose_name_plural': '部门',
                'ordering': ['id'],
            },
        ),
        migrations.CreateModel(
            name='DatabaseInstance',
            fields=[
                ('id', models.BigAutoField(auto_created=True, primary_key=True, serialize=False, verbose_name='ID')),
                ('created_at', models.DateTimeField(auto_now_add=True, verbose_name='创建时间')),
                ('updated_at', models.DateTimeField(auto_now=True, verbose_name='更新时间')),
                ('name', models.CharField(max_length=128, unique=True, verbose_name='实例名称')),
                ('engine', models.CharField(choices=[('mysql', 'MySQL'), ('postgresql', 'PostgreSQL'), ('redis', 'Redis'), ('mongodb', 'MongoDB'), ('oracle', 'Oracle'), ('other', 'Other')], default='mysql', max_length=32, verbose_name='数据库引擎')),
                ('host', models.CharField(max_length=255, verbose_name='主机地址')),
                ('port', models.PositiveIntegerField(validators=[django.core.validators.MinValueValidator(1), django.core.validators.MaxValueValidator(65535)], verbose_name='端口')),
                ('role', models.CharField(choices=[('primary', '主库'), ('replica', '从库'), ('standalone', '单节点')], default='standalone', max_length=20, verbose_name='节点角色')),
                ('status', models.CharField(choices=[('active', '运行中'), ('maintenance', '维护中'), ('offline', '已下线')], default='active', max_length=20, verbose_name='运行状态')),
                ('username', models.CharField(max_length=128, verbose_name='账号')),
                ('password', core.fields.EncryptedTextField(verbose_name='密码(加密存储)')),
                ('password_rotated_at', models.DateTimeField(blank=True, null=True, verbose_name='最近密码轮换时间')),
                ('last_probe_reachable', models.BooleanField(blank=True, null=True, verbose_name='最近探测是否可达')),
                ('last_probe_latency_ms', models.FloatField(blank=True, null=True, verbose_name='最近探测耗时(ms)')),
                ('last_probed_at', models.DateTimeField(blank=True, null=True, verbose_name='最近探测时间')),
                ('description', models.TextField(blank=True, default='', verbose_name='备注')),
                ('cluster', models.ForeignKey(on_delete=django.db.models.deletion.PROTECT, related_name='instances', to='instances.cluster', verbose_name='所属集群')),
                ('department', models.ForeignKey(on_delete=django.db.models.deletion.PROTECT, related_name='instances', to='instances.department', verbose_name='所属部门')),
            ],
            options={
                'verbose_name': '数据库实例',
                'verbose_name_plural': '数据库实例',
                'ordering': ['id'],
            },
        ),
        migrations.CreateModel(
            name='DailyInstanceStat',
            fields=[
                ('id', models.BigAutoField(auto_created=True, primary_key=True, serialize=False, verbose_name='ID')),
                ('created_at', models.DateTimeField(auto_now_add=True, verbose_name='创建时间')),
                ('updated_at', models.DateTimeField(auto_now=True, verbose_name='更新时间')),
                ('stat_date', models.DateField(db_index=True, verbose_name='统计日期')),
                ('instance_count', models.PositiveIntegerField(verbose_name='实例总数')),
                ('active_count', models.PositiveIntegerField(default=0, verbose_name='运行中实例数')),
                ('cluster', models.ForeignKey(on_delete=django.db.models.deletion.CASCADE, related_name='daily_stats', to='instances.cluster', verbose_name='集群')),
                ('department', models.ForeignKey(on_delete=django.db.models.deletion.CASCADE, related_name='daily_stats', to='instances.department', verbose_name='部门')),
            ],
            options={
                'verbose_name': '每日实例统计',
                'verbose_name_plural': '每日实例统计',
                'ordering': ['-stat_date', 'department_id', 'cluster_id'],
            },
        ),
        migrations.CreateModel(
            name='PasswordRotationLog',
            fields=[
                ('id', models.BigAutoField(auto_created=True, primary_key=True, serialize=False, verbose_name='ID')),
                ('username', models.CharField(max_length=128, verbose_name='轮换账号')),
                ('encrypted_password', core.fields.EncryptedTextField(blank=True, default='', verbose_name='加密密码快照')),
                ('trigger_source', models.CharField(choices=[('scheduled', '定时轮换'), ('manual', '手动轮换')], default='scheduled', max_length=20, verbose_name='触发方式')),
                ('status', models.CharField(choices=[('success', '成功'), ('failed', '失败')], default='success', max_length=20, verbose_name='状态')),
                ('error_message', models.TextField(blank=True, default='', verbose_name='错误信息')),
                ('rotated_at', models.DateTimeField(auto_now_add=True, db_index=True, verbose_name='轮换时间')),
                ('instance', models.ForeignKey(on_delete=django.db.models.deletion.CASCADE, related_name='rotation_logs', to='instances.databaseinstance', verbose_name='数据库实例')),
            ],
            options={
                'verbose_name': '密码轮换记录',
                'verbose_name_plural': '密码轮换记录',
                'ordering': ['-rotated_at', '-id'],
            },
        ),
        migrations.AddIndex(
            model_name='databaseinstance',
            index=models.Index(fields=['department', 'cluster'], name='idx_instance_dept_cluster'),
        ),
        migrations.AddIndex(
            model_name='databaseinstance',
            index=models.Index(fields=['status'], name='idx_instance_status'),
        ),
        migrations.AddConstraint(
            model_name='databaseinstance',
            constraint=models.UniqueConstraint(fields=('host', 'port'), name='uniq_instance_host_port'),
        ),
        migrations.AddConstraint(
            model_name='dailyinstancestat',
            constraint=models.UniqueConstraint(fields=('stat_date', 'department', 'cluster'), name='uniq_daily_stat_date_dept_cluster'),
        ),
    ]
