"""Prompts and optional Windows activation for the local Codex wizard."""
from urllib.parse import quote

from .chat_open import stage
from .chat_protocol import open_link, registered as protocol_registered

LINK = 'codex://threads/new?prompt='
CHAT_MEMORY_OBSCURA = ("Твір у режимі «пише Obscura»: щоб пам'ять будував Codex, виберіть у налаштуваннях твору "
                       "режим «пише чат» або «Пишу сам»")

PROMPT = {
    'uk': (
        "Obscura: працюй лише з інструментами obscura get_stage_task і save_stage_result. "
        "Бери get_stage_task(stage={stage}, story_id={story_id}), доки done=true. "
        "Дотримуйся завдання, дочитуй матеріал за next_offset і зберігай відповідь через save_stage_result "
        "для того самого етапу з task_fingerprint зі щойно отриманого завдання та {target}. "
        "Після трьох відхилень поспіль зупинись і покажи причину. "
        "Після done поверни мене до Obscura. Картки, межі й новий пошук залиш автору."
    ),
    'en': (
        "Obscura: use only the obscura tools get_stage_task and save_stage_result. "
        "Call get_stage_task(stage={stage}, story_id={story_id}) until done=true. "
        "Follow the task, read all chunks using next_offset, and call save_stage_result for the same stage "
        "with task_fingerprint from the current task and {target}. "
        "After three consecutive rejections, stop and show the reason. "
        "On done, send me back to Obscura. Leave cards, boundaries and new searches to the author."
    ),
}
TARGET = {
    'uk': {'character_extract': 'story_id книги', 'memory': 'scene_id із завдання'},
    'en': {'character_extract': "the book's story_id", 'memory': 'scene_id from the task'},
}


def query(story_id: str, action: str, locale: str) -> str:
    locale = locale if locale in PROMPT else 'uk'
    work_stage = stage(action)
    return PROMPT[locale].format(stage=work_stage, story_id=story_id, target=TARGET[locale][work_stage])


def registered() -> bool:
    return protocol_registered('codex')


def activate(text: str) -> str:
    try:
        if not registered():
            return 'unavailable'
        open_link(LINK + quote(text, safe=''))
    except OSError:
        return 'unavailable'
    return 'requested'
