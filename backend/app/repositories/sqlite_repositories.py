from sqlalchemy.orm import Session
from typing import List, Optional, Dict, Any
from datetime import datetime

from ..interfaces.repositories import (
    IConversationRepository,
    IMemoryRepository,
    IModelRepository,
    IArtifactRepository,
    ISettingRepository,
    IModelCatalogRepository,
    IEpisodicRepository,
    IEntityRepository,
    ISemanticRepository,
)
from ..interfaces.workspaces import IWorkspaceRepository, IFileRepository
import json
import math
import re

from ..db import (
    Conversation, Message, Memory, InstalledModel, Download, GeneratedArtifact,
    Setting, User, ExecutionHistory, Workspace, ManagedFile, ModelCatalog,
    EpisodicMemory, EntityMemory, WorkingMemoryLog, Project, SemanticMemoryRecord,
)

def is_correction(content: str) -> bool:
    content_lower = content.lower()
    patterns = [
        r"\bnot\b",
        r"\bwrong\b",
        r"\bincorrect\b",
        r"\bbut\b",
        r"\bactually\b",
        r"n't",
        r"\byou (wrote|said|mentioned|did)\b",
        r"\binstead of\b",
    ]
    return any(re.search(p, content_lower) for p in patterns)


class SQLiteConversationRepository(IConversationRepository):
    def __init__(self, db: Session):
        self.db = db

    def get_by_id(self, conv_id: str) -> Optional[Conversation]:
        return self.db.query(Conversation).filter(Conversation.id == conv_id).first()

    def _resolve_valid_workspace_id(self, workspace_id: Optional[str]) -> Optional[str]:
        if workspace_id:
            exists = self.db.query(Workspace.id).filter(Workspace.id == workspace_id).first()
            if exists:
                return workspace_id
        default_ws = (
            self.db.query(Workspace.id).filter(Workspace.is_default.is_(True)).first()
            or self.db.query(Workspace.id).order_by(Workspace.created_at.asc()).first()
        )
        return default_ws[0] if default_ws else None

    def _ensure_default_user(self, user_id: int) -> None:
        if not self.db.query(User.id).filter(User.id == user_id).first():
            self.db.add(User(id=user_id, name="User"))
            self.db.flush()

    def create(
        self,
        conv_id: str,
        title: str,
        user_id: int,
        project_id: Optional[str] = None,
        workspace_id: Optional[str] = None,
    ) -> Conversation:
        self._ensure_default_user(user_id)
        resolved_ws = self._resolve_valid_workspace_id(workspace_id)
        conv = Conversation(
            id=conv_id,
            title=title,
            user_id=user_id,
            project_id=project_id,
            workspace_id=resolved_ws,
        )
        self.db.add(conv)
        self.db.commit()
        self.db.refresh(conv)
        return conv

    def update_project(self, conv_id: str, project_id: Optional[str]) -> None:
        conv = self.get_by_id(conv_id)
        if conv:
            conv.project_id = project_id
            self.db.commit()

    def get_by_project(self, project_id: str) -> List[Conversation]:
        return self.db.query(Conversation).filter(Conversation.project_id == project_id).all()

    def delete(self, conv_id: str) -> bool:
        conv = self.get_by_id(conv_id)
        if conv:
            msg_ids = [r[0] for r in self.db.query(Message.id).filter(Message.conversation_id == conv_id).all()]
            if msg_ids:
                self.db.query(ExecutionHistory).filter(ExecutionHistory.message_id.in_(msg_ids)).update(
                    {ExecutionHistory.message_id: None}, synchronize_session=False
                )
            self.db.query(ExecutionHistory).filter(ExecutionHistory.conversation_id == conv_id).update(
                {ExecutionHistory.conversation_id: None}, synchronize_session=False
            )
            self.db.query(EpisodicMemory).filter(EpisodicMemory.conversation_id == conv_id).update(
                {EpisodicMemory.conversation_id: None}, synchronize_session=False
            )
            self.db.query(WorkingMemoryLog).filter(WorkingMemoryLog.conversation_id == conv_id).delete(
                synchronize_session=False
            )
            self.db.delete(conv)
            self.db.commit()
            return True
        return False

    def get_all(self) -> List[Conversation]:
        return self.db.query(Conversation).order_by(Conversation.updated_at.desc()).all()

    def update_title(self, conv_id: str, title: str) -> None:
        conv = self.get_by_id(conv_id)
        if conv:
            conv.title = title
            self.db.commit()

    def update_flags(
        self,
        conv_id: str,
        is_pinned: Optional[bool] = None,
        is_archived: Optional[bool] = None,
    ) -> Optional[Conversation]:
        conv = self.get_by_id(conv_id)
        if not conv:
            return None
        if is_pinned is not None:
            conv.is_pinned = 1 if is_pinned else 0
        if is_archived is not None:
            conv.is_archived = 1 if is_archived else 0
        self.db.commit()
        self.db.refresh(conv)
        return conv

    def get_messages(self, conv_id: str, limit: Optional[int] = None) -> List[Message]:
        query = (
            self.db.query(Message)
            .filter(Message.conversation_id == conv_id)
            .order_by(Message.created_at.asc(), Message.id.asc())
        )
        if limit:
            # Get the last N messages deterministically, then reverse into ascending order
            query = (
                self.db.query(Message)
                .filter(Message.conversation_id == conv_id)
                .order_by(Message.created_at.desc(), Message.id.desc())
                .limit(limit)
            )
            messages = query.all()
            messages.reverse()
            return messages
        return query.all()

    def add_message(
        self,
        conv_id: str,
        sender: str,
        content: str,
        tokens_count: int = 0,
        is_pinned: Optional[int] = None,
        workspace_id: Optional[str] = None,
        model_name: Optional[str] = None,
    ) -> Message:
        if tokens_count <= 0 and content:
            from app.utils.tokenizer import count_tokens
            tokens_count = count_tokens(content)

        if is_pinned is None:
            is_pinned = 0
            if sender == "user" and is_correction(content):
                is_pinned = 1

        conv = self.get_by_id(conv_id)
        resolved_ws = self._resolve_valid_workspace_id(workspace_id or (conv.workspace_id if conv else None))
        if not conv:
            self._ensure_default_user(1)
            conv = Conversation(
                id=conv_id,
                title="New Chat",
                user_id=1,
                workspace_id=resolved_ws,
            )
            self.db.add(conv)
            self.db.flush()
        else:
            conv.updated_at = datetime.utcnow()
            if not conv.workspace_id and resolved_ws:
                conv.workspace_id = resolved_ws

        message = Message(
            conversation_id=conv_id,
            workspace_id=resolved_ws,
            sender=sender,
            content=content,
            tokens_count=tokens_count,
            is_pinned=is_pinned,
            model_name=model_name,
        )
        self.db.add(message)
        self.db.commit()
        self.db.refresh(message)
        return message


class SQLiteMemoryRepository(IMemoryRepository):
    def __init__(self, db: Session):
        self.db = db

    def get_by_key(self, user_id: int, key: str) -> Optional[Memory]:
        return self.db.query(Memory).filter(Memory.user_id == user_id, Memory.key == key).first()

    def get_all_by_user(self, user_id: int) -> List[Memory]:
        return self.db.query(Memory).filter(Memory.user_id == user_id).all()

    def save(self, user_id: int, key: str, value: str) -> Memory:
        existing = self.get_by_key(user_id, key)
        if existing:
            existing.value = value
            self.db.commit()
            self.db.refresh(existing)
            return existing
        else:
            mem = Memory(user_id=user_id, key=key, value=value)
            self.db.add(mem)
            self.db.commit()
            self.db.refresh(mem)
            return mem

    def get_user_name(self, user_id: int) -> Optional[str]:
        user = self.db.query(User).filter(User.id == user_id).first()
        return user.name if user else None

    def save_user_name(self, user_id: int, name: str) -> None:
        user = self.db.query(User).filter(User.id == user_id).first()
        if user:
            user.name = name
        else:
            self.db.add(User(id=user_id, name=name))
        if user_id == 1:
            setting = self.db.query(Setting).filter(Setting.key == "user_name").first()
            if setting:
                setting.value = name
            else:
                self.db.add(Setting(key="user_name", value=name))
        self.db.commit()


class SQLiteModelRepository(IModelRepository):
    def __init__(self, db: Session):
        self.db = db

    def get_by_name(self, name: str) -> Optional[InstalledModel]:
        return self.db.query(InstalledModel).filter(InstalledModel.name == name).first()

    def get_all_installed(self) -> List[InstalledModel]:
        return self.db.query(InstalledModel).all()

    def save_installed(self, name: str, status: str, size: str, local_path: Optional[str] = None) -> InstalledModel:
        existing = self.get_by_name(name)
        if existing:
            existing.status = status
            existing.size = size
            if local_path:
                existing.local_path = local_path
            self.db.commit()
            self.db.refresh(existing)
            return existing
        else:
            model = InstalledModel(name=name, status=status, size=size, local_path=local_path)
            self.db.add(model)
            self.db.commit()
            self.db.refresh(model)
            return model

    def delete_by_name(self, name: str) -> bool:
        model = self.get_by_name(name)
        if model:
            self.db.delete(model)
            self.db.commit()
            return True
        return False

    def get_download(self, model_name: str) -> Optional[Download]:
        return self.db.query(Download).filter(Download.model_name == model_name).first()

    def get_all_downloads(self) -> List[Download]:
        return self.db.query(Download).all()

    def save_download(self, model_name: str, progress: float, status: str, error: Optional[str] = None) -> Download:
        existing = self.get_download(model_name)
        if existing:
            existing.progress = progress
            existing.status = status
            existing.error = error
            self.db.commit()
            self.db.refresh(existing)
            return existing
        else:
            dl = Download(model_name=model_name, progress=progress, status=status, error=error)
            self.db.add(dl)
            self.db.commit()
            self.db.refresh(dl)
            return dl

    def refresh(self) -> None:
        self.db.expire_all()


class SQLiteArtifactRepository(IArtifactRepository):
    def __init__(self, db: Session):
        self.db = db

    def create(
        self,
        message_id: Optional[int],
        file_name: str,
        file_path: str,
        file_type: str,
        file_size: int,
        artifact_uuid: Optional[str] = None,
        mime_type: Optional[str] = None,
        provider: Optional[str] = None,
        workspace_id: Optional[str] = None,
        status: str = "ready",
        thumbnail_path: Optional[str] = None,
        original_prompt: Optional[str] = None,
        enhanced_prompt: Optional[str] = None,
        execution_plan_json: Optional[str] = None,
        model_name: Optional[str] = None,
        intelligence_json: Optional[str] = None,
        version: int = 1,
        validation_status: Optional[str] = None,
    ) -> GeneratedArtifact:
        art = GeneratedArtifact(
            message_id=message_id,
            artifact_uuid=artifact_uuid,
            workspace_id=workspace_id,
            file_name=file_name,
            file_path=file_path,
            file_type=file_type,
            file_size=file_size,
            mime_type=mime_type,
            provider=provider,
            status=status,
            thumbnail_path=thumbnail_path,
            original_prompt=original_prompt,
            enhanced_prompt=enhanced_prompt,
            execution_plan_json=execution_plan_json,
            model_name=model_name,
            intelligence_json=intelligence_json,
            version=version,
            validation_status=validation_status,
        )
        self.db.add(art)
        self.db.commit()
        self.db.refresh(art)
        return art

    def update_intelligence(self, artifact_uuid: str, intelligence: Dict[str, Any]) -> Optional[GeneratedArtifact]:
        import json

        art = self.get_by_uuid(artifact_uuid)
        if not art:
            return None
        if intelligence.get("original_prompt") is not None:
            art.original_prompt = intelligence["original_prompt"]
        if intelligence.get("enhanced_prompt") is not None:
            art.enhanced_prompt = intelligence["enhanced_prompt"]
        if intelligence.get("execution_plan") is not None:
            art.execution_plan_json = json.dumps(intelligence["execution_plan"])
        if intelligence.get("model") is not None:
            art.model_name = intelligence["model"]
        if intelligence.get("validation_status") is not None:
            art.validation_status = intelligence["validation_status"]
        art.intelligence_json = json.dumps(intelligence)
        if intelligence.get("version") is not None:
            art.version = int(intelligence["version"])
        self.db.commit()
        self.db.refresh(art)
        return art

    def get_by_id(self, artifact_id: int) -> Optional[GeneratedArtifact]:
        return self.db.query(GeneratedArtifact).filter(GeneratedArtifact.id == artifact_id).first()

    def get_by_uuid(self, artifact_uuid: str) -> Optional[GeneratedArtifact]:
        return self.db.query(GeneratedArtifact).filter(GeneratedArtifact.artifact_uuid == artifact_uuid).first()

    def get_by_message_id(self, message_id: int) -> List[GeneratedArtifact]:
        return self.db.query(GeneratedArtifact).filter(GeneratedArtifact.message_id == message_id).all()

    def list_all(
        self,
        workspace_id: Optional[str] = None,
        artifact_type: Optional[str] = None,
        limit: int = 100,
    ) -> List[GeneratedArtifact]:
        q = self.db.query(GeneratedArtifact).order_by(GeneratedArtifact.created_at.desc())
        if workspace_id:
            q = q.filter(GeneratedArtifact.workspace_id == workspace_id)
        if artifact_type:
            q = q.filter(GeneratedArtifact.file_type == artifact_type)
        return q.limit(limit).all()

    def count_by_workspace(self, workspace_id: str) -> int:
        return (
            self.db.query(GeneratedArtifact)
            .filter(GeneratedArtifact.workspace_id == workspace_id)
            .count()
        )

    def save_execution_history(
        self,
        command: str,
        code_content: str,
        stdout: Optional[str],
        stderr: Optional[str],
        exit_code: Optional[int],
        conversation_id: Optional[str] = None,
        message_id: Optional[int] = None,
        workspace_id: Optional[str] = None,
    ) -> ExecutionHistory:
        valid_conv_id = (
            conversation_id
            if conversation_id and self.db.query(Conversation.id).filter(Conversation.id == conversation_id).first()
            else None
        )
        valid_msg_id = (
            message_id
            if message_id and self.db.query(Message.id).filter(Message.id == message_id).first()
            else None
        )
        valid_ws_id = (
            workspace_id
            if workspace_id and self.db.query(Workspace.id).filter(Workspace.id == workspace_id).first()
            else None
        )
        history = ExecutionHistory(
            conversation_id=valid_conv_id,
            message_id=valid_msg_id,
            workspace_id=valid_ws_id,
            command=command,
            code_content=code_content,
            stdout=stdout,
            stderr=stderr,
            exit_code=exit_code
        )
        self.db.add(history)
        self.db.commit()
        self.db.refresh(history)
        return history


class SQLiteSettingRepository(ISettingRepository):
    def __init__(self, db: Session):
        self.db = db

    def get_all(self) -> Dict[str, str]:
        settings = self.db.query(Setting).all()
        return {s.key: s.value for s in settings}

    def get_by_key(self, key: str) -> Optional[str]:
        setting = self.db.query(Setting).filter(Setting.key == key).first()
        return setting.value if setting else None

    def save(self, key: str, value: str) -> Setting:
        setting = self.db.query(Setting).filter(Setting.key == key).first()
        if setting:
            setting.value = value
            self.db.commit()
            self.db.refresh(setting)
            return setting
        else:
            s = Setting(key=key, value=value)
            self.db.add(s)
            self.db.commit()
            self.db.refresh(s)
            return s


class SQLiteWorkspaceRepository(IWorkspaceRepository):
    def __init__(self, db: Session):
        self.db = db

    def get_all(self) -> List[Workspace]:
        return self.db.query(Workspace).order_by(Workspace.created_at.asc()).all()

    def get_by_id(self, workspace_id: str) -> Optional[Workspace]:
        return self.db.query(Workspace).filter(Workspace.id == workspace_id).first()

    def get_default(self) -> Optional[Workspace]:
        ws = self.db.query(Workspace).filter(Workspace.is_default.is_(True)).first()
        if ws:
            return ws
        return self.db.query(Workspace).order_by(Workspace.created_at.asc()).first()

    def create(self, workspace_id: str, name: str, model: Optional[str] = None) -> Workspace:
        ws = Workspace(id=workspace_id, name=name, model=model)
        self.db.add(ws)
        self.db.commit()
        self.db.refresh(ws)
        return ws

    def update(
        self,
        workspace_id: str,
        name: Optional[str] = None,
        model: Optional[str] = None,
    ) -> Optional[Workspace]:
        ws = self.get_by_id(workspace_id)
        if not ws:
            return None
        if name is not None:
            ws.name = name
        if model is not None:
            ws.model = model
        ws.updated_at = datetime.utcnow()
        self.db.commit()
        self.db.refresh(ws)
        return ws

    def delete(self, workspace_id: str) -> bool:
        ws = self.get_by_id(workspace_id)
        if not ws or ws.is_default:
            return False
        self.db.delete(ws)
        self.db.commit()
        return True


class SQLiteFileRepository(IFileRepository):
    def __init__(self, db: Session):
        self.db = db

    def create(
        self,
        file_id: str,
        workspace_id: str,
        file_name: str,
        file_path: str,
        mime_type: str,
        file_size: int,
        source: str = "upload",
        pinned: bool = False,
    ) -> ManagedFile:
        row = ManagedFile(
            id=file_id,
            workspace_id=workspace_id,
            file_name=file_name,
            file_path=file_path,
            mime_type=mime_type,
            file_size=file_size,
            source=source,
            pinned=pinned,
        )
        self.db.add(row)
        self.db.commit()
        self.db.refresh(row)
        return row

    def get_by_id(self, file_id: str) -> Optional[ManagedFile]:
        return self.db.query(ManagedFile).filter(ManagedFile.id == file_id).first()

    def list_files(
        self,
        workspace_id: Optional[str] = None,
        category: Optional[str] = None,
        search: Optional[str] = None,
        pinned_only: bool = False,
        limit: int = 200,
    ) -> List[ManagedFile]:
        from ..creator.mime import category_for_type, infer_type_from_filename

        q = self.db.query(ManagedFile).order_by(ManagedFile.updated_at.desc())
        if workspace_id:
            q = q.filter(ManagedFile.workspace_id == workspace_id)
        if pinned_only:
            q = q.filter(ManagedFile.pinned.is_(True))
        rows = q.limit(limit).all()

        if search:
            needle = search.lower()
            rows = [r for r in rows if needle in r.file_name.lower()]
        if category:
            rows = [
                r for r in rows
                if category_for_type(infer_type_from_filename(r.file_name)) == category
            ]
        return rows

    def update(
        self,
        file_id: str,
        file_name: Optional[str] = None,
        pinned: Optional[bool] = None,
        extracted_text: Optional[str] = None,
    ) -> Optional[ManagedFile]:
        row = self.get_by_id(file_id)
        if not row:
            return None
        if file_name is not None:
            row.file_name = file_name
        if pinned is not None:
            row.pinned = pinned
        if extracted_text is not None:
            row.extracted_text = extracted_text
        row.updated_at = datetime.utcnow()
        self.db.commit()
        self.db.refresh(row)
        return row

    def delete(self, file_id: str) -> bool:
        row = self.get_by_id(file_id)
        if not row:
            return False
        self.db.delete(row)
        self.db.commit()
        return True


class SQLiteModelCatalogRepository(IModelCatalogRepository):
    def __init__(self, db: Session):
        self.db = db

    def get_by_name(self, name: str) -> Optional[ModelCatalog]:
        return self.db.query(ModelCatalog).filter(ModelCatalog.name == name).first()

    def get_all_active(self) -> List[ModelCatalog]:
        return self.db.query(ModelCatalog).filter(ModelCatalog.is_active == 1).all()

    def save_master_model(
        self,
        name: str,
        base_name: str,
        parameter_size: float,
        file_size_gb: float,
        required_ram_gb: float,
        required_vram_gb: float,
        total_layers: int,
        score_reasoning: float,
        score_coding: float,
        score_math: float,
        score_conversational: float,
        tps_cpu: float,
        tps_gpu: float,
        is_active: int = 1
    ) -> ModelCatalog:
        existing = self.get_by_name(name)
        if existing:
            existing.base_name = base_name
            existing.parameter_size = parameter_size
            existing.file_size_gb = file_size_gb
            existing.required_ram_gb = required_ram_gb
            existing.required_vram_gb = required_vram_gb
            existing.total_layers = total_layers
            existing.score_reasoning = score_reasoning
            existing.score_coding = score_coding
            existing.score_math = score_math
            existing.score_conversational = score_conversational
            existing.tps_cpu = tps_cpu
            existing.tps_gpu = tps_gpu
            existing.is_active = is_active
            self.db.commit()
            self.db.refresh(existing)
            return existing
        else:
            model = ModelCatalog(
                name=name,
                base_name=base_name,
                parameter_size=parameter_size,
                file_size_gb=file_size_gb,
                required_ram_gb=required_ram_gb,
                required_vram_gb=required_vram_gb,
                total_layers=total_layers,
                score_reasoning=score_reasoning,
                score_coding=score_coding,
                score_math=score_math,
                score_conversational=score_conversational,
                tps_cpu=tps_cpu,
                tps_gpu=tps_gpu,
                is_active=is_active
            )
            self.db.add(model)
            self.db.commit()
            self.db.refresh(model)
            return model

    def delete_by_name(self, name: str) -> bool:
        model = self.get_by_name(name)
        if model:
            model.is_active = 0
            self.db.commit()
            return True
        return False

class SQLiteEpisodicRepository(IEpisodicRepository):
    def __init__(self, db: Session):
        self.db = db

    def get_recent_by_user(self, user_id: int, limit: int = 5) -> List[Any]:
        from app.db import EpisodicMemory
        return self.db.query(EpisodicMemory).filter(EpisodicMemory.user_id == user_id).order_by(EpisodicMemory.created_at.desc()).limit(limit).all()

    def save(self, user_id: int, conversation_id: str, summary: str, topics: Optional[str] = None) -> Any:
        existing = (
            self.db.query(EpisodicMemory)
            .filter(
                EpisodicMemory.user_id == user_id,
                EpisodicMemory.conversation_id == conversation_id,
            )
            .first()
        )
        if existing:
            existing.summary = summary
            existing.topics = topics
            self.db.commit()
            self.db.refresh(existing)
            return existing
        memory = EpisodicMemory(
            user_id=user_id,
            conversation_id=conversation_id,
            summary=summary,
            topics=topics
        )
        self.db.add(memory)
        self.db.commit()
        self.db.refresh(memory)
        return memory

class SQLiteEntityRepository(IEntityRepository):
    def __init__(self, db: Session):
        self.db = db

    def get_by_name(self, user_id: int, entity_name: str) -> Optional[Any]:
        from app.db import EntityMemory
        return self.db.query(EntityMemory).filter(EntityMemory.user_id == user_id, EntityMemory.entity_name == entity_name).first()

    def get_all_by_user(self, user_id: int) -> List[Any]:
        from app.db import EntityMemory
        return self.db.query(EntityMemory).filter(EntityMemory.user_id == user_id).all()

    def save(self, user_id: int, entity_name: str, entity_type: str, description: Optional[str] = None, attributes: Optional[str] = None) -> Any:
        from app.db import EntityMemory
        from datetime import datetime
        entity = self.get_by_name(user_id, entity_name)
        if entity:
            entity.mention_count += 1
            entity.last_seen_at = datetime.utcnow()
            if description:
                entity.description = description
            if attributes:
                entity.attributes = attributes
        else:
            entity = EntityMemory(
                user_id=user_id,
                entity_name=entity_name,
                entity_type=entity_type,
                description=description,
                attributes=attributes
            )
            self.db.add(entity)
        self.db.commit()
        self.db.refresh(entity)
        return entity


class SQLiteProjectRepository:
    def __init__(self, db: Session):
        self.db = db

    def get_all(self) -> List[Project]:
        return self.db.query(Project).order_by(Project.created_at.asc()).all()

    def get_by_id(self, project_id: str) -> Optional[Project]:
        return self.db.query(Project).filter(Project.id == project_id).first()

    def create(self, project_id: str, name: str, path: Optional[str] = None) -> Project:
        existing = self.get_by_id(project_id)
        if existing:
            existing.name = name
            self.db.commit()
            self.db.refresh(existing)
            return existing
        proj = Project(id=project_id, name=name, path=path)
        self.db.add(proj)
        self.db.commit()
        self.db.refresh(proj)
        return proj

    def rename(self, project_id: str, name: str) -> Optional[Project]:
        proj = self.get_by_id(project_id)
        if not proj:
            return None
        proj.name = name
        proj.updated_at = datetime.utcnow()
        self.db.commit()
        self.db.refresh(proj)
        return proj

    def delete(self, project_id: str) -> bool:
        proj = self.get_by_id(project_id)
        if not proj:
            return False
        self.db.query(Conversation).filter(Conversation.project_id == project_id).update(
            {Conversation.project_id: None}, synchronize_session=False
        )
        self.db.delete(proj)
        self.db.commit()
        return True


def _cosine_similarity(a: List[float], b: List[float]) -> float:
    if not a or not b or len(a) != len(b):
        return 0.0
    dot = sum(x * y for x, y in zip(a, b))
    na = math.sqrt(sum(x * x for x in a))
    nb = math.sqrt(sum(y * y for y in b))
    if na == 0.0 or nb == 0.0:
        return 0.0
    return dot / (na * nb)


class SQLiteSemanticRepository(ISemanticRepository):
    def __init__(self, db: Session):
        self.db = db

    def save(
        self,
        user_id: int,
        content: str,
        source_id: Optional[str] = None,
        workspace_id: Optional[str] = None,
        embedding: Optional[List[float]] = None,
    ) -> SemanticMemoryRecord:
        valid_ws = (
            workspace_id
            if workspace_id and self.db.query(Workspace.id).filter(Workspace.id == workspace_id).first()
            else None
        )
        row = SemanticMemoryRecord(
            user_id=user_id,
            workspace_id=valid_ws,
            source_id=source_id,
            content=content,
            embedding_json=json.dumps(embedding) if embedding else None,
        )
        self.db.add(row)
        self.db.commit()
        self.db.refresh(row)
        return row

    def delete_by_source(self, source_id: str) -> int:
        deleted = (
            self.db.query(SemanticMemoryRecord)
            .filter(SemanticMemoryRecord.source_id == source_id)
            .delete(synchronize_session=False)
        )
        self.db.commit()
        return deleted

    def search(
        self,
        user_id: int,
        query: str,
        limit: int = 5,
        query_embedding: Optional[List[float]] = None,
        workspace_id: Optional[str] = None,
    ) -> List[SemanticMemoryRecord]:
        q = self.db.query(SemanticMemoryRecord).filter(SemanticMemoryRecord.user_id == user_id)
        if workspace_id:
            q = q.filter(
                (SemanticMemoryRecord.workspace_id == workspace_id)
                | (SemanticMemoryRecord.workspace_id.is_(None))
            )
        rows = q.order_by(SemanticMemoryRecord.created_at.desc()).limit(250).all()
        if not rows:
            return []

        tokens = {t for t in re.findall(r"\w{3,}", (query or "").lower())}
        scored: List[tuple[float, SemanticMemoryRecord]] = []
        for row in rows:
            score = 0.0
            if query_embedding and row.embedding_json:
                try:
                    emb = json.loads(row.embedding_json)
                    score = _cosine_similarity(query_embedding, emb)
                except Exception:
                    score = 0.0
            if tokens:
                row_tokens = set(re.findall(r"\w{3,}", (row.content or "").lower()))
                overlap = len(tokens & row_tokens)
                if overlap > 0:
                    score = max(score, overlap / max(1, len(tokens)))
            if score > 0.0:
                scored.append((score, row))

        scored.sort(key=lambda item: item[0], reverse=True)
        return [r for _, r in scored[:limit]]
