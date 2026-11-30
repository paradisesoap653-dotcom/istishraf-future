"""
MiroFish Backend - Flask应用工厂
"""

import os
import warnings

# 抑制 multiprocessing resource_tracker 的警告（来自第三方库如 transformers）
# 需要在所有其他导入之前设置
warnings.filterwarnings("ignore", message=".*resource_tracker.*")

from flask import Flask, request, send_from_directory, abort
from flask_cors import CORS

from .config import Config
from .utils.logger import setup_logger, get_logger


def _merge_env_file(env_path: str, updates: dict) -> None:
    """حدّث مفاتيح محدّدة في ملف .env مع الحفاظ على بقيّة المفاتيح.

    يحافظ على: التعليقات، ترتيب السطور، والمفاتيح غير المذكورة
    (مثل DATABASE_URL وSECRET_KEY ورمز العامل). الكتابة فوق الملف كانت
    تحذفها كلها.
    """
    lines: list[str] = []
    if os.path.exists(env_path):
        try:
            with open(env_path, 'r', encoding='utf-8') as env_file:
                lines = env_file.read().splitlines()
        except OSError:
            lines = []

    remaining = dict(updates)
    merged: list[str] = []
    for line in lines:
        stripped = line.strip()
        if not stripped or stripped.startswith('#') or '=' not in stripped:
            merged.append(line)
            continue
        key = stripped.split('=', 1)[0].strip()
        if key in remaining:
            merged.append(f"{key}={remaining.pop(key)}")
        else:
            merged.append(line)

    # المفاتيح الجديدة تُضاف في النهاية
    for key, value in remaining.items():
        merged.append(f"{key}={value}")

    with open(env_path, 'w', encoding='utf-8') as env_file:
        env_file.write('\n'.join(merged).rstrip('\n') + '\n')


def create_app(config_class=Config):
    """Flask应用工厂函数"""
    app = Flask(__name__)
    app.config.from_object(config_class)
    
    # 设置JSON编码：确保中文直接显示（而不是 \uXXXX 格式）
    # Flask >= 2.3 使用 app.json.ensure_ascii，旧版本使用 JSON_AS_ASCII 配置
    if hasattr(app, 'json') and hasattr(app.json, 'ensure_ascii'):
        app.json.ensure_ascii = False
    
    # 设置日志
    logger = setup_logger('mirofish')
    
    # 只在 reloader 子进程中打印启动信息（避免 debug 模式下打印两次）
    is_reloader_process = os.environ.get('WERKZEUG_RUN_MAIN') == 'true'
    debug_mode = app.config.get('DEBUG', False)
    should_log_startup = not debug_mode or is_reloader_process
    
    if should_log_startup:
        logger.info("=" * 50)
        logger.info("MiroFish Backend 启动中...")
        logger.info("=" * 50)
    
    # 启用CORS（支持Web与Capacitor Android跨域请求及Bearer令牌）
    CORS(
        app,
        resources={
            r"/api/*": {
                "origins": "*",
                "allow_headers": ["Content-Type", "Authorization"],
                "methods": ["GET", "POST", "PUT", "DELETE", "OPTIONS"],
            }
        },
    )
    
    # 注册模拟进程清理函数（确保服务器关闭时终止所有模拟进程）
    from .services.simulation_runner import SimulationRunner
    SimulationRunner.register_cleanup()
    if should_log_startup:
        logger.info("已注册模拟进程清理函数")
    
    # 请求日志中间件（لا تُسجّل الأسرار أبدًا)
    _REDACTED_KEYS = ('key', 'password', 'token', 'secret', 'authorization')

    def _redact(payload):
        if not isinstance(payload, dict):
            return payload
        return {
            k: ('***' if any(marker in k.lower() for marker in _REDACTED_KEYS) else v)
            for k, v in payload.items()
        }

    @app.before_request
    def log_request():
        logger = get_logger('mirofish.request')
        logger.debug(f"请求: {request.method} {request.path}")
        if request.content_type and 'json' in request.content_type:
            logger.debug(f"请求体: {_redact(request.get_json(silent=True))}")
    
    @app.after_request
    def log_response(response):
        logger = get_logger('mirofish.request')
        logger.debug(f"响应: {response.status_code}")
        return response
    
    # 注册蓝图
    from .api import graph_bp, simulation_bp, report_bp, worker_bp
    from .api.auth import auth_bp
    from .models.user import UserStore, get_current_user
    from .utils.demo_seed import seed_arabic_demo_if_missing
    boot_errors = []
    try:
        UserStore.init_db()
    except Exception as db_boot_err:  # noqa: BLE001
        # لا نُسقط التطبيق كله: بدونه لا يعمل /health ولا تظهر أي رسالة،
        # بل يرى المستخدم «FUNCTION_INVOCATION_FAILED» فقط.
        boot_errors.append({'step': 'init_db', 'error': str(db_boot_err)[:300]})
        logger.error(f"UserStore.init_db فشل: {db_boot_err}")
    try:
        seed_arabic_demo_if_missing()
    except Exception as seed_err:
        boot_errors.append({'step': 'demo_seed', 'error': str(seed_err)[:300]})
        logger.warning(f"Demo seed skipped: {seed_err}")

    from .models import storage
    if Config.IS_SERVERLESS and not storage.is_durable():
        logger.error(
            "DATABASE_URL غير مضبوط على serverless: كل بيانات المستخدمين "
            "(الحسابات، المشاريع، الملفات، المحاكاة، التقارير) ستُفقد عند "
            "إعادة التشغيل. اضبط DATABASE_URL على Neon."
        )
    else:
        logger.info(f"التخزين الدائم: {'Postgres/Neon' if storage.is_durable() else 'محلي'}")

    app.register_blueprint(auth_bp, url_prefix='/api/auth')
    app.register_blueprint(graph_bp, url_prefix='/api/graph')
    app.register_blueprint(simulation_bp, url_prefix='/api/simulation')
    app.register_blueprint(report_bp, url_prefix='/api/report')
    app.register_blueprint(worker_bp, url_prefix='/api')
    
    # 健康检查
    @app.route('/health')
    def health():
        from .models import storage

        durable = storage.is_durable()
        payload = {
            'status': 'ok',
            'service': 'Istishraf Backend',
            'storage': 'postgres' if durable else ('ephemeral' if Config.IS_SERVERLESS else 'local-disk'),
            'durable': durable,
            'auth_enforced': True,
        }
        # عدّاد التقارير المحفوظة (أرقام فقط، بلا محتوى): يكشف فورًا هل الحفظ يعمل
        try:
            from .models import storage as _st

            reports_dir = os.path.join(Config.UPLOAD_FOLDER, 'reports')
            folders = [name for name in _st.listdir(reports_dir) if not name.endswith('.json')]
            index_exists = _st.exists(os.path.join(reports_dir, '_index.json'))
            payload['reports'] = {
                'folders': len(folders),
                'index': index_exists,
                'backend': 'postgres' if durable else 'local',
            }
            # نفس المسار الذي تقرأه قائمة الواجهة: يكشف هل العيب في القراءة أم في الحفظ
            try:
                from .services.report_agent import ReportManager as _RM

                listed = _RM.list_reports(limit=200)
                payload['reports']['readable'] = len(listed)
                payload['reports']['latest'] = [
                    {
                        'id': r.report_id,
                        'at': (r.created_at or '')[:19],
                        'status': str(getattr(r.status, 'value', r.status) or ''),
                        'sim': (r.simulation_id or '')[-6:],
                    }
                    for r in listed[:3]
                ]
                # عناوين آخر التقارير: للتشخيص من الهاتف بلا تسجيل دخول
                payload['reports']['titles'] = [
                    {
                        'id': r.report_id,
                        'sim': (r.simulation_id or '')[-6:],
                        'status': str(getattr(r.status, 'value', r.status) or ''),
                        # Report لا يحمل حقل title؛ الوصف المقروء هو نص الطلب
                        'title': (getattr(r, 'simulation_requirement', '') or '')[:60],
                    }
                    for r in listed[:12]
                ]
            except Exception as read_exc:  # pragma: no cover
                payload['reports']['readable'] = None
                payload['reports']['read_error'] = str(read_exc)[:120]
        except Exception:  # pragma: no cover
            payload['reports'] = {'folders': None}

        # أخطاء الإقلاع: أوضح من «func invocation failed»
        prev = globals().get('_BOOT_ERRORS')
        if boot_errors or prev:
            merged = list(prev or [])
            for item in boot_errors or []:
                if item not in merged:
                    merged.append(item)
            try:
                globals()['_BOOT_ERRORS'] = merged
            except Exception:  # pragma: no cover
                pass
            payload['boot_errors'] = merged[-5:]

        # حالة الطابور (بلا أسرار): عدد المهام وحالة العامل المستقل
        try:
            from .models import job_queue

            payload['queue'] = job_queue.stats()
        except Exception:  # pragma: no cover - لا يجب أن يُسقط /health
            payload['queue'] = {'enabled': False}
        # حالة سلسلة نماذج الذكاء الاصطناعي (بلا مفاتيح): أي مزوّد بديل جاهز؟
        try:
            from .utils.llm_client import describe_fallback_providers

            chain = [{'provider': 'الأساسي', 'model': Config.LLM_MODEL_NAME, 'key_present': True}]
            for name in (Config.LLM_FALLBACK_MODELS or '').split(','):
                if name.strip():
                    chain.append({'provider': 'نموذج بديل (نفس المزوّد)', 'model': name.strip(), 'key_present': True})
            chain.extend(describe_fallback_providers())
            payload['llm'] = chain
        except Exception:  # pragma: no cover
            pass
        # فحص اختياري للمزوّدين: /health?llm=1 يرسل طلبًا صغيرًا لكل مزوّد له مفتاح
        if request.args.get('llm') in ('1', 'true', 'yes'):
            try:
                from .utils.llm_client import probe_providers

                payload['llm_probe'] = probe_providers()
            except Exception as exc:  # pragma: no cover
                payload['llm_probe'] = [{'ok': False, 'error': str(exc)[:150]}]
        # فحص عميق اختياري: /health?deep=1 يحاول اتصالًا حقيقيًا بقاعدة البيانات
        if request.args.get('deep') in ('1', 'true', 'yes'):
            payload['database'] = 'ok' if storage.check_connection() else 'unavailable'
            if payload['database'] != 'ok':
                payload['status'] = 'degraded'
            queue = payload.get('queue') or {}
            if queue.get('enabled') and queue.get('worker_healthy') is False:
                payload['status'] = 'degraded'
        return payload

    @app.route('/api/config/status', methods=['GET'])
    def get_config_status():
        user = get_current_user()
        # لا يُمنح حق الإدارة لغياب المستخدمين: قاعدة البيانات المؤقتة على
        # serverless تبدأ فارغة دائمًا، وكان ذلك يفتح الإدارة للزوار.
        can_manage = bool(user and user.get('role') == 'admin')
        has_llm = bool(Config.LLM_API_KEY and Config.LLM_API_KEY.strip())
        has_zep = bool(Config.ZEP_API_KEY and Config.ZEP_API_KEY.strip())
        return {
            'success': True,
            'data': {
                'configured': has_llm,
                'has_llm_key': has_llm,
                'has_zep_key': has_zep,
                'can_manage': can_manage,
                'llm_base_url': (Config.LLM_BASE_URL or 'https://api.openai.com/v1') if can_manage else '',
                'llm_model_name': (Config.LLM_MODEL_NAME or 'gpt-4o-mini') if can_manage else '',
            }
        }

    @app.route('/api/config/update', methods=['POST'])
    def update_config_settings():
        user = get_current_user()
        if not user:
            return {
                'success': False,
                'code': 'auth_required',
                'error': 'مطلوب تسجيل الدخول للوصول إلى هذه الخدمة',
            }, 401
        if user.get('role') != 'admin':
            return {
                'success': False,
                'error': 'فقط مدير النظام يملك صلاحية تعديل مفاتيح الخادم'
            }, 403
        payload = request.get_json(silent=True) or {}
        llm_key = (payload.get('llm_api_key') or '').strip()
        llm_url = (payload.get('llm_base_url') or '').strip()
        llm_model = (payload.get('llm_model_name') or '').strip()
        zep_key = (payload.get('zep_api_key') or '').strip()

        if llm_key:
            Config.LLM_API_KEY = llm_key
            os.environ['LLM_API_KEY'] = llm_key
        if llm_url:
            Config.LLM_BASE_URL = llm_url
            os.environ['LLM_BASE_URL'] = llm_url
        if llm_model:
            Config.LLM_MODEL_NAME = llm_model
            os.environ['LLM_MODEL_NAME'] = llm_model
        if zep_key:
            Config.ZEP_API_KEY = zep_key
            os.environ['ZEP_API_KEY'] = zep_key

        # على serverless لا نكتب المفاتيح على القرص: /tmp مؤقت ويقرأه أي
        # كود آخر في النسخة، والتعديل لا يُشارك بين النسخ أصلًا.
        #
        # مهم: نحدّث الملف بالإيداع لا بالكتابة فوقه. الكتابة كانت تمسح الملف
        # كاملًا وتترك أربعة مفاتيح فقط، فتفقد DATABASE_URL وSECRET_KEY
        # ورمز العامل — أي أن قاعدة البيانات الدائمة تنطفئ بعد حفظ مفتاح من
        # الواجهة، فتُفقد بيانات المستخدمين بصمت.
        if not Config.IS_SERVERLESS:
            env_path = Config.ENV_FILE_PATH
            updated_env = {
                'LLM_API_KEY': Config.LLM_API_KEY or '',
                'LLM_BASE_URL': Config.LLM_BASE_URL or 'https://api.openai.com/v1',
                'LLM_MODEL_NAME': Config.LLM_MODEL_NAME or 'gpt-4o-mini',
                'ZEP_API_KEY': Config.ZEP_API_KEY or '',
            }
            try:
                _merge_env_file(env_path, updated_env)
            except OSError as env_err:
                logger.warning(f"Skipping .env write on read-only fs: {env_err}")

        has_llm = bool(Config.LLM_API_KEY and Config.LLM_API_KEY.strip())
        has_zep = bool(Config.ZEP_API_KEY and Config.ZEP_API_KEY.strip())
        return {
            'success': True,
            'data': {
                'configured': has_llm,
                'has_llm_key': has_llm,
                'has_zep_key': has_zep,
                'llm_base_url': Config.LLM_BASE_URL,
                'llm_model_name': Config.LLM_MODEL_NAME,
            }
        }

    # Serve compiled Vue PWA frontend from frontend/webroot on port 5001
    webroot_dir = os.path.abspath(os.path.join(os.path.dirname(__file__), '../../frontend/webroot'))

    @app.route('/', defaults={'path': ''})
    @app.route('/<path:path>')
    def serve_frontend(path: str):
        if path.startswith('api/'):
            abort(404)
        if not os.path.isdir(webroot_dir):
            return {'status': 'ok', 'service': 'MiroFish Backend (frontend build not found)'}, 200
        candidate = os.path.normpath(os.path.join(webroot_dir, path))
        if path and candidate.startswith(webroot_dir) and os.path.isfile(candidate):
            mimetype = 'application/manifest+json' if path.endswith('.webmanifest') else None
            return send_from_directory(webroot_dir, path, mimetype=mimetype)
        return send_from_directory(webroot_dir, 'index.html')
    
    if should_log_startup:
        logger.info("MiroFish Backend 启动完成")
    
    return app
