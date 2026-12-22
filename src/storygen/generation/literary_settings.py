"""Settings of the literary editor role (LITERARY-EDITOR): a story without its own row borrows the writer's model."""
import json
import logging
from typing import NamedTuple

from ..providers.models import ProviderSettings, RoleSettings
from ..storage.chat_work import read_payload, write_payload_in_transaction

NO_ROLE = 'Роль не налаштовано: Літературний редактор'
OUTPUT_TOKENS = 32_768
INPUT_CHARS = 500_000
CATALOG_TIMEOUT = 10
log = logging.getLogger(__name__)


class ModelLimits(NamedTuple):
    """What the provider's catalog said about a model; None for a limit it does not name."""
    context_tokens: int | None
    max_output_tokens: int | None


def resolve_literary(roles: dict[str, RoleSettings], limits: ModelLimits | None = None) -> RoleSettings | None:
    """The saved literary editor, else the writer's main model with limits fit for reading a book; None without a writer."""
    own = roles.get('literary')
    if own is not None:
        return own
    writer = roles.get('writer')
    if writer is None:
        return None
    context = limits.context_tokens if limits and limits.context_tokens else writer.context_tokens
    output = min(OUTPUT_TOKENS, context // 2, limits.max_output_tokens if limits and limits.max_output_tokens else OUTPUT_TOKENS)
    return RoleSettings(provider=writer.provider, temperature=writer.temperature, context_tokens=context, max_output_tokens=output,
                        max_input_chars=max(INPUT_CHARS, writer.max_input_chars))


def _key(provider: ProviderSettings) -> str:
    return 'model_limits:' + json.dumps([provider.provider, provider.base_url, provider.model], ensure_ascii=False)


def stored_limits(repo, provider: ProviderSettings) -> ModelLimits | None:
    raw = read_payload(repo, _key(provider))
    return ModelLimits(**json.loads(raw)) if raw else None


def literary_role(repo, story_id: str) -> RoleSettings | None:
    """The role as it runs, with the catalog limits read earlier; never touches the network."""
    from ..authoring.blueprints import get_role_settings
    roles = get_role_settings(repo, story_id)
    writer = roles.get('writer')
    return resolve_literary(roles, stored_limits(repo, writer.provider) if writer and 'literary' not in roles else None)


def refresh_model_limits(repo, provider: ProviderSettings, client_factory) -> None:
    """Best effort: remember the model's window from the catalog. A failure or an absent model keeps what is stored."""
    from ..providers.catalog import model_option
    try:
        client = client_factory(provider.model_copy(update={'timeout': CATALOG_TIMEOUT}))
        row = next((row for row in client.models.list() if row.id == provider.model), None)
        if row is None:
            return
        option = model_option(provider.provider, row.model_dump())
    except Exception as exc:
        log.info('Не вдалося прочитати межі моделі %s/%s: %s', provider.provider, provider.model, type(exc).__name__)
        return
    if option.context_tokens is None:
        return
    payload = json.dumps(ModelLimits(option.context_tokens, option.max_output_tokens)._asdict())
    with repo.db.connection() as db:
        db.execute('BEGIN IMMEDIATE')
        write_payload_in_transaction(db, _key(provider), payload)
