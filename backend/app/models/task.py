"""
任务状态管理
用于跟踪长时间运行的任务（如图谱构建）
"""

import os
import uuid
import threading
from datetime import datetime
from enum import Enum
from typing import Dict, Any, Optional
from dataclasses import dataclass, field

from ..config import Config
from . import storage
from ..utils.locale import t


class TaskStatus(str, Enum):
    """任务状态枚举"""
    PENDING = "pending"          # 等待中
    PROCESSING = "processing"    # 处理中
    COMPLETED = "completed"      # 已完成
    FAILED = "failed"            # 失败


@dataclass
class Task:
    """任务数据类"""
    task_id: str
    task_type: str
    status: TaskStatus
    created_at: datetime
    updated_at: datetime
    progress: int = 0              # 总进度百分比 0-100
    message: str = ""              # 状态消息
    result: Optional[Dict] = None  # 任务结果
    error: Optional[str] = None    # 错误信息
    metadata: Dict = field(default_factory=dict)  # 额外元数据
    progress_detail: Dict = field(default_factory=dict)  # 详细进度信息
    
    def to_dict(self) -> Dict[str, Any]:
        """转换为字典"""
        return {
            "task_id": self.task_id,
            "task_type": self.task_type,
            "status": self.status.value,
            "created_at": self.created_at.isoformat(),
            "updated_at": self.updated_at.isoformat(),
            "progress": self.progress,
            "message": self.message,
            "progress_detail": self.progress_detail,
            "result": self.result,
            "error": self.error,
            "metadata": self.metadata,
        }


class TaskManager:
    """
    任务管理器
    线程安全的任务状态管理
    """
    
    _instance = None
    _lock = threading.Lock()
    
    def __new__(cls):
        """单例模式"""
        if cls._instance is None:
            with cls._lock:
                if cls._instance is None:
                    cls._instance = super().__new__(cls)
                    cls._instance._tasks: Dict[str, Task] = {}
                    # RLock لا Lock: ``update_task`` يحسب قفله ثم يستدعي
                    # ``_load_task`` التي تأخذ القفل نفسه.
                    cls._instance._task_lock = threading.RLock()
        return cls._instance
    
    def create_task(self, task_type: str, metadata: Optional[Dict] = None) -> str:
        """
        创建新任务
        
        Args:
            task_type: 任务类型
            metadata: 额外元数据
            
        Returns:
            任务ID
        """
        task_id = str(uuid.uuid4())
        now = datetime.now()
        
        task = Task(
            task_id=task_id,
            task_type=task_type,
            status=TaskStatus.PENDING,
            created_at=now,
            updated_at=now,
            metadata=metadata or {}
        )
        
        with self._task_lock:
            self._tasks[task_id] = task
            self._persist_task(task)
        
        return task_id
    
    @staticmethod
    def _task_file(task_id: str) -> str:
        tasks_dir = os.path.join(Config.UPLOAD_FOLDER, 'tasks')
        storage.makedirs(tasks_dir)
        return os.path.join(tasks_dir, f"{task_id}.json")

    def _persist_task(self, task: Task) -> None:
        # يُكتب الملف محليًا ويُنسخ إلى Postgres في الوقت نفسه، فتبقى حالة
        # المهمة قابلة للاستعادة بعد cold start أو من نسخة أخرى.
        try:
            storage.write_json(self._task_file(task.task_id), task.to_dict())
        except Exception:
            pass

    def get_task(self, task_id: str) -> Optional[Task]:
        """获取任务"""
        with self._task_lock:
            fpath = self._task_file(task_id)
            # اقرأ النسخة الأحدث من التخزين الدائم: العامل في GitHub Actions
            # هو من يحدّث حالة المهمة، وذاكرة هذه النسخة قد تحمل حالة قديمة.
            d = storage.read_json_fresh(fpath) if storage.exists(fpath) else None
            task = self._tasks.get(task_id)
            if task:
                cached_at = getattr(task, "updated_at", None)
                db_at = None
                if d and d.get("updated_at"):
                    try:
                        db_at = datetime.fromisoformat(d["updated_at"])
                    except Exception:
                        db_at = None
                if db_at is None or (cached_at and db_at <= cached_at):
                    return task
            if d:
                restored = self._task_from_dict(d)
                if restored is None:
                    return None
                self._tasks[task_id] = restored
                return restored
            return None
    
    @classmethod
    def _task_from_dict(cls, d: Dict[str, Any]) -> Optional[Task]:
        """أعد بناء مهمة من تمثيلها المخزَّن."""
        try:
            return Task(
                task_id=d["task_id"],
                task_type=d.get("task_type", ""),
                status=TaskStatus(d.get("status", "pending")),
                created_at=datetime.fromisoformat(d["created_at"]),
                updated_at=datetime.fromisoformat(d["updated_at"]),
                progress=d.get("progress", 0),
                message=d.get("message", ""),
                result=d.get("result"),
                error=d.get("error"),
                metadata=d.get("metadata") or {},
                progress_detail=d.get("progress_detail") or {},
            )
        except Exception:
            return None

    def _load_task(self, task_id: str) -> Optional[Task]:
        """أعِد المهمة من الذاكرة أو من التخزين الدائم.

        العامل المستقل يعمل في عملية أخرى: المهمة أُنشئت في عملية الويب
        وهي غير موجودة في ذاكرة العامل. بدون هذا joker كان أي تحديث للحالة
        من العامل بلا أثر، فتبقى المهمة «قيد المعالجة» إلى الأبد ولا يرى
        المستخدم خطأً أبدًا.
        """
        with self._task_lock:
            task = self._tasks.get(task_id)
            if task is not None:
                return task

            fpath = self._task_file(task_id)
            if not storage.exists(fpath):
                return None
            data = storage.read_json_fresh(fpath)
            if not isinstance(data, dict):
                return None
            restored = self._task_from_dict(data)
            if restored is not None:
                self._tasks[task_id] = restored
            return restored

    def update_task(
        self,
        task_id: str,
        status: Optional[TaskStatus] = None,
        progress: Optional[int] = None,
        message: Optional[str] = None,
        result: Optional[Dict] = None,
        error: Optional[str] = None,
        progress_detail: Optional[Dict] = None
    ):
        """
        更新任务状态

        Args:
            task_id: 任务ID
            status: 新状态
            progress: 进度
            message: 消息
            result: 结果
            error: 错误信息
            progress_detail: 详细进度信息
        """
        with self._task_lock:
            task = self._tasks.get(task_id)
            if task is None:
                # المهمة لم تُنشأ في هذه العملية (العامل المستقل مثلًا):
                # نعيد بناؤها من التخزين الدائم حتى يُحفظ التحديث.
                task = self._load_task(task_id)
            if task:
                task.updated_at = datetime.now()
                if status is not None:
                    task.status = status
                if progress is not None:
                    task.progress = progress
                if message is not None:
                    task.message = message
                if result is not None:
                    task.result = result
                if error is not None:
                    task.error = error
                if progress_detail is not None:
                    task.progress_detail = progress_detail
                self._persist_task(task)
    
    def complete_task(self, task_id: str, result: Dict):
        """标记任务完成"""
        self.update_task(
            task_id,
            status=TaskStatus.COMPLETED,
            progress=100,
            message=t('progress.taskComplete'),
            result=result
        )
    
    def fail_task(self, task_id: str, error: str):
        """标记任务失败"""
        self.update_task(
            task_id,
            status=TaskStatus.FAILED,
            message=t('progress.taskFailed'),
            error=error
        )
    
    def list_tasks(self, task_type: Optional[str] = None) -> list:
        """列出任务"""
        with self._task_lock:
            tasks = list(self._tasks.values())
            if task_type:
                tasks = [t for t in tasks if t.task_type == task_type]
            return [t.to_dict() for t in sorted(tasks, key=lambda x: x.created_at, reverse=True)]
    
    def cleanup_old_tasks(self, max_age_hours: int = 24):
        """清理旧任务"""
        from datetime import timedelta
        cutoff = datetime.now() - timedelta(hours=max_age_hours)
        
        with self._task_lock:
            old_ids = [
                tid for tid, task in self._tasks.items()
                if task.created_at < cutoff and task.status in [TaskStatus.COMPLETED, TaskStatus.FAILED]
            ]
            for tid in old_ids:
                del self._tasks[tid]

