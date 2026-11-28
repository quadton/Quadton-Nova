"""Composition root: wires configuration, logging, storage, and events together."""

from __future__ import annotations

import logging

from sqlalchemy.ext.asyncio import AsyncEngine, async_sessionmaker

from nova import __version__
from nova.config import Settings
from nova.core.approvals import ApprovalBroker
from nova.core.events import Event, EventBus
from nova.core.orchestrator import Limits, Orchestrator
from nova.core.permissions import PermissionPolicy
from nova.core.task_repo import SqlTaskRepository
from nova.db.session import create_engine, init_db
from nova.logging_config import configure_logging, shutdown_logging
from nova.memory.conversations import ConversationStore
from nova.memory.store import MemoryStore
from nova.providers.base import Provider
from nova.providers.factory import build_provider
from nova.tools.base import ToolRegistry
from nova.tools.filesystem import PathPolicy, filesystem_tools

logger = logging.getLogger(__name__)


class NovaApp:
    """Holds the shared services. Build with ``NovaApp.create()``; release with ``close()``."""

    def __init__(self, settings: Settings, engine: AsyncEngine, bus: EventBus) -> None:
        self.settings = settings
        self.engine = engine
        self.bus = bus
        self.sessions = async_sessionmaker(engine, expire_on_commit=False)
        self.memory = MemoryStore(self.sessions)
        self.conversations = ConversationStore(self.sessions)
        self.tasks = SqlTaskRepository(self.sessions)
        self.policy = PermissionPolicy()
        self.approvals = ApprovalBroker(bus, settings.approval_timeout)
        self.tools = ToolRegistry()
        for tool in filesystem_tools(PathPolicy(settings.workspace_paths)):
            self.tools.register(tool)
        self._providers: list[Provider] = []

    def create_orchestrator(self, provider: Provider | None = None) -> Orchestrator:
        """Build an orchestrator. Without ``provider``, one is built from the settings.

        Raises ProviderConfigError if the settings do not describe a usable provider. The
        app closes the provider in ``close()``.
        """
        provider = provider or build_provider(self.settings)
        self._providers.append(provider)
        settings = self.settings
        return Orchestrator(
            provider=provider,
            tools=self.tools,
            policy=self.policy,
            approvals=self.approvals,
            repo=self.tasks,
            bus=self.bus,
            limits=Limits(
                max_iterations=settings.max_iterations,
                max_tool_calls=settings.max_tool_calls,
                task_timeout=settings.task_timeout,
                tool_timeout=settings.tool_timeout,
                max_task_tokens=settings.max_task_tokens,
            ),
            memory=self.memory,
            conversations=self.conversations,
        )

    @classmethod
    async def create(
        cls, settings: Settings | None = None, bus: EventBus | None = None
    ) -> NovaApp:
        settings = settings or Settings()
        settings.ensure_dirs()
        configure_logging(
            settings.log_level, json_console=settings.log_json, log_file=settings.log_file
        )
        engine = create_engine(settings.db_url)
        try:
            await init_db(engine)
        except Exception:
            logger.exception("database initialization failed")
            await engine.dispose()
            shutdown_logging()
            raise

        app = cls(settings, engine, bus or EventBus())
        started = {"version": __version__, "environment": settings.environment}
        logger.info("NOVA started", extra=started)
        await app.bus.publish(Event("app.started", started))
        return app

    async def close(self) -> None:
        """Publish app.stopping, release the database, and close log files."""
        await self.bus.publish(Event("app.stopping"))
        for provider in self._providers:
            await provider.aclose()
        await self.engine.dispose()
        logger.info("NOVA stopped")
        shutdown_logging()
