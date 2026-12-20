from sqladmin import ModelView

from .models import SyncLog, SyncQueue


class SyncQueueAdmin(ModelView, model=SyncQueue):
    icon = "fa-solid fa-arrows-rotate"
    column_list = [SyncQueue.id, SyncQueue.entity_type, SyncQueue.entity_id,
                   SyncQueue.external_id, SyncQueue.operation, SyncQueue.status,
                   SyncQueue.attempts, SyncQueue.processed_at, SyncQueue.created_at]
    column_searchable_list = [SyncQueue.external_id]
    can_create = False


class SyncLogAdmin(ModelView, model=SyncLog):
    icon = "fa-solid fa-file-lines"
    column_list = [SyncLog.id, SyncLog.entity_type, SyncLog.entity_id,
                   SyncLog.direction, SyncLog.status, SyncLog.created_at]
    can_create = False
    can_edit = False
    can_delete = False
